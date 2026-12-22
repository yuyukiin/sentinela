# Sentinela

Mande o link do seu site e receba um relatório dos dados sensíveis que ficaram expostos: CPF, e-mail, telefone, número de cartão, senhas e chaves de API, por nível de risco.

**Página:** https://yuyukiin.github.io/sentinela/ (sem instalação, sujeito às permissões de acesso do site)

> Use só em sites seus ou com autorização de quem é dono.

## O problema

Dado sensível vaza por descuido: uma senha em comentário HTML, uma planilha de clientes virou página, a chave da AWS foi parar no JavaScript. Está tudo público, mas ninguém lê o código-fonte do próprio site.

## Como funciona

1. Abre o link e segue os links internos, os scripts, os frames e os mapas de código (`.map`), até 30 arquivos.
2. Passa cada arquivo pelas regras de [`web/regras.json`](web/regras.json).
3. Confere o que dá para conferir: dígito verificador de CPF e CNPJ, Luhn no cartão, DDD no telefone, aleatoriedade nas senhas.
4. Junta o mesmo valor visto em lugares diferentes e mostra arquivo, linha, trecho e o que fazer.

| Nível | O que entra |
|---|---|
| Crítico | conexão de banco com senha, chaves da AWS, Stripe, GitHub, Slack, SendGrid e de IA, chave privada, número de cartão |
| Alto | CPF, senha escrita no código, webhook, token do Telegram |
| Médio | data de nascimento, JWT, chave de API do Google |
| Baixo | e-mail, telefone, CNPJ |

## Como rodar

Para usar, basta a página. Rodar no computador serve para sites locais, CI e desenvolvimento.

Precisa de Python 3.11 ou mais novo. Os comandos são os mesmos no PowerShell.

```bash
pip install git+https://github.com/yuyukiin/sentinela

# interface web em http://localhost:8000
sentinela --servidor

# terminal
sentinela meusite.com.br --autorizado --saida relatorio.csv

# em CI: sai com código 1 se achar algo alto ou crítico
sentinela http://localhost:3000 --autorizado --permite-local --falha-em alto
```

Para desenvolver:

```bash
pip install -e ".[dev]"
pytest
```

### Colocar o servidor no ar

O `Dockerfile` e o `render.yaml` sobem o modo público no plano gratuito do Render. A página do GitHub Pages chama o endereço que está em `<meta name="servidor">`.

| Variável | Padrão | O que controla |
|---|---|---|
| `SENTINELA_PUBLICO` | | `1` liga os limites e bloqueia a rede interna |
| `SENTINELA_ORIGENS` | | sites que podem chamar a API (CORS), separados por espaço |
| `SENTINELA_LIMITE_POR_MINUTO` | 4 | varreduras por visitante |
| `SENTINELA_SITE_POR_MINUTO` | 3 | varreduras do mesmo site, por qualquer visitante |
| `SENTINELA_TOTAL_POR_MINUTO` | 30 | varreduras no total |
| `SENTINELA_SIMULTANEAS` | 3 | varreduras ao mesmo tempo |
| `SENTINELA_FILA` | 6 | varreduras esperando vaga |

## Decisões técnicas

- **O relatório não vaza de novo.** O valor original não sai do detector: tela, JSON, CSV e endereços recebem só a versão mascarada.
- **Leitura passiva.** Só visita o que está ligado ao site, obedece ao `robots.txt`, se identifica no `User-Agent` e nunca testa uma senha ou chave encontrada.
- **Proteção contra SSRF.** O nome é resolvido uma vez, o IP é conferido e a conexão usa esse mesmo IP. Cada redirecionamento passa pela mesma conferência, e o servidor público só usa as portas 80 e 443.
- **Respostas hostis.** Tamanho e tempo têm teto por arquivo, e a descompressão para no teto, então um arquivo-bomba não enche a memória.
- **Uma fonte de regras, dois motores.** O navegador e o Python leem o mesmo `regras.json`. Um teste com textos aleatórios exige que os dois achem exatamente as mesmas coisas.
- **Eventos em NDJSON.** A API entrega um evento por linha conforme lê, e a tela acompanha.

## Limites

- O servidor gratuito dorme após 15 minutos sem uso, e a primeira varredura espera cerca de um minuto. Sites que liberam CORS são lidos direto pelo navegador, sem espera.
- Alguns sites bloqueiam robôs ou servidores de nuvem. O Sentinela mostra a recusa e não tenta contornar.
- Não executa JavaScript. Conteúdo que só aparece depois de carregar fica de fora, assim como páginas com login, PDFs e imagens.
- Relatório limpo não é garantia de site seguro. É uma checagem de exposição, não um teste de invasão.

## Próximos passos

- Gravar as varreduras em PostgreSQL e mostrar o que mudou desde a última.
- Ler PDFs e planilhas ligados ao site.

## Estrutura

- `src/sentinela/nucleo/`: detector e validadores, sem rede.
- `src/sentinela/rede/`: varredura, links e proteção contra SSRF.
- `src/sentinela/interfaces/`: API, linha de comando e relatório.
- `web/`: página, motor em JavaScript, regras e um site fictício para testar.

## Visual

O quero-quero faz o ninho no chão e grita quando alguém chega perto. A ilustração é SVG, e o capim é feito de linhas de código desenhadas em canvas. Fontes League Spartan, Figtree e Red Hat Mono, todas com licença OFL.
