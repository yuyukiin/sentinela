"""O detector do navegador precisa achar exatamente o que o detector em Python acha."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sentinela.nucleo.detector import Detector
from sentinela.nucleo.modelo import como_dict

RAIZ = Path(__file__).parent
EXEMPLO = RAIZ.parent / "web" / "exemplo"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="precisa do Node.js")

PEDACOS = [
    "529.982.247-25", "cpf: 52998224725", "111.444.777-36", "11.222.333/0001-81",
    "4111 1111 1111 1111", "4111-1111-1111-1111", "378282246310005", "(55) 99999-0101",
    "+55 55 3220-0100", "tel:+5555999990101", "ana@a.test", "ana@a.test.br", "x@2x.png",
    "AKIAIOSFODNN7EXAMPLE", "mongodb+srv://u:p4ss@h.test/x", 'senha = "Abc123xyz9"',
    "secret:'aaaaaaaa1'", "Nascimento: 17/04/1991",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0.abcdefghijklmnop12",
    "<!--", "-->", "<script>", "</script>", "<a href='", "'>", "\n", " ", "é", ".", "-", "1", "=",
]  # fmt: skip


def no_navegador(casos):
    processo = subprocess.run(
        ["node", str(RAIZ / "paridade.mjs")],
        input=json.dumps(casos),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(processo.stdout)


def em_python(caso):
    detector = Detector()
    detector.le(*caso)
    return [como_dict(a) for a in detector.achados()]


@pytest.mark.parametrize("arquivo", sorted(EXEMPLO.iterdir()), ids=lambda a: a.name)
def test_site_de_exemplo(arquivo):
    tipo = {".html": "html", ".js": "js"}.get(arquivo.suffix, "texto")
    caso = [f"https://a.test/{arquivo.name}", arquivo.read_text(encoding="utf-8"), tipo]
    assert no_navegador([caso]) == [em_python(caso)]


@settings(max_examples=120, deadline=None)
@given(st.lists(st.lists(st.sampled_from(PEDACOS), max_size=14).map("".join), min_size=1))
def test_textos_aleatorios(textos):
    casos = [["https://a.test/", texto, "html"] for texto in textos]
    assert no_navegador(casos) == [em_python(c) for c in casos]
