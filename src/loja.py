import re
import html
import httpx
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from core import env, rows, run, mail

router = APIRouter()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.get("/api/produtos")
async def listar(request: Request):
    return await rows(env(request),
        "SELECT id, titulo, descricao, preco_centavos, previa_url FROM produtos WHERE ativo=1 ORDER BY id DESC")


@router.get("/api/produtos/{pid}")
async def detalhe(pid: int, request: Request):
    r = await rows(env(request),
        "SELECT id, titulo, descricao, preco_centavos, previa_url FROM produtos WHERE id=? AND ativo=1", pid)
    if not r:
        raise HTTPException(404, "Repertório não encontrado")
    return r[0]


class Compra(BaseModel):
    produto_id: int
    email: str


@router.post("/api/comprar")
async def comprar(c: Compra, request: Request):
    e = env(request)
    email = c.email.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(400, "E-mail inválido")
    p = await rows(e, "SELECT id, titulo, preco_centavos FROM produtos WHERE id=? AND ativo=1", c.produto_id)
    if not p:
        raise HTTPException(404, "Repertório não encontrado")
    p = p[0]
    await run(e, "INSERT OR IGNORE INTO clientes(email) VALUES(?)", email)
    ped = await rows(e, "INSERT INTO pedidos(email, produto_id, valor_centavos) VALUES(?,?,?) RETURNING id",
                     email, p["id"], p["preco_centavos"])
    oid = ped[0]["id"]

    site = str(e.SITE_URL).rstrip("/")
    pref = {
        "items": [{"title": p["titulo"][:250], "quantity": 1, "currency_id": "BRL",
                   "unit_price": p["preco_centavos"] / 100}],
        "payer": {"email": email},
        "external_reference": str(oid),
        "back_urls": {k: f"{site}/obrigado.html" for k in ("success", "pending", "failure")},
    }
    if site.startswith("https://"):  # Mercado Pago só aceita isso em https
        pref["auto_return"] = "approved"
        pref["notification_url"] = f"{site}/api/webhook/mercadopago"
    async with httpx.AsyncClient(timeout=20) as h:
        r = await h.post("https://api.mercadopago.com/checkout/preferences", json=pref,
                         headers={"Authorization": f"Bearer {e.MP_ACCESS_TOKEN}"})
    if r.status_code not in (200, 201):
        print("erro MP:", r.status_code, r.text)
        raise HTTPException(502, "Não foi possível iniciar o pagamento")
    return {"url": r.json()["init_point"]}


@router.post("/api/webhook/mercadopago")
async def webhook(request: Request):
    e = env(request)
    q = request.query_params
    try:
        data = await request.json()
    except Exception:
        data = {}
    topico = q.get("type") or q.get("topic") or data.get("type")
    pid = q.get("data.id") or q.get("id") or (data.get("data") or {}).get("id")
    if (topico and topico != "payment") or not pid or not str(pid).isdigit():
        return {"ok": True}

    # Nunca confiamos no aviso: consultamos o pagamento direto na API do Mercado Pago.
    async with httpx.AsyncClient(timeout=20) as h:
        r = await h.get(f"https://api.mercadopago.com/v1/payments/{pid}",
                        headers={"Authorization": f"Bearer {e.MP_ACCESS_TOKEN}"})
    if r.status_code != 200:
        raise HTTPException(502, "Falha ao consultar pagamento")  # MP tenta de novo
    pg = r.json()
    if pg.get("status") != "approved" or not str(pg.get("external_reference", "")).isdigit():
        return {"ok": True}

    oid = int(pg["external_reference"])
    ped = await rows(e, "SELECT p.id, p.email, p.valor_centavos, pr.titulo FROM pedidos p "
                        "JOIN produtos pr ON pr.id=p.produto_id WHERE p.id=?", oid)
    if not ped:
        return {"ok": True}
    ped = ped[0]
    if round(float(pg.get("transaction_amount", 0)) * 100) < ped["valor_centavos"]:
        print("valor pago menor que o pedido", oid)
        return {"ok": True}

    await run(e, "INSERT OR IGNORE INTO pagamentos(mp_id, pedido_id, valor_centavos) VALUES(?,?,?)",
              str(pid), oid, ped["valor_centavos"])
    # Só muda de 'pendente' para 'pago' uma vez: evita processar/avisar em duplicidade.
    mudou = await rows(e, "UPDATE pedidos SET status='pago', pago_em=datetime('now') "
                          "WHERE id=? AND status='pendente' RETURNING id", oid)
    if mudou:
        t = html.escape(ped["titulo"])
        await mail(e, str(e.ADMIN_EMAIL), f"Nova venda #{oid}: {ped['titulo']}",
                   f"<p>Pedido <b>#{oid}</b> pago.</p><p>Repertório: {t}<br>Cliente: {html.escape(ped['email'])}</p>"
                   "<p>Compartilhe a pasta no Drive e clique em <b>Liberar</b> no painel /admin.</p>")
        await mail(e, ped["email"], "Pagamento confirmado - Divulga CDs",
                   f"<p>Recebemos seu pagamento de <b>{t}</b>. 🎶</p>"
                   "<p>Em breve você receberá o acesso à pasta no Google Drive neste e-mail.</p>")
    return {"ok": True}
