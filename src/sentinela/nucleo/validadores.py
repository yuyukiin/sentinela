"""Conferências que a expressão regular não faz. Cortam a maior parte dos falsos positivos."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable

_RESERVADOS = ("example.com", "example.org", "example.net", "sentry.io", "schema.org", "w3.org")
_EXTENSOES = frozenset("png jpg jpeg gif webp svg avif ico css js mjs json map woff woff2".split())
_FICTICIOS = (
    "exemplo",
    "changeme",
    "placeholder",
    "your_",
    "your-",
    "xxxx",
    "undefined",
    "${",
    "{{",
)


def _digitos(texto: str) -> list[int]:
    return [int(c) for c in texto if c in "0123456789"]


def _modulo_11(digitos: list[int], pesos: range | list[int]) -> int:
    resto = sum(d * p for d, p in zip(digitos, pesos, strict=False)) % 11
    return 0 if resto < 2 else 11 - resto


def cpf(texto: str) -> bool:
    d = _digitos(texto)
    if len(d) != 11 or len(set(d)) == 1:
        return False
    return d[9] == _modulo_11(d, range(10, 1, -1)) and d[10] == _modulo_11(d, range(11, 1, -1))


def cnpj(texto: str) -> bool:
    d = _digitos(texto)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return d[12] == _modulo_11(d, pesos) and d[13] == _modulo_11(d, [6, *pesos])


def luhn(texto: str) -> bool:
    d = _digitos(texto)
    if len(set(d)) < 2:
        return False
    dobrados = [n if i % 2 == 0 else (n * 2 - 9 if n > 4 else n * 2) for i, n in enumerate(d[::-1])]
    return sum(dobrados) % 10 == 0


def entropia(texto: str) -> float:
    """Bits por caractere. Palavras comuns ficam perto de 2,5 e chaves aleatórias passam de 3,5."""
    total = len(texto)
    return -sum(n / total * math.log2(n / total) for n in Counter(texto).values())


def segredo(texto: str) -> bool:
    minusculo = texto.lower()
    if any(f in minusculo for f in _FICTICIOS):
        return False
    tem_letra = any("a" <= c <= "z" for c in minusculo)
    tem_digito = any("0" <= c <= "9" for c in texto)
    return tem_letra and tem_digito and entropia(texto) >= 2.8


def email(texto: str) -> bool:
    dominio = texto.rpartition("@")[2].lower()
    if dominio.rpartition(".")[2] in _EXTENSOES:
        return False
    return not any(dominio == r or dominio.endswith("." + r) for r in _RESERVADOS)


def ddd(ddds: frozenset[str]) -> Callable[[str], bool]:
    def confere(texto: str) -> bool:
        numero = "".join(c for c in texto if c in "0123456789")
        if len(numero) > 11 and numero.startswith("55"):
            numero = numero[2:]
        return len(numero) in (10, 11) and numero[:2] in ddds and len(set(numero[2:])) > 1

    return confere
