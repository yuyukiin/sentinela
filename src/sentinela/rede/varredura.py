"""Percorre um site e entrega eventos conforme lê: `inicio`, `pagina`, `achado` e `fim`."""

from __future__ import annotations

import asyncio
import time
import zlib
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from .. import __version__
from ..nucleo.detector import Detector, oculta
from ..nucleo.modelo import Pagina, como_dict
from .links import extrai, origem
from .seguranca import DestinoProibido, resolve

AGENTE = f"Sentinela/{__version__} (+https://github.com/yuyukiin/sentinela)"
_REDIRECIONA = (301, 302, 303, 307, 308)


@dataclass(frozen=True, slots=True)
class Limites:
    paginas: int = 30
    profundidade: int = 3
    simultaneas: int = 4
    pausa: float = 0.1
    bytes_por_pagina: int = 2_000_000
    prazo: float = 15.0
    duracao: float = 90.0
    permite_local: bool = False
    portas: frozenset[int] | None = None  # None libera todas


@dataclass(frozen=True, slots=True)
class _Resposta:
    url: str
    status: int
    tipo: str | None
    texto: str
    tamanho: int


def normaliza_url(url: str) -> str:
    """Aceita `meusite.com.br` e devolve um endereço completo, ou explica o que está errado."""
    url = url.strip()
    if "://" not in url:
        local = url.partition("/")[0].partition(":")[0] in ("localhost", "127.0.0.1")
        url = f"{'http' if local else 'https'}://{url}"
    try:
        partes = urlsplit(url)
        _ = partes.port
    except ValueError as erro:
        raise ValueError("Este link não parece um endereço válido.") from erro
    if partes.scheme not in ("http", "https"):
        raise ValueError("O link precisa começar com http:// ou https://.")
    if not partes.hostname or " " in url:
        raise ValueError("Este link não parece um endereço válido.")
    if partes.username or partes.password:
        raise ValueError("Tire o usuário e a senha do link.")
    return urlunsplit((partes.scheme, partes.netloc, partes.path or "/", partes.query, ""))


def _classifica(tipo_mime: str, url: str) -> str | None:
    mime = tipo_mime.partition(";")[0].strip().lower()
    if mime in ("text/html", "application/xhtml+xml"):
        return "html"
    if "javascript" in mime or "ecmascript" in mime:
        return "js"
    if "json" in mime or urlsplit(url).path.endswith(".map"):
        return "json"
    return "texto" if mime.startswith("text/") or "xml" in mime else None


class _Navegador:
    """Cliente HTTP que confere o destino antes de cada conexão, redirecionamentos incluídos."""

    def __init__(self, limites: Limites) -> None:
        self._limites = limites
        self._cliente = httpx.AsyncClient(
            timeout=limites.prazo,
            headers={
                "User-Agent": AGENTE,
                "Accept": "text/html,*/*;q=0.8",
                "Accept-Encoding": "gzip",
            },
            trust_env=False,
        )

    async def fecha(self) -> None:
        await self._cliente.aclose()

    async def busca(self, url: str, fixa: tuple[str, str, int | None] | None = None) -> _Resposta:
        # O prazo do cliente vale por leitura; este vale para a resposta inteira.
        async with asyncio.timeout(self._limites.prazo * 2):
            return await self._segue(url, fixa)

    async def _segue(self, url: str, fixa: tuple[str, str, int | None] | None) -> _Resposta:
        for _ in range(5):
            async with self._abre(await self._pedido(url)) as resposta:
                destino = resposta.headers.get("location")
                if resposta.status_code in _REDIRECIONA and destino:
                    url = normaliza_url(urljoin(url, destino))
                    if fixa and origem(url) != fixa:
                        raise DestinoProibido("redireciona para outro site")
                    continue
                tipo = _classifica(resposta.headers.get("content-type", ""), url)
                corpo = await self._le(resposta) if tipo else b""
                texto = corpo.decode(self._codificacao(resposta), errors="replace")
                return _Resposta(url, resposta.status_code, tipo, texto, len(corpo))
        raise DestinoProibido("redireciona sem parar")

    async def _pedido(self, url: str) -> httpx.Request:
        endereco = httpx.URL(url)
        porta = endereco.port or (443 if endereco.scheme == "https" else 80)
        if self._limites.portas and porta not in self._limites.portas:
            raise DestinoProibido("só leio sites nas portas 80 e 443")
        ip = await resolve(endereco.host, porta, self._limites.permite_local)
        return self._cliente.build_request(
            "GET",
            endereco.copy_with(host=ip),
            headers={"Host": endereco.netloc.decode("ascii")},
            extensions={"sni_hostname": endereco.raw_host.decode("ascii")},
        )

    def _abre(self, pedido: httpx.Request) -> _Aberta:
        return _Aberta(self._cliente, pedido)

    async def _le(self, resposta: httpx.Response) -> bytes:
        """Lê até o limite. A descompressão também para nele, contra arquivos-bomba."""
        limite = self._limites.bytes_por_pagina
        codificacao = resposta.headers.get("content-encoding", "identity").strip().lower()
        if codificacao not in ("", "identity", "gzip", "x-gzip", "deflate"):
            raise DestinoProibido("usa uma compressão que não leio")
        zip_ = None if codificacao in ("", "identity") else zlib.decompressobj(47)
        corpo = bytearray()
        async for parte in resposta.aiter_raw():
            try:
                corpo += zip_.decompress(parte, limite - len(corpo)) if zip_ else parte
            except zlib.error as erro:
                raise DestinoProibido("a compressão da página está com defeito") from erro
            if len(corpo) >= limite:
                break
        return bytes(corpo[:limite])

    @staticmethod
    def _codificacao(resposta: httpx.Response) -> str:
        nome = resposta.charset_encoding or "utf-8"
        try:
            "".encode(nome)
        except LookupError:
            return "utf-8"
        return nome


