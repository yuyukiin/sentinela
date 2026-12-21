import gzip
import json
import os
import subprocess
import sys
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from sentinela.interfaces import api, cli
from sentinela.interfaces.relatorio import em_csv, monta
from sentinela.rede.links import extrai
from sentinela.rede.seguranca import DestinoProibido, resolve
from sentinela.rede.varredura import Limites, normaliza_url, varre

PAGINAS = {
    "/": (200, "text/html", "<a href='/a'>a</a><a href='/privado/x'>p</a><a href='/foto.png'>f</a>"
          "<script src='/app.js'></script><a href='https://fora.test/'>x</a><a href='/sai'>s</a>"
          "<a href='/sumiu'>4</a><a href='/bin'>b</a>"),
    "/a": (200, "text/html", "<p>529.982.247-25</p><a href='/'>volta</a>"),
    "/app.js": (200, "text/javascript", "'AKIAIOSFODNN7EXAMPLE'\n//# sourceMappingURL=app.js.map"),
    "/app.js.map": (200, "application/octet-stream", '{"sourcesContent":["ana@a.test"]}'),
    "/bin": (200, "image/png", "ana@binario.test"),
    "/privado/x": (200, "text/html", "bia@a.test"),
    "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /privado/"),
}  # fmt: skip


class _Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.pedidos.append((self.path, self.headers["Host"], self.headers["User-Agent"]))
        if self.path == "/sai":
            self.send_response(302)
            self.send_header("Location", "http://localhost:1/interno")
            self.end_headers()
            return
        if self.path == "/bomba":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(gzip.compress(b"529.982.247-25 " + b"0" * 50_000_000))
            return
        status, tipo, corpo = PAGINAS.get(self.path, (404, "text/html", "nada"))
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.end_headers()
        self.wfile.write(corpo.encode())

    def log_message(self, *_):
        pass


@pytest.fixture
def site():
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    servidor.pedidos = []
    servidor.url = f"http://localhost:{servidor.server_port}/"
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield servidor
    servidor.shutdown()


LOCAL = Limites(permite_local=True, pausa=0)


async def test_varre_o_site_inteiro(site):
    relatorio = await monta(varre(site.url, LOCAL))
    caminhos = {p["url"].removeprefix(site.url): p for p in relatorio["paginas"]}
    assert {c for c, p in caminhos.items() if p["situacao"] == "lida"} == {
        "", "a", "app.js", "app.js.map",
    }  # fmt: skip
    assert caminhos["privado/x"]["detalhe"] == "bloqueada pelo robots.txt"
    assert caminhos["sai"]["detalhe"] == "redireciona para outro site"
    assert caminhos["sumiu"]["detalhe"] == "respondeu 404"
    assert caminhos["bin"]["detalhe"] == "não é texto"
    assert [a["regra"] for a in relatorio["achados"]] == ["aws", "cpf", "email"]
    pedidos = [p for p, _, _ in site.pedidos]
    assert "/privado/x" not in pedidos and "/foto.png" not in pedidos
    assert len(pedidos) == len(set(pedidos))
    assert all(h == f"localhost:{site.server_port}" for _, h, _ in site.pedidos)
    assert all(a.startswith("Sentinela/") for _, _, a in site.pedidos)


async def test_respeita_o_limite_de_paginas(site):
    limites = Limites(paginas=2, permite_local=True, pausa=0)
    relatorio = await monta(varre(site.url, limites))
    assert len(relatorio["paginas"]) == 2
    assert relatorio["resumo"]["restantes"] > 0


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "localhost", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1",
     "64:ff9b::7f00:1", "0.0.0.0", "2130706433"],
)  # fmt: skip
async def test_nao_alcanca_a_rede_interna(host):
    with pytest.raises(DestinoProibido):
        await resolve(host, 80, permite_local=False)


async def test_ip_publico_passa():
    assert await resolve("1.1.1.1", 443, permite_local=False) == "1.1.1.1"


def test_normaliza_url():
    assert normaliza_url(" meusite.com.br ") == "https://meusite.com.br/"
    assert normaliza_url("localhost:8000/x#y") == "http://localhost:8000/x"
    for ruim in ("ftp://a.test", "https://", "http://u:p@a.test", "http://a.test:porta"):
        with pytest.raises(ValueError, match="link"):
            normaliza_url(ruim)


def test_links_respeitam_base_e_origem():
    html = "<base href='/blog/'><a href='um#x'>1</a><a href='um'>1</a><a href='//b.test/'>2</a>"
    assert extrai("https://a.test/", html, "html") == ["https://a.test/blog/um"]


