from urllib.parse import quote

from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from pyodide.ffi import to_js

from core import env, rows, run, admin, _py

router = APIRouter()

VIDEO_MAX = 25 * 1024 * 1024  # limite do KV por valor
VIDEO_TIPOS = {"video/mp4", "video/webm", "video/quicktime"}
EVENTOS = {"home", "video", "produto", "compra"}

PADRAO = {
    "instagram_url": "https://www.instagram.com/divulga_cds02/",
    "whatsapp": "5577992059362",
    "suamusica_url": "",
}


async def _config(e):
    cfg = dict(PADRAO)
    for r in await rows(e, "SELECT chave, valor FROM config"):
        cfg[r["chave"]] = r["valor"]
    return cfg


# ---------- publico ----------
@router.get("/api/config")
async def config_publica(request: Request):
    e = env(request)
    cfg = await _config(e)
    versao = cfg.get("video_versao")
    return {
        "instagram_url": cfg["instagram_url"],
        "whatsapp": cfg["whatsapp"],
        "suamusica_url": cfg["suamusica_url"],
        # sem video enviado pelo painel, usa o arquivo padrao do site
        "video_url": f"/api/video?v={quote(versao)}" if versao else "/abertura.mp4",
    }


class Evento(BaseModel):
    tipo: str
    produto_id: int | None = None


@router.post("/api/evento")
async def evento(ev: Evento, request: Request):
    if ev.tipo not in EVENTOS:
        raise HTTPException(400, "Evento invalido")
    await run(env(request), "INSERT INTO eventos(tipo, produto_id) VALUES(?,?)", ev.tipo, ev.produto_id)
    return {"ok": True}


@router.get("/api/video")
async def video(request: Request):
    e = env(request)
    dados = await e.KV.get("video", "arrayBuffer")
    if dados is None:
        raise HTTPException(404, "Sem video")
    corpo = bytes(_py(dados).to_py()) if hasattr(_py(dados), "to_py") else bytes(_py(dados))
    tipo = (await _config(e)).get("video_tipo", "video/mp4")
    total = len(corpo)
    cab = {"Accept-Ranges": "bytes", "Content-Type": tipo, "Cache-Control": "public, max-age=3600"}

    # Safari/iOS exigem suporte a Range para tocar video
    rng = request.headers.get("range", "")
    if rng.startswith("bytes="):
        ini, _, fim = rng[6:].partition("-")
        try:
            if ini == "":
                n = int(fim)
                a, b = max(total - n, 0), total - 1
            else:
                a, b = int(ini), (int(fim) if fim else total - 1)
            b = min(b, total - 1)
            if a > b:
                raise ValueError
        except ValueError:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{total}"})
        cab["Content-Range"] = f"bytes {a}-{b}/{total}"
        return Response(content=corpo[a:b + 1], status_code=206, headers=cab)
    return Response(content=corpo, headers=cab)


# ---------- painel ----------
@router.post("/api/admin/video")
async def a_video(request: Request, _=Depends(admin)):
    e = env(request)
    tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if tipo not in VIDEO_TIPOS:
        raise HTTPException(400, "Envie um video MP4, WebM ou MOV")
    corpo = await request.body()
    if not corpo or len(corpo) > VIDEO_MAX:
        raise HTTPException(400, "Video vazio ou maior que 25 MB")
    await e.KV.put("video", to_js(corpo))
    await run(e, "INSERT INTO config(chave, valor) VALUES('video_tipo', ?) "
                 "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", tipo)
    await run(e, "INSERT INTO config(chave, valor) VALUES('video_versao', datetime('now')) "
                 "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor")
    return {"ok": True}


@router.delete("/api/admin/video")
async def a_video_padrao(request: Request, _=Depends(admin)):
    e = env(request)
    await e.KV.delete("video")
    await run(e, "DELETE FROM config WHERE chave IN ('video_tipo','video_versao')")
    return {"ok": True}


class Config(BaseModel):
    instagram_url: str = ""
    whatsapp: str = ""
    suamusica_url: str = ""


@router.get("/api/admin/config")
async def a_config(request: Request, _=Depends(admin)):
    cfg = await _config(env(request))
    return {k: cfg[k] for k in PADRAO}


@router.put("/api/admin/config")
async def a_config_salvar(c: Config, request: Request, _=Depends(admin)):
    e = env(request)
    for link in (c.instagram_url, c.suamusica_url):
        if link.strip() and not link.strip().lower().startswith(("http://", "https://")):
            raise HTTPException(400, "Os links precisam comecar com http:// ou https://")
    zap = "".join(ch for ch in c.whatsapp if ch.isdigit())
    if len(zap) in (10, 11):  # DDD + numero: acrescenta o codigo do Brasil
        zap = "55" + zap
    for k, v in (("instagram_url", c.instagram_url.strip()), ("whatsapp", zap),
                 ("suamusica_url", c.suamusica_url.strip())):
        await run(e, "INSERT INTO config(chave, valor) VALUES(?,?) "
                     "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", k, v)
    return {"ok": True}


@router.get("/api/admin/relatorio")
async def a_relatorio(request: Request, _=Depends(admin)):
    e = env(request)
    periodos = {}
    for nome, filtro in (("hoje", "date(criado_em)=date('now')"),
                         ("7d", "criado_em >= datetime('now','-7 days')"),
                         ("30d", "criado_em >= datetime('now','-30 days')"),
                         ("total", "1=1")):
        r = await rows(e, f"SELECT tipo, COUNT(*) AS n FROM eventos WHERE {filtro} GROUP BY tipo")
        periodos[nome] = {x["tipo"]: x["n"] for x in r}
    vendas = await rows(e,
        "SELECT status, COUNT(*) AS n, COALESCE(SUM(valor_centavos),0) AS total FROM pedidos GROUP BY status")
    por_produto = await rows(e,
        "SELECT pr.id, pr.titulo, "
        "(SELECT COUNT(*) FROM eventos v WHERE v.tipo='produto' AND v.produto_id=pr.id) AS visualizacoes, "
        "(SELECT COUNT(*) FROM eventos v WHERE v.tipo='compra' AND v.produto_id=pr.id) AS compras_iniciadas, "
        "(SELECT COUNT(*) FROM pedidos p WHERE p.produto_id=pr.id AND p.status IN ('pago','liberado')) AS vendas, "
        "(SELECT COALESCE(SUM(p.valor_centavos),0) FROM pedidos p "
        "  WHERE p.produto_id=pr.id AND p.status IN ('pago','liberado')) AS faturamento "
        "FROM produtos pr ORDER BY vendas DESC, visualizacoes DESC")
    por_dia = await rows(e,
        "SELECT date(criado_em) AS dia, COUNT(*) AS n FROM eventos WHERE tipo='home' "
        "AND criado_em >= datetime('now','-14 days') GROUP BY dia ORDER BY dia")
    return {"periodos": periodos, "vendas": vendas, "por_produto": por_produto, "por_dia": por_dia}