class _Aberta:
    def __init__(self, cliente: httpx.AsyncClient, pedido: httpx.Request) -> None:
        self._cliente, self._pedido = cliente, pedido

    async def __aenter__(self) -> httpx.Response:
        self._resposta = await self._cliente.send(self._pedido, stream=True)
        return self._resposta

    async def __aexit__(self, *_: object) -> None:
        await self._resposta.aclose()


async def _le_robots(navegador: _Navegador, url: str) -> RobotFileParser:
    robots = RobotFileParser()
    endereco = urljoin(url, "/robots.txt")
    try:
        resposta = await navegador.busca(endereco, origem(url))
    except (httpx.HTTPError, TimeoutError, DestinoProibido, ValueError):
        robots.parse([])
        return robots
    if resposta.status >= 500:  # RFC 9309: erro do servidor significa acesso negado
        robots.parse(["User-agent: *", "Disallow: /"])
    else:
        robots.parse(resposta.texto.splitlines() if resposta.status < 400 else [])
    return robots


def _evento(pagina: Pagina) -> dict[str, Any]:
    return {"tipo": "pagina", **como_dict(pagina), "url": oculta(pagina.url)}


async def varre(url: str, limites: Limites | None = None) -> AsyncGenerator[dict[str, Any], None]:
    limites = limites or Limites()
    inicio = time.monotonic()
    navegador = _Navegador(limites)
    detector = Detector()
    lidas = 0
    try:
        # A primeira página pode redirecionar (http para https, com e sem www).
        primeira = await navegador.busca(normaliza_url(url))
        raiz, casa = primeira.url, origem(primeira.url)
        robots = await _le_robots(navegador, raiz)
        yield {"tipo": "inicio", "url": oculta(raiz), "limite": limites.paginas}
        if not robots.can_fetch(AGENTE, raiz):
            raise DestinoProibido("o robots.txt deste site não permite a leitura")

        vistas = {raiz}
        fila: list[tuple[str, int]] = [(raiz, 0)]
        prontas = {raiz: primeira}
        visitadas = 0

        async def le(alvo: str) -> _Resposta | Pagina:
            if alvo in prontas:
                return prontas.pop(alvo)
            if not robots.can_fetch(AGENTE, alvo):
                return Pagina(alvo, "ignorada", "bloqueada pelo robots.txt")
            try:
                return await navegador.busca(alvo, casa)
            except (httpx.TimeoutException, TimeoutError):
                return Pagina(alvo, "erro", "demorou demais para responder")
            except (httpx.HTTPError, httpx.InvalidURL):
                return Pagina(alvo, "erro", "não respondeu")
            except (DestinoProibido, ValueError) as erro:
                return Pagina(alvo, "ignorada", str(erro))

        while fila and visitadas < limites.paginas:
            if time.monotonic() - inicio > limites.duracao:
                break
            vagas = min(limites.simultaneas, limites.paginas - visitadas)
            lote, fila = fila[:vagas], fila[vagas:]
            visitadas += len(lote)
            respostas = await asyncio.gather(*(le(alvo) for alvo, _ in lote))
            for (alvo, nivel), resposta in zip(lote, respostas, strict=True):
                if isinstance(resposta, Pagina):
                    yield _evento(resposta)
                    continue
                if resposta.status >= 400:
                    pagina = Pagina(alvo, "erro", f"respondeu {resposta.status}")
                    yield _evento(pagina)
                    continue
                if resposta.tipo is None:
                    pagina = Pagina(alvo, "ignorada", "não é texto")
                    yield _evento(pagina)
                    continue
                lidas += 1
                achou = await asyncio.to_thread(
                    detector.le, resposta.url, resposta.texto, resposta.tipo
                )
                pagina = Pagina(resposta.url, "lida", resposta.tipo, resposta.tamanho)
                yield _evento(pagina)
                if achou:
                    yield {"tipo": "achados", "achados": [como_dict(a) for a in detector.achados()]}
                if nivel < limites.profundidade:
                    for link in extrai(resposta.url, resposta.texto, resposta.tipo):
                        if link not in vistas:
                            vistas.add(link)
                            fila.append((link, nivel + 1))
            await asyncio.sleep(limites.pausa)
        yield {
            "tipo": "fim",
            "lidas": lidas,
            "restantes": len(fila),
            "segundos": round(time.monotonic() - inicio, 1),
        }
    finally:
        await navegador.fecha()
