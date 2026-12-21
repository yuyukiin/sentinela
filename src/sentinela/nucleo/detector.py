"""Procura dados sensíveis em um texto. As regras moram em `web/regras.json`.

O arquivo é o mesmo que a página usa, então o navegador e o Python nunca discordam sobre o que é
um achado.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import validadores
from .modelo import Achado, Local

MARGEM = 48
LOCAIS_POR_ACHADO = 20
MAXIMO = 1000
_PASTA = Path(__file__).resolve().parents[1]
_PONTO = "•"

_ZONAS = re.compile(
    r"(?P<comentario><!--[\s\S]*?(?:-->|$))"
    r"|(?P<script><script\b[^>]{0,5000}>[\s\S]*?(?:</script|$))"
    r"|(?P<etiqueta><[a-z!/][^>]{0,5000}>)",
    re.IGNORECASE | re.ASCII,
)
_NOME_DA_ZONA = {
    "comentario": "comentário HTML",
    "script": "script na página",
    "etiqueta": "atributo HTML",
}
_NOME_DO_TIPO = {"js": "arquivo JavaScript", "json": "arquivo JSON"}


@dataclass(frozen=True, slots=True)
class Regra:
    id: str
    nome: str
    grupo: str
    nivel: str
    padrao: re.Pattern[str]
    valida: Callable[[str], bool] | None
    inteiro: bool
    mascara: tuple[int, int]
    conselho: str


@dataclass(frozen=True, slots=True)
class Ocorrencia:
    regra: Regra
    ini: int
    fim: int
    valor: str


def pasta_web() -> Path:
    """No repositório a página fica em `web/`; no pacote instalado, dentro dele."""
    instalada = _PASTA / "web"
    return instalada if instalada.is_dir() else _PASTA.parents[1] / "web"


@cache
def regras() -> tuple[tuple[Regra, ...], tuple[str, ...]]:
    dados = json.loads((pasta_web() / "regras.json").read_text(encoding="utf-8"))
    validador = {
        "cpf": validadores.cpf,
        "cnpj": validadores.cnpj,
        "luhn": validadores.luhn,
        "segredo": validadores.segredo,
        "email": validadores.email,
        "ddd": validadores.ddd(frozenset(dados["ddds"].split())),
    }
    lidas = tuple(
        Regra(
            id=r["id"],
            nome=r["nome"],
            grupo=r["grupo"],
            nivel=r["nivel"],
            padrao=re.compile(
                r["padrao"], re.ASCII | (re.IGNORECASE if r.get("ignora_caixa") else 0)
            ),
            valida=validador.get(r.get("validador", "")),
            inteiro=r.get("inteiro", False),
            mascara=(r["mascara"][0], r["mascara"][1]),
            conselho=r["conselho"],
        )
        for r in dados["regras"]
    )
    return lidas, tuple(dados["niveis"])


def mascara(regra: Regra, valor: str) -> str:
    """Esconde o miolo do valor. O relatório ajuda a achar o dado sem vazar de novo."""
    if regra.id == "email":
        usuario, _, dominio = valor.rpartition("@")
        return f"{usuario[0]}{_PONTO * 5}@{dominio}"
    inicio, fim = regra.mascara
    if inicio + fim >= len(valor):
        return valor if regra.id == "chave-privada" else _PONTO * 8
    miolo = valor[inicio : len(valor) - fim]
    if len(miolo) > 16:
        escondido = _PONTO * 12
    else:
        escondido = re.sub(r"[A-Za-z0-9]", _PONTO, miolo, flags=re.ASCII)
        if regra.id == "segredo-no-codigo" or regra.id == "banco-com-senha":
            escondido = _PONTO * 8
    return valor[:inicio] + escondido + valor[len(valor) - fim :]


def procura(texto: str) -> list[Ocorrencia]:
    """Todas as ocorrências, sem sobreposição. A ordem das regras decide quem fica com o trecho."""
    achadas: list[Ocorrencia] = []
    ocupados: list[tuple[int, int]] = []
    for regra in regras()[0]:
        for casado in regra.padrao.finditer(texto):
            grupo = 1 if casado.re.groups and not regra.inteiro else 0
            ini, fim = casado.span(grupo)
            valor = texto[ini:fim]
            if regra.valida and not regra.valida(valor):
                continue
            n = bisect_right(ocupados, (ini, fim))
            if (n and ocupados[n - 1][1] > ini) or (n < len(ocupados) and ocupados[n][0] < fim):
                continue
            ocupados.insert(n, (ini, fim))
            achadas.append(Ocorrencia(regra, ini, fim, valor))
    return sorted(achadas, key=lambda o: o.ini)


def oculta(texto: str) -> str:
    """O mesmo texto com todos os achados mascarados. Endereços também podem carregar dados."""
    return _recorta(texto, 0, len(texto), procura(texto))


def _recorta(texto: str, ini: int, fim: int, ocorrencias: list[Ocorrencia]) -> str:
    """Trecho de `texto` com os achados mascarados, inclusive os que caem na borda."""
    partes, i = [], ini
    n = bisect_right(ocorrencias, ini, key=lambda o: o.fim)
    while n < len(ocorrencias) and ocorrencias[n].ini < fim:
        o = ocorrencias[n]
        partes += [texto[i : max(i, o.ini)], mascara(o.regra, o.valor)]
        i, n = max(i, o.fim), n + 1
    partes.append(texto[i : max(i, fim)])
    return "".join(partes)


class _Texto:
    """Um arquivo lido, com o que é preciso para dizer onde cada achado está."""

    def __init__(self, url: str, texto: str, tipo: str, ocorrencias: list[Ocorrencia]) -> None:
        self._url, self._texto, self._tipo = oculta(url), texto, tipo
        self._ocorrencias = ocorrencias
        self._quebras = [m.start() for m in re.finditer("\n", texto)]
        self._zonas = (
            [(m.start(), m.end(), m.lastgroup or "") for m in _ZONAS.finditer(texto)]
            if tipo == "html"
            else []
        )

    def local(self, ocorrencia: Ocorrencia) -> Local:
        n = bisect_right(self._quebras, ocorrencia.ini - 1)
        comeco_linha = self._quebras[n - 1] + 1 if n else 0
        fim_linha = self._quebras[n] if n < len(self._quebras) else len(self._texto)
        ini = max(comeco_linha, ocorrencia.ini - MARGEM)
        fim = min(max(fim_linha, ocorrencia.fim), ocorrencia.fim + MARGEM)
        trecho = _recorta(self._texto, ini, fim, self._ocorrencias)
        return Local(
            self._url,
            n + 1,
            ocorrencia.ini - comeco_linha + 1,
            self._onde(ocorrencia.ini),
            " ".join(trecho.split()),
        )

    def _onde(self, posicao: int) -> str:
        if self._tipo != "html":
            return _NOME_DO_TIPO.get(self._tipo, "arquivo de texto")
        n = bisect_right(self._zonas, posicao, key=lambda z: z[0]) - 1
        if n >= 0 and posicao < self._zonas[n][1]:
            return _NOME_DA_ZONA[self._zonas[n][2]]
        return "texto da página"


class Detector:
    """Acumula os achados de vários arquivos, juntando o mesmo valor visto em lugares diferentes."""

    def __init__(self) -> None:
        self._achados: dict[tuple[str, str], Achado] = {}

    def le(self, url: str, texto: str, tipo: str) -> bool:
        """Lê um arquivo e diz se ele trouxe algum achado."""
        ocorrencias = procura(texto)
        lido = _Texto(url, texto, tipo, ocorrencias) if ocorrencias else None
        for ocorrencia in ocorrencias:
            regra, chave = ocorrencia.regra, (ocorrencia.regra.id, ocorrencia.valor)
            achado = self._achados.get(chave)
            if achado is None:
                if len(self._achados) >= MAXIMO:
                    continue
                achado = self._achados[chave] = Achado(
                    regra.id,
                    regra.nome,
                    regra.grupo,
                    regra.nivel,
                    mascara(regra, ocorrencia.valor),
                    regra.conselho,
                )
            achado.total += 1
            if lido and len(achado.locais) < LOCAIS_POR_ACHADO:
                achado.locais.append(lido.local(ocorrencia))
        return bool(ocorrencias)

    def achados(self) -> list[Achado]:
        """Do mais grave para o mais leve; no empate, na ordem em que apareceram."""
        niveis = regras()[1]
        return sorted(self._achados.values(), key=lambda a: niveis.index(a.nivel))
