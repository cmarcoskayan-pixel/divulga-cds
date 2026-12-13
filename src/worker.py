from fastapi import FastAPI, Request, HTTPException
from workers import asgi

from core import env, asset
import loja
import painel
import extras

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
Default = asgi.entrypoint(app)

app.include_router(loja.router)
app.include_router(painel.router)
app.include_router(extras.router)


# ---------- arquivos estáticos (sempre por último) ----------
@app.get("/{path:path}")
async def frontend(path: str, request: Request):
    if path.startswith("admin"):  # a pagina do painel só sai pela rota protegida /admin
        raise HTTPException(404)
    return await asset(env(request), path)
