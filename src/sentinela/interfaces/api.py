"""API e página web. A varredura sai em NDJSON, um evento por linha, para a tela acompanhar."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections import Counter, defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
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
POR_SITE = int(os.environ.get("SENTINELA_SITE_POR_MINUTO", "3"))
SIMULTANEAS = int(os.environ.get("SENTINELA_SIMULTANEAS", "3"))
FILA = int(os.environ.get("SENTINELA_FILA", "6"))
POR_VISITANTE = 2
ORIGENS = os.environ.get("SENTINELA_ORIGENS", "").split()
ABERTO = Limites(portas=frozenset({80, 443}))

app = FastAPI(title="Sentinela", version=__version__, docs_url="/api/docs", redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGENS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
    max_age=600,
)
_vagas = asyncio.Semaphore(SIMULTANEAS)
_ativas: Counter[str] = Counter()
_pedidos: dict[str, deque[float]] = defaultdict(deque)


class Pedido(BaseModel):
    url: str = Field(max_length=2000)
    autorizado: bool = False


def _visitante(request: Request) -> str:
    """O Render informa o IP real em True-Client-IP; X-Forwarded-For pode ser forjado."""
    return request.headers.get("true-client-ip") or (request.client.host if request.client else "?")


def _controla_ritmo(visitante: str, site: str) -> None:
    """Limita por visitante, por site lido e no total, que vale mesmo se o IP for forjado."""
    agora = time.monotonic()
    for quem in list(_pedidos):
        fila = _pedidos[quem]
        while fila and agora - fila[0] > 60:
            fila.popleft()
        if not fila:
            del _pedidos[quem]
    tetos = {
        f"visitante {visitante}": (POR_MINUTO, "Muitas varreduras seguidas. Espere um minuto."),
        f"site {site}": (POR_SITE, "Este site acabou de ser lido. Espere um minuto."),
        "total": (TOTAL_POR_MINUTO, "Muita gente usando agora. Espere um minuto."),
    }
    for quem, (teto, mensagem) in tetos.items():
        if len(_pedidos.get(quem, ())) >= teto:
            raise HTTPException(429, mensagem)
    if _ativas[visitante] >= POR_VISITANTE:
        raise HTTPException(429, "Você já tem varreduras em andamento. Espere uma terminar.")
    if _ativas.total() >= SIMULTANEAS + FILA:
        raise HTTPException(503, "A fila está cheia. Tente de novo em um minuto.")
    for quem in tetos:
        _pedidos[quem].append(agora)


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
    visitante = _visitante(request)
    if PUBLICO:
        _controla_ritmo(visitante, urlsplit(url).hostname or "")
    limites = ABERTO if PUBLICO else Limites(permite_local=True)

    async def eventos() -> AsyncIterator[str]:
        _ativas[visitante] += 1
        try:
            if _vagas.locked():
                yield _linha({"tipo": "fila"})
            async with _vagas, aclosing(varre(url, limites)) as varredura:
                async for evento in varredura:
                    yield _linha(evento)
        except (DestinoProibido, ValueError) as erro:
            yield _erro(f"Não deu para ler o site: {erro}.")
        except (httpx.HTTPError, TimeoutError):
            yield _erro("O site não respondeu. Confira o endereço e tente de novo.")
        finally:
            _ativas[visitante] -= 1
            if not _ativas[visitante]:
                del _ativas[visitante]

    return StreamingResponse(
        eventos(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )


def _linha(evento: dict[str, Any]) -> str:
    return json.dumps(evento, ensure_ascii=False) + "\n"


def _erro(mensagem: str) -> str:
    return _linha({"tipo": "erro", "mensagem": mensagem})


app.mount("/", StaticFiles(directory=pasta_web(), html=True), name="web")
