import html
from fastapi import APIRouter, Request, HTTPException, Depends
from pydantic import BaseModel

from core import env, rows, run, mail, asset, admin

router = APIRouter()


@router.get("/admin")
async def admin_page(request: Request, _=Depends(admin)):
    return await asset(env(request), "admin.html")


@router.get("/api/admin/pedidos")
async def a_pedidos(request: Request, _=Depends(admin)):
    return await rows(env(request),
        "SELECT p.id, p.email, p.status, p.valor_centavos, p.criado_em, p.liberado_em, pr.titulo "
        "FROM pedidos p JOIN produtos pr ON pr.id=p.produto_id ORDER BY p.id DESC LIMIT 300")


@router.post("/api/admin/pedidos/{oid}/liberar")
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


@router.get("/api/admin/produtos")
async def a_produtos(request: Request, _=Depends(admin)):
    return await rows(env(request), "SELECT * FROM produtos ORDER BY id DESC")


@router.post("/api/admin/produtos")
async def a_criar(p: Produto, request: Request, _=Depends(admin)):
    _valida(p)
    await run(env(request), "INSERT INTO produtos(titulo,descricao,preco_centavos,drive_url,previa_url,ativo) "
              "VALUES(?,?,?,?,?,?)", p.titulo.strip(), p.descricao, p.preco_centavos, p.drive_url, p.previa_url, p.ativo)
    return {"ok": True}


@router.put("/api/admin/produtos/{pid}")
async def a_editar(pid: int, p: Produto, request: Request, _=Depends(admin)):
    _valida(p)
    await run(env(request), "UPDATE produtos SET titulo=?,descricao=?,preco_centavos=?,drive_url=?,previa_url=?,ativo=? "
              "WHERE id=?", p.titulo.strip(), p.descricao, p.preco_centavos, p.drive_url, p.previa_url, p.ativo, pid)
    return {"ok": True}
