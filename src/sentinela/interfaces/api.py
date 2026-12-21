"""API e página web. A varredura sai em NDJSON, um evento por linha, para a tela acompanhar."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..nucleo.detector import pasta_web
from ..rede.seguranca import DestinoProibido
from ..rede.varredura import Limites, normaliza_url, varre

PUBLICO = os.environ.get("SENTINELA_PUBLICO", "") == "1"
POR_MINUTO = int(os.environ.get("SENTINELA_LIMITE_POR_MINUTO", "4"))
TOTAL_POR_MINUTO = int(os.environ.get("SENTINELA_TOTAL_POR_MINUTO", "30"))
SIMULTANEAS = int(os.environ.get("SENTINELA_SIMULTANEAS", "3"))

app = FastAPI(title="Sentinela", version=__version__, docs_url="/api/docs", redoc_url=None)
_vagas = asyncio.Semaphore(SIMULTANEAS)
_pedidos: dict[str, deque[float]] = defaultdict(deque)


class Pedido(BaseModel):
    url: str = Field(max_length=2000)
    autorizado: bool = False


def _controla_ritmo(ip: str) -> None:
    """Limita por visitante e no total, porque o IP informado por um proxy pode ser forjado."""
    agora = time.monotonic()
    for quem in list(_pedidos):
        fila = _pedidos[quem]
        while fila and agora - fila[0] > 60:
            fila.popleft()
        if not fila:
            del _pedidos[quem]
    total = sum(len(fila) for fila in _pedidos.values())
    if len(_pedidos.get(ip, ())) >= POR_MINUTO or total >= TOTAL_POR_MINUTO:
        raise HTTPException(429, "Muitas varreduras seguidas. Espere um minuto.")
    _pedidos[ip].append(agora)


@app.get("/api/saude")
def saude() -> dict[str, str]:
    return {"situacao": "ok", "versao": __version__}


@app.post("/api/varreduras")
async def cria_varredura(pedido: Pedido, request: Request) -> StreamingResponse:
    if not pedido.autorizado:
        raise HTTPException(403, "Confirme que o site é seu ou que você tem autorização.")
    try:
        url = normaliza_url(pedido.url)
    except ValueError as erro:
        raise HTTPException(422, str(erro)) from erro
    if PUBLICO:
        _controla_ritmo(request.client.host if request.client else "?")

    async def eventos() -> AsyncIterator[str]:
        async with _vagas:
            try:
                async for evento in varre(url, Limites(permite_local=not PUBLICO)):
                    yield json.dumps(evento, ensure_ascii=False) + "\n"
            except (DestinoProibido, ValueError) as erro:
                yield _erro(f"Não deu para ler o site: {erro}.")
            except httpx.HTTPError:
                yield _erro("O site não respondeu. Confira o endereço e tente de novo.")

    return StreamingResponse(
        eventos(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


def _erro(mensagem: str) -> str:
    return json.dumps({"tipo": "erro", "mensagem": mensagem}, ensure_ascii=False) + "\n"


app.mount("/", StaticFiles(directory=pasta_web(), html=True), name="web")
