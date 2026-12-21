"""Linha de comando: `sentinela https://meusite.com.br --saida relatorio.json`."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

import httpx

from .. import __version__
from ..nucleo.detector import regras
from ..rede.seguranca import DestinoProibido
from ..rede.varredura import Limites, varre
from .relatorio import Relatorio, em_csv, em_json, monta

_ROTULOS = {"critico": "CRÍTICO", "alto": "ALTO", "medio": "MÉDIO", "baixo": "BAIXO"}


def _mostra(relatorio: Relatorio) -> None:
    for a in relatorio["achados"]:
        vezes = f" ({a['total']} vezes)" if a["total"] > 1 else ""
        print(f"\n{_ROTULOS[a['nivel']]:<8} {a['nome']}: {a['valor']}{vezes}")
        for lugar in a["locais"][:3]:
            print(f"         {lugar['url']} linha {lugar['linha']}, {lugar['onde']}")
        print(f"         {a['conselho']}")
    resumo = relatorio["resumo"]
    print(f"\n{resumo['lidas']} arquivos lidos, {len(relatorio['achados'])} achados.")
    if resumo["restantes"]:
        print(f"{resumo['restantes']} endereços ficaram de fora do limite. Use --paginas.")


def _progresso(evento: dict[str, Any]) -> None:
    if evento["tipo"] == "pagina":
        print(f"  {evento['situacao']:<9} {evento['url']}", file=sys.stderr)


def _argumentos() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sentinela", description="Aponta dados sensíveis expostos em um site."
    )
    p.add_argument("url", nargs="?", help="endereço do site")
    p.add_argument("--autorizado", action="store_true", help="o site é meu ou tenho autorização")
    p.add_argument("--paginas", type=int, default=30, help="máximo de arquivos lidos (padrão: 30)")
    p.add_argument("--profundidade", type=int, default=3, help="cliques a partir do início")
    p.add_argument("--permite-local", action="store_true", help="aceita localhost e rede interna")
    p.add_argument("--saida", type=Path, help="grava o relatório em .json ou .csv")
    p.add_argument("--falha-em", choices=regras()[1], help="sai com código 1 neste nível ou acima")
    p.add_argument("--servidor", action="store_true", help="abre a interface web local")
    p.add_argument("--porta", type=int, default=8000, help="porta do servidor (padrão: 8000)")
    p.add_argument("--version", action="version", version=__version__)
    return p


def main(argv: list[str] | None = None) -> int:
    p = _argumentos()
    args = p.parse_args(argv)
    if args.servidor:
        import uvicorn

        uvicorn.run("sentinela.interfaces.api:app", host="127.0.0.1", port=args.porta)
        return 0
    if not args.url:
        p.error("informe o endereço do site ou use --servidor")
    if not args.autorizado:
        p.error("confirme com --autorizado que o site é seu ou que você tem autorização")

    limites = Limites(
        paginas=args.paginas, profundidade=args.profundidade, permite_local=args.permite_local
    )
    try:
        relatorio = asyncio.run(monta(varre(args.url, limites), _progresso))
    except (ValueError, DestinoProibido) as erro:
        print(f"sentinela: {erro}", file=sys.stderr)
        return 2
    except httpx.HTTPError:
        print("sentinela: o site não respondeu", file=sys.stderr)
        return 2

    _mostra(relatorio)
    if args.saida:
        gera = em_csv if args.saida.suffix.lower() == ".csv" else em_json
        args.saida.write_text(gera(relatorio), encoding="utf-8")
    if args.falha_em:
        graves = regras()[1][: regras()[1].index(args.falha_em) + 1]
        return int(any(a["nivel"] in graves for a in relatorio["achados"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
