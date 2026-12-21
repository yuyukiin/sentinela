"""Junta os eventos da varredura em um relatório e grava em JSON ou CSV."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

Relatorio = dict[str, Any]


async def monta(
    eventos: AsyncIterator[dict[str, Any]], avisa: Callable[[dict[str, Any]], None] = lambda _: None
) -> Relatorio:
    relatorio: Relatorio = {"url": "", "paginas": [], "achados": []}
    async for evento in eventos:
        avisa(evento)
        tipo = evento["tipo"]
        resto = {k: v for k, v in evento.items() if k != "tipo"}
        if tipo == "inicio":
            relatorio["url"] = evento["url"]
        elif tipo == "pagina":
            relatorio["paginas"].append(resto)
        elif tipo == "achados":
            relatorio["achados"] = evento["achados"]
        else:
            relatorio["resumo"] = resto
    return relatorio


def em_json(relatorio: Relatorio) -> str:
    return json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n"


def _celula(texto: str) -> str:
    """Neutraliza textos que uma planilha executaria como fórmula."""
    return f"'{texto}" if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


def em_csv(relatorio: Relatorio) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, lineterminator="\n")
    escritor.writerow(["nivel", "dado", "valor", "url", "linha", "coluna", "onde", "trecho"])
    for a in relatorio["achados"]:
        for lugar in a["locais"]:
            campos = [a["nivel"], a["nome"], a["valor"], lugar["url"], str(lugar["linha"])]
            campos += [str(lugar["coluna"]), lugar["onde"], lugar["trecho"]]
            escritor.writerow([_celula(c) for c in campos])
    return saida.getvalue()
