import re
import html
import secrets
import httpx
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from workers import asgi

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
Default = asgi.entrypoint(app)
basic = HTTPBasic()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------- utilidades ----------
def env(req: Request):
    return req.scope["env"]


def _py(x):
    return x.to_py() if hasattr(x, "to_py") else x


async def rows(e, sql, *args):
    r = await e.DB.prepare(sql).bind(*args).all()
    return [_py(i) for i in _py(r.results)]


async def run(e, sql, *args):
    await e.DB.prepare(sql).bind(*args).run()


async def mail(e, to, subject, corpo):
    try:
        async with httpx.AsyncClient(timeout=20) as h:
            await h.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {e.RESEND_API_KEY}"},
                json={"from": str(e.MAIL_FROM), "to": [to], "subject": subject, "html": corpo},
            )
    except Exception as ex:  # e-mail nunca derruba o fluxo
        print("erro ao enviar e-mail:", ex)


async def asset(e, path):
    r = await e.ASSETS.fetch(f"https://assets.local/{path}")
    # O Response do Python Workers tem .bytes(); o do JS puro tem .arrayBuffer(). Aceita os dois.
    dados = await (r.bytes() if hasattr(r, "bytes") else r.arrayBuffer())
    corpo = bytes(_py(dados))
    try:
        tipo = r.headers.get("content-type")
    except Exception:
        tipo = None
    return Response(content=corpo, status_code=int(r.status), headers={"content-type": str(tipo)} if tipo else {})


def admin(request: Request, cred: HTTPBasicCredentials = Depends(basic)):
    senha = str(env(request).ADMIN_PASSWORD).encode()
    if not secrets.compare_digest(cred.password.encode(), senha):
        raise HTTPException(401, "Acesso negado", headers={"WWW-Authenticate": "Basic"})


# ---------- loja ----------
@app.get("/api/produtos")
async def listar(request: Request):
    return await rows(env(request),
        "SELECT id, titulo, descricao, preco_centavos, previa_url FROM produtos WHERE ativo=1 ORDER BY id DESC")


@app.get("/api/produtos/{pid}")
async def detalhe(pid: int, request: Request):
    r = await rows(env(request),
        "SELECT id, titulo, descricao, preco_centavos, previa_url FROM produtos WHERE id=? AND ativo=1", pid)
    if not r:
        raise HTTPException(404, "Repertório não encontrado")
    return r[0]


class Compra(BaseModel):
    produto_id: int
    email: str


@app.post("/api/comprar")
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


@app.post("/api/webhook/mercadopago")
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


# ---------- admin ----------
@app.get("/admin")
async def admin_page(request: Request, _=Depends(admin)):
    return await asset(env(request), "admin.html")


@app.get("/api/admin/pedidos")
async def a_pedidos(request: Request, _=Depends(admin)):
    return await rows(env(request),
        "SELECT p.id, p.email, p.status, p.valor_centavos, p.criado_em, p.liberado_em, pr.titulo "
        "FROM pedidos p JOIN produtos pr ON pr.id=p.produto_id ORDER BY p.id DESC LIMIT 300")


@app.post("/api/admin/pedidos/{oid}/liberar")
async def a_liberar(oid: int, request: Request, _=Depends(admin)):
    e = env(request)
    r = await rows(e, "UPDATE pedidos SET status='liberado', liberado_em=datetime('now') "
                      "WHERE id=? AND status='pago' RETURNING email, produto_id", oid)
    if not r:
        raise HTTPException(409, "Pedido não está aguardando liberação")
    pr = (await rows(e, "SELECT titulo, drive_url FROM produtos WHERE id=?", r[0]["produto_id"]))[0]
    link = pr["drive_url"]
    botao = (f'<p><a href="{html.escape(link)}">Abrir pasta no Google Drive</a></p>' if link.startswith("http") else "")
    await mail(e, r[0]["email"], "Seu repertório foi liberado! - Divulga CDs",
               f"<p>Seu acesso a <b>{html.escape(pr['titulo'])}</b> foi liberado. 🎉</p>{botao}"
               "<p>A pasta foi compartilhada com este e-mail. Se aparecer 'Solicitar acesso', abra com a conta Google "
               "deste mesmo e-mail. Você também encontra em <i>Compartilhados comigo</i> no Drive.</p>")
    return {"ok": True}


class Produto(BaseModel):
    titulo: str
    descricao: str = ""
    preco_centavos: int
    drive_url: str = ""
    previa_url: str = ""
    ativo: int = 1


def _valida(p: Produto):
    if not p.titulo.strip() or p.preco_centavos <= 0:
        raise HTTPException(400, "Título e preço são obrigatórios")
    for link in (p.drive_url, p.previa_url):  # só http(s): evita links tipo javascript:
        if link.strip() and not link.strip().lower().startswith(("http://", "https://")):
            raise HTTPException(400, "Os links precisam começar com http:// ou https://")


@app.get("/api/admin/produtos")
async def a_produtos(request: Request, _=Depends(admin)):
    return await rows(env(request), "SELECT * FROM produtos ORDER BY id DESC")


@app.post("/api/admin/produtos")
async def a_criar(p: Produto, request: Request, _=Depends(admin)):
    _valida(p)
    await run(env(request), "INSERT INTO produtos(titulo,descricao,preco_centavos,drive_url,previa_url,ativo) "
              "VALUES(?,?,?,?,?,?)", p.titulo.strip(), p.descricao, p.preco_centavos, p.drive_url, p.previa_url, p.ativo)
    return {"ok": True}


@app.put("/api/admin/produtos/{pid}")
async def a_editar(pid: int, p: Produto, request: Request, _=Depends(admin)):
    _valida(p)
    await run(env(request), "UPDATE produtos SET titulo=?,descricao=?,preco_centavos=?,drive_url=?,previa_url=?,ativo=? "
              "WHERE id=?", p.titulo.strip(), p.descricao, p.preco_centavos, p.drive_url, p.previa_url, p.ativo, pid)
    return {"ok": True}


# ---------- arquivos estáticos (sempre por último) ----------
@app.get("/{path:path}")
async def frontend(path: str, request: Request):
    if path.startswith("admin"):  # a pagina do painel só sai pela rota protegida /admin
        raise HTTPException(404)
    return await asset(env(request), path)
