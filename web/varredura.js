// O navegador só lê sites que liberam outras origens (CORS); o servidor lê qualquer site público.

const LIMITE = 30;
const PROFUNDIDADE = 3;
const PRAZO = 15_000;
const TAMANHO = 2_000_000;
const ESPERA_DO_SERVIDOR = 120_000;
const BINARIOS =
  /\.(?:png|jpe?g|gif|webp|avif|svg|ico|bmp|mp[34]|webm|ogg|wav|mov|pdf|zip|gz|rar|7z|exe|dmg|woff2?|ttf|otf|eot|docx?|xlsx?|pptx?|css)$/i;

export class SemAcesso extends Error {}

export function normalizaUrl(texto) {
  let bruto = texto.trim();
  if (!bruto) throw new Error("Cole o link do site.");
  if (!bruto.includes("://")) {
    bruto = `${/^(localhost|127\.0\.0\.1)([:/]|$)/.test(bruto) ? "http" : "https"}://${bruto}`;
  }
  let url;
  try {
    url = new URL(bruto);
  } catch {
    throw new Error("Este link não parece um endereço válido.");
  }
  if (!/^https?:$/.test(url.protocol)) {
    throw new Error("O link precisa começar com http:// ou https://.");
  }
  if (url.username || url.password) throw new Error("Tire o usuário e a senha do link.");
  if (!/[.:]/.test(url.host) && url.hostname !== "localhost") {
    throw new Error("Este link não parece um endereço válido.");
  }
  url.hash = "";
  return url.href;
}

function classifica(mime, url) {
  const tipo = mime.split(";")[0].trim().toLowerCase();
  if (tipo === "text/html" || tipo === "application/xhtml+xml") return "html";
  if (/javascript|ecmascript/.test(tipo)) return "js";
  if (tipo.includes("json") || new URL(url).pathname.endsWith(".map")) return "json";
  return tipo.startsWith("text/") || tipo.includes("xml") ? "texto" : null;
}

