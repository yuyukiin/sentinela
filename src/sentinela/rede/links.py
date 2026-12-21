"""Descobre o que mais ler a partir de uma página: links, scripts, frames e mapas de código."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

_ATRIBUTOS = {"a": "href", "script": "src", "iframe": "src", "frame": "src"}
_BINARIOS = re.compile(
    r"\.(?:png|jpe?g|gif|webp|avif|svg|ico|bmp|mp[34]|webm|ogg|wav|mov|pdf|zip|gz|rar|7z|exe|dmg"
    r"|woff2?|ttf|otf|eot|docx?|xlsx?|pptx?|css)$",
    re.IGNORECASE,
)
_MAPA = re.compile(r"//[#@] sourceMappingURL=(\S+)")


class _Coletor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        atributos = dict(attrs)
        if tag == "base" and self.base is None:
            self.base = atributos.get("href")
        elif valor := atributos.get(_ATRIBUTOS.get(tag, "")):
            self.links.append(valor)


def origem(url: str) -> tuple[str, str, int | None]:
    partes = urlsplit(url)
    porta = partes.port or {"http": 80, "https": 443}.get(partes.scheme)
    return partes.scheme, partes.hostname or "", porta


def extrai(url: str, texto: str, tipo: str) -> list[str]:
    """Endereços da mesma origem, sem repetição e na ordem em que aparecem."""
    base, brutos = url, []
    if tipo == "html":
        coletor = _Coletor()
        coletor.feed(texto)
        base, brutos = urljoin(url, coletor.base or ""), coletor.links
    elif tipo == "js":
        brutos = [m for m in _MAPA.findall(texto) if not m.startswith("data:")]
    saida: dict[str, None] = {}
    for bruto in brutos:
        try:
            alvo = urldefrag(urljoin(base, bruto.strip())).url
            mesma = origem(alvo) == origem(url)
        except ValueError:
            continue
        if mesma and not _BINARIOS.search(urlsplit(alvo).path):
            saida[alvo] = None
    return list(saida)
