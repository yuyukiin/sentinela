"""Estruturas do relatório."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Local:
    url: str
    linha: int
    coluna: int
    onde: str
    trecho: str


@dataclass(slots=True)
class Achado:
    """Um valor exposto. `valor` já vem mascarado: o original nunca sai do detector."""

    regra: str
    nome: str
    grupo: str
    nivel: str
    valor: str
    conselho: str
    total: int = 0
    locais: list[Local] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Pagina:
    url: str
    situacao: str  # lida, erro ou ignorada
    detalhe: str
    tamanho: int = 0


def como_dict(objeto: Any) -> dict[str, Any]:
    return asdict(objeto)