def test_csv_neutraliza_formulas():
    lugar = {"url": "u", "linha": 1, "coluna": 1, "onde": "x", "trecho": "=HYPERLINK(1)"}
    achado = {"nivel": "alto", "nome": "CPF", "valor": "+55", "locais": [lugar]}
    linha = em_csv({"achados": [achado]}).splitlines()[1]
    assert "'=HYPERLINK(1)" in linha and "'+55" in linha


def test_api_transmite_a_varredura(site):
    cliente = TestClient(api.app)
    assert cliente.get("/api/saude").json()["situacao"] == "ok"
    assert cliente.post("/api/varreduras", json={"url": site.url}).status_code == 403
    resposta = cliente.post("/api/varreduras", json={"url": site.url, "autorizado": True})
    tipos = [json.loads(linha)["tipo"] for linha in resposta.text.splitlines()]
    assert (tipos[0], tipos[-1]) == ("inicio", "fim")
    assert "Sentinela" in cliente.get("/").text


def test_modo_publico_limita_e_protege(site, monkeypatch):
    monkeypatch.setattr(api, "PUBLICO", True)
    api._pedidos.clear()
    cliente = TestClient(api.app)
    resposta = cliente.post("/api/varreduras", json={"url": site.url, "autorizado": True})
    assert "portas 80 e 443" in resposta.text and not site.pedidos
    pedido = {"url": "http://localhost/", "autorizado": True}
    resposta = cliente.post("/api/varreduras", json=pedido)
    assert "rede interna" in resposta.text and not site.pedidos
    codigos = [cliente.post("/api/varreduras", json=pedido).status_code for _ in range(5)]
    assert codigos[-1] == 429


async def test_descompressao_para_no_limite(site):
    limites = Limites(permite_local=True, pausa=0, bytes_por_pagina=1000)
    relatorio = await monta(varre(f"{site.url}bomba", limites))
    assert relatorio["paginas"][0]["tamanho"] == 1000
    assert [a["regra"] for a in relatorio["achados"]] == ["cpf"]


async def test_portas_fora_da_lista_sao_recusadas(site):
    limites = Limites(permite_local=True, portas=frozenset({80, 443}))
    with pytest.raises(DestinoProibido, match="portas"):
        await monta(varre(site.url, limites))
    assert not site.pedidos


def test_limites_por_visitante_e_por_site(monkeypatch):
    monkeypatch.setattr(api, "PUBLICO", True)
    api._pedidos.clear()
    cliente = TestClient(api.app)

    def pede(ip, site):
        cabecalhos = {"True-Client-IP": ip, "X-Forwarded-For": "9.9.9.9"}
        corpo = {"url": f"http://{site}/", "autorizado": True}
        return cliente.post("/api/varreduras", json=corpo, headers=cabecalhos).status_code

    assert [pede("1.1.1.1", f"10.0.0.{n}") for n in range(5)] == [200] * 4 + [429]
    assert pede("2.2.2.2", "10.0.1.1") == 200
    assert [pede(f"3.3.3.{n}", "10.0.2.1") for n in range(4)] == [200] * 3 + [429]
    assert not api._ativas


def test_fila_cheia(monkeypatch):
    monkeypatch.setattr(api, "PUBLICO", True)
    api._pedidos.clear()
    monkeypatch.setattr(api, "_ativas", Counter({"a": api.SIMULTANEAS + api.FILA}))
    corpo = {"url": "a.test", "autorizado": True}
    assert TestClient(api.app).post("/api/varreduras", json=corpo).status_code == 503


def test_cors_so_para_a_origem_liberada():
    codigo = (
        "from sentinela.interfaces.api import app\nfrom fastapi.testclient import TestClient\n"
        "for o in ('https://yuyukiin.github.io', 'https://outro.test'):\n"
        "    r = TestClient(app).get('/api/saude', headers={'Origin': o})\n"
        "    print(r.headers.get('access-control-allow-origin'))"
    )
    ambiente = os.environ | {"SENTINELA_ORIGENS": "https://yuyukiin.github.io"}
    saida = subprocess.run(
        [sys.executable, "-c", codigo], env=ambiente, capture_output=True, text=True
    )
    assert saida.stdout.split() == ["https://yuyukiin.github.io", "None"]


def test_cli(site, tmp_path, capsys):
    saida = tmp_path / "r.json"
    comum = [site.url, "--autorizado", "--permite-local"]
    assert cli.main([*comum, "--saida", str(saida)]) == 0
    assert "CRÍTICO" in capsys.readouterr().out
    assert len(json.loads(saida.read_text(encoding="utf-8"))["achados"]) == 3
    assert cli.main([*comum, "--falha-em", "alto"]) == 1
    with pytest.raises(SystemExit):
        cli.main([site.url])
