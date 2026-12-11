import secrets
import httpx
from fastapi import Request, HTTPException, Depends
from fastapi.responses import Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic()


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