function extrai(url, texto, tipo) {
  let base = url;
  let brutos = [];
  if (tipo === "html") {
    const documento = new DOMParser().parseFromString(texto, "text/html");
    base = new URL(documento.querySelector("base[href]")?.getAttribute("href") ?? "", url).href;
    brutos = Array.from(
      documento.querySelectorAll("a[href], script[src], iframe[src], frame[src]"),
      (e) => e.getAttribute("href") ?? e.getAttribute("src"),
    );
  } else if (tipo === "js") {
    brutos = Array.from(texto.matchAll(/\/\/[#@] sourceMappingURL=(\S+)/g), (m) => m[1]);
  }
  const saida = new Set();
  for (const bruto of brutos) {
    if (!URL.canParse(bruto, base)) continue;
    const alvo = new URL(bruto, base);
    alvo.hash = "";
    if (alvo.origin === new URL(url).origin && !BINARIOS.test(alvo.pathname)) saida.add(alvo.href);
  }
  return saida;
}

/** Regras do robots.txt que valem para o Sentinela: a regra mais longa decide (RFC 9309). */
function leRobots(texto) {
  const grupos = [];
  let atual = null;
  let lendoAgentes = false;
  for (const linha of texto.split(/\r?\n/)) {
    const casado = /^\s*([a-z-]+)\s*:\s*([^#]*)/i.exec(linha);
    if (!casado) continue;
    const [campo, valor] = [casado[1].toLowerCase(), casado[2].trim()];
    if (campo === "user-agent") {
      if (!lendoAgentes) grupos.push((atual = { agentes: [], regras: [] }));
      atual.agentes.push(valor.toLowerCase());
      lendoAgentes = true;
    } else if (campo === "allow" || campo === "disallow") {
      lendoAgentes = false;
      if (atual && valor) atual.regras.push({ libera: campo === "allow", caminho: valor });
    }
  }
  const nossos = grupos.filter((g) => g.agentes.includes("sentinela"));
  const regras = (nossos.length ? nossos : grupos.filter((g) => g.agentes.includes("*")))
    .flatMap((g) => g.regras)
    .map(({ libera, caminho }) => ({
      libera,
      tamanho: caminho.length,
      expressao: new RegExp(
        `^${caminho.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*+/g, ".*").replace(/\\\$$/, "$")}`,
      ),
    }));
  return (url) => {
    const { pathname, search } = new URL(url);
    const valem = regras.filter((r) => r.expressao.test(pathname + search));
    valem.sort((a, b) => b.tamanho - a.tamanho || b.libera - a.libera);
    return valem[0]?.libera ?? true;
  };
}

async function busca(url, sinal) {
  const resposta = await fetch(url, {
    credentials: "omit",
    referrerPolicy: "no-referrer",
    signal: AbortSignal.any([sinal, AbortSignal.timeout(PRAZO)]),
  });
  const tipo = classifica(resposta.headers.get("content-type") ?? "", resposta.url);
  const texto = tipo ? (await resposta.text()).slice(0, TAMANHO) : "";
  return { url: resposta.url, status: resposta.status, tipo, texto, tamanho: texto.length };
}

/** Gera os mesmos eventos da API: inicio, pagina, achados e fim. */
export async function* varreNoNavegador(endereco, detector, sinal) {
  const comeco = performance.now();
  detector.limpa();
  let primeira;
  try {
    primeira = await busca(endereco, sinal);
  } catch (erro) {
    if (sinal.aborted) throw erro;
    throw new SemAcesso("Este site não deixa outro site ler as páginas dele pelo navegador.");
  }
  const raiz = primeira.url;
  const casa = new URL(raiz).origin;
  const robots = await busca(new URL("/robots.txt", raiz).href, sinal).then(
    (r) => (r.status >= 500 ? () => false : leRobots(r.status < 400 ? r.texto : "")),
    () => () => true,
  );
  if (!robots(raiz)) throw new Error("O robots.txt deste site não permite a leitura.");
  yield { tipo: "inicio", url: detector.oculta(raiz), limite: LIMITE };

  const vistas = new Set([raiz]);
  const fila = [[raiz, 0]];
  let visitadas = 0;
  let lidas = 0;
  while (fila.length && visitadas < LIMITE) {
    sinal.throwIfAborted();
    const [alvo, nivel] = fila.shift();
    visitadas++;
    const pagina = (situacao, detalhe, tamanho = 0, url = alvo) => ({
      tipo: "pagina",
      url: detector.oculta(url),
      situacao,
      detalhe,
      tamanho,
    });
    if (!robots(alvo)) {
      yield pagina("ignorada", "bloqueada pelo robots.txt");
      continue;
    }
    let resposta;
    try {
      resposta = alvo === raiz ? primeira : await busca(alvo, sinal);
    } catch (erro) {
      if (sinal.aborted) throw erro;
      yield pagina("erro", "não respondeu");
      continue;
    }
    if (new URL(resposta.url).origin !== casa) {
      yield pagina("ignorada", "redireciona para outro site");
    } else if (resposta.status >= 400) {
      yield pagina("erro", `respondeu ${resposta.status}`);
    } else if (!resposta.tipo) {
      yield pagina("ignorada", "não é texto");
    } else {
      lidas++;
      const achou = detector.le(resposta.url, resposta.texto, resposta.tipo);
      yield pagina("lida", resposta.tipo, resposta.tamanho, resposta.url);
      if (achou) yield { tipo: "achados", achados: detector.achados() };
      if (nivel < PROFUNDIDADE) {
        for (const link of extrai(resposta.url, resposta.texto, resposta.tipo)) {
          if (vistas.has(link)) continue;
          vistas.add(link);
          fila.push([link, nivel + 1]);
        }
      }
    }
  }
  const segundos = Math.round((performance.now() - comeco) / 100) / 10;
  yield { tipo: "fim", lidas, restantes: fila.length, segundos };
}

const responde = (base, sinal) =>
  fetch(`${base}api/saude`, { signal: sinal }).then(
    (r) => r.ok && (r.headers.get("content-type") ?? "").includes("json"),
    () => false,
  );

/** Servidor que faz a leitura. O plano gratuito dorme sem uso e demora para acordar. */
export class Servidor {
  #despertar = null;
  acordado = false;

  constructor(base) {
    this.base = base;
  }

  /** Usa o servidor que entregou a página, se houver, ou o endereço remoto. */
  static async acha(remoto) {
    const servidor = new Servidor(remoto);
    if (await responde("", AbortSignal.timeout(PRAZO))) {
      servidor.base = "";
      servidor.acordado = true;
    }
    return servidor;
  }

  acorda() {
    this.#despertar ??= this.#insiste().finally(() => (this.#despertar = null));
    return this.#despertar;
  }

  async #insiste() {
    const fim = performance.now() + ESPERA_DO_SERVIDOR;
    while (performance.now() < fim) {
      this.acordado = await responde(this.base, AbortSignal.timeout(ESPERA_DO_SERVIDOR / 2));
      if (this.acordado) return true;
      await new Promise((segue) => setTimeout(segue, 3000));
    }
    return false;
  }
}

/** Pede a varredura ao servidor e repassa os eventos conforme chegam. */
export async function* varreNoServidor(base, url, sinal) {
  const resposta = await fetch(`${base}api/varreduras`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, autorizado: true }),
    signal: sinal,
  });
  if (!resposta.ok) {
    const { detail } = await resposta.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : "O servidor recusou a varredura.");
  }
  const leitor = resposta.body.pipeThrough(new TextDecoderStream()).getReader();
  let sobra = "";
  for (;;) {
    const { value, done } = await leitor.read();
    sobra += value ?? "";
    const linhas = sobra.split("\n");
    sobra = done ? "" : linhas.pop();
    for (const linha of linhas.filter(Boolean)) {
      const evento = JSON.parse(linha);
      if (evento.tipo === "erro") throw new Error(evento.mensagem);
      yield evento;
    }
    if (done) return;
  }
}
