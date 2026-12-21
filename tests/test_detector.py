import pytest

from sentinela.nucleo.detector import Detector, mascara, oculta, procura

# Partidas para que nenhum scanner confunda os testes com vazamentos de verdade.
STRIPE = "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc"
GITHUB = "gh" + "p_" + "a1B2c3D4e5F6a1B2c3D4e5F6a1B2c3D4e5F6"


def ids(texto):
    return [o.regra.id for o in procura(texto)]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("CPF 529.982.247-25", ["cpf"]),
        ("cpf=52998224725", ["cpf"]),
        ("529.982.247-26", []),  # dígito verificador errado
        ("111.111.111-11", []),
        ("pedido 52998224725", []),  # onze dígitos soltos podem ser qualquer coisa
        ("11.222.333/0001-81", ["cnpj"]),
        ("cartão 4111 1111 1111 1111", ["cartao"]),
        ("cartão 4111 1111 1111 1112", []),
        ("(55) 99999-0101", ["telefone"]),
        ("(20) 99999-0101", []),  # DDD que não existe
        ("https://wa.me/5555999990101", ["telefone"]),
        ("ana@padaria.test", ["email"]),
        ("logo@2x.png", []),
        ("nome@example.com", []),
        ("Nascimento: 17/04/1991", ["nascimento"]),
        ("evento em 17/04/1991", []),
        ("AKIAIOSFODNN7EXAMPLE", ["aws"]),
        (f'chave = "{STRIPE}"', ["stripe"]),
        (GITHUB, ["github"]),
        ('api_key: "k8Jd72hsLq0pZx41"', ["segredo-no-codigo"]),
        ('password: "password"', []),
        ('token: "${API_TOKEN_2}"', []),
        ("postgres://u:s3nh4boa@db.test/loja", ["banco-com-senha"]),
        ("-----BEGIN RSA PRIVATE KEY-----", ["chave-privada"]),
    ],
)
def test_regras(texto, esperado):
    assert ids(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("529.982.247-25", "529.•••.•••-25"),
        ("4111 1111 1111 1111", "•••• •••• •••• 1111"),
        ("ana@padaria.test", "a•••••@padaria.test"),
        ("AKIAIOSFODNN7EXAMPLE", "AKIA••••••••••••MPLE"),
    ],
)
def test_mascara(texto, esperado):
    (ocorrencia,) = procura(texto)
    assert mascara(ocorrencia.regra, ocorrencia.valor) == esperado


def test_o_relatorio_nunca_mostra_o_valor_inteiro():
    segredos = ["529.982.247-25", "s3nh4boa", "helena.prates@", STRIPE]
    texto = f"529.982.247-25 postgres://u:s3nh4boa@db.test/x helena.prates@a.test '{STRIPE}'"
    detector = Detector()
    detector.le("https://a.test/?cpf=529.982.247-25", texto, "texto")
    achados = detector.achados()
    assert len(achados) == 4
    assert not any(s in repr(achados) for s in segredos)


def test_oculta_dados_no_endereco():
    assert "52998224725" not in oculta("https://a.test/?cpf=52998224725")


def test_diz_onde_o_dado_esta():
    pagina = (
        "<p>ana@a.test</p>\n<!-- bia@a.test -->\n"
        "<script>x='caio@a.test'</script>\n<a href='mailto:dora@a.test'>x</a>"
    )
    detector = Detector()
    detector.le("https://a.test/", pagina, "html")
    locais = [(a.locais[0].linha, a.locais[0].onde) for a in detector.achados()]
    assert locais == [
        (1, "texto da página"),
        (2, "comentário HTML"),
        (3, "script na página"),
        (4, "atributo HTML"),
    ]


def test_mesmo_valor_em_varios_arquivos_e_um_achado():
    detector = Detector()
    detector.le("https://a.test/1", "ana@a.test ana@a.test", "texto")
    detector.le("https://a.test/2", "ana@a.test", "texto")
    (achado,) = detector.achados()
    assert achado.total == 3
    assert {lugar.url for lugar in achado.locais} == {"https://a.test/1", "https://a.test/2"}


def test_mais_grave_primeiro():
    detector = Detector()
    detector.le("https://a.test/", "ana@a.test 529.982.247-25 AKIAIOSFODNN7EXAMPLE", "texto")
    assert [a.nivel for a in detector.achados()] == ["critico", "alto", "baixo"]


@pytest.mark.parametrize("pedaco", ["<a", "a@", "cpf ", "<!--", "1.", "senha='", "a.b@c."])
def test_texto_hostil_nao_trava(pedaco):
    texto = pedaco * (400_000 // len(pedaco))
    Detector().le("https://a.test/", texto + " ana@a.test", "html")
