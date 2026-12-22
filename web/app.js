import { plantaCapim } from "./capim.js";
import { Detector } from "./detector.js";
import {
  normalizaUrl,
  SemAcesso,
  Servidor,
  varreNoNavegador,
  varreNoServidor,
} from "./varredura.js";

const $ = (seletor) => document.querySelector(seletor);
const NOMES = { critico: "Crítico", alto: "Alto", medio: "Médio", baixo: "Baixo" };
const PLURAIS = { critico: "críticos", alto: "altos", medio: "médios", baixo: "baixos" };
const LUGARES_A_VISTA = 2;

const ave = $("#ave");
const capim = plantaCapim($("#capim"));
const recado = $("#recado");
const detector = fetch("regras.json").then(async (r) => new Detector(await r.json()));
const servidor = Servidor.acha($("meta[name=servidor]").content);

let controle = null;
let relatorio = null;
const filtro = { niveis: new Set(), pagina: null };

function cria(nome, atributos = {}, ...filhos) {
  const elemento = document.createElement(nome);
  for (const [chave, valor] of Object.entries(atributos)) elemento.setAttribute(chave, valor);
  elemento.append(...filhos);
  return elemento;
}

const quantos = (n, um, varios) => `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;

// Dia e noite

$("#tema").addEventListener("click", () => {
  const escuro = getComputedStyle(document.documentElement).colorScheme === "dark";
  const tema = escuro ? "dia" : "noite";
  document.documentElement.dataset.tema = tema;
  try {
    localStorage.setItem("sentinela-tema", tema);
  } catch {
    // Sem armazenamento, a escolha vale só para esta visita.
  }
  capim.pinta();
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", capim.pinta);

// Varredura

function avisa(texto, ruim = false, ...extras) {
  recado.classList.toggle("ruim", ruim);
  recado.replaceChildren(texto, ...extras);
}

// Quem chega ao campo vai varrer: o servidor já começa a acordar.
$("#formulario").addEventListener("focusin", async () => (await servidor).acorda(), { once: true });

$("#formulario").addEventListener("submit", (e) => {
  e.preventDefault();
  let url;
  try {
    url = normalizaUrl($("#url").value);
  } catch (erro) {
    avisa(erro.message, true);
    $("#url").focus();
    return;
  }
  const autorizado = $("#autorizado");
  autorizado.parentElement.classList.toggle("falta", !autorizado.checked);
  if (!autorizado.checked) {
    avisa("Marque que o site é seu ou que você tem autorização.", true);
    autorizado.focus();
    return;
  }
  varre(url);
});
$("#autorizado").addEventListener("change", (e) => {
  e.target.parentElement.classList.remove("falta");
  avisa("");
});

$("#exemplo").addEventListener("click", () => {
  const url = new URL("exemplo/", location.href).href;
  $("#url").value = url;
  $("#autorizado").checked = true;
  varre(url);
});

/** Lê pelo navegador quando o site deixa, porque é imediato, e pelo servidor nos outros casos. */
async function* eventosDe(url, sinal) {
  const maquina = await servidor;
  const daqui = new URL(url).origin === location.origin;
  if (daqui || !maquina.acordado) {
    try {
      yield* varreNoNavegador(url, await detector, sinal);
      return;
    } catch (erro) {
      if (!(erro instanceof SemAcesso)) throw erro;
    }
    avisa("Acordando o servidor. Depois de um tempo parado, isso leva cerca de um minuto…");
    if (!(await maquina.acorda())) {
      throw new SemAcesso("O servidor não respondeu. Tente de novo daqui a pouco.");
    }
    if (sinal.aborted) return;
    avisa("Abrindo o site…");
  }
  try {
    yield* varreNoServidor(maquina.base, url, sinal);
  } catch (erro) {
    // Falha de rede: o servidor pode ter dormido, então a próxima varredura confere de novo.
    if (erro instanceof TypeError) {
      maquina.acordado = false;
      throw new Error("A conexão com o servidor caiu. Tente de novo.");
    }
    throw erro;
  }
}

async function varre(url) {
  controle?.abort();
  const meu = (controle = new AbortController());
  const { signal } = meu;
  avisa("Abrindo o site…");
  $("#varrer").disabled = true;
  ave.classList.remove("gritando");
  ave.classList.add("varrendo");
  capim.sopra(2.6);
  relatorio = null;
  try {
    for await (const evento of eventosDe(url, signal)) {
      if (signal.aborted) return;
      recebe(evento);
    }
    if (!relatorio?.fim) throw new Error("A varredura foi interrompida antes do fim.");
  } catch (erro) {
    if (signal.aborted) {
      if (controle === meu && relatorio) encerra({ parada: true });
      return;
    }
    if (relatorio) encerra({ erro: erro.message });
    else falha(erro);
  } finally {
    if (controle === meu) {
      $("#varrer").disabled = false;
      ave.classList.remove("varrendo");
      capim.sopra(1);
    }
  }
}

function falha(erro) {
  if (!(erro instanceof SemAcesso)) {
    avisa(erro.message, true);
    return;
  }
  const colar = cria("button", { type: "button" }, "colar o código da página");
  colar.addEventListener("click", abreColar);
  avisa(`${erro.message} Se preferir, dá para `, false, colar, " agora mesmo.");
}

function recebe(evento) {
  if (evento.tipo === "fila") {
    avisa("Há outras varreduras na frente. A sua começa assim que uma terminar.");
    return;
  }
  if (evento.tipo === "inicio") {
    comeca(evento.url);
    return;
  }
  if (evento.tipo === "pagina") relatorio.paginas.push(evento);
  if (evento.tipo === "achados") {
    const grave = (lista) => lista.some((a) => a.nivel === "critico" || a.nivel === "alto");
    if (!grave(relatorio.achados) && grave(evento.achados)) grita();
    relatorio.achados = evento.achados;
  }
  if (evento.tipo === "fim") encerra(evento);
  else desenha();
}

function comeca(url) {
  relatorio = { url, quando: new Date().toISOString(), paginas: [], achados: [], fim: null };
  filtro.niveis.clear();
  filtro.pagina = null;
  avisa("");
  $("#relatorio").hidden = false;
  $("#exporta").hidden = true;
  $("#parar").hidden = false;
  $("#hastes").replaceChildren();
  desenha();
}

function encerra(fim) {
  relatorio.fim = fim;
  $("#parar").hidden = true;
  $("#exporta").hidden = false;
  desenha();
  // O grito aparece primeiro; o relatório vem logo em seguida.
  const espera = ave.classList.contains("gritando") ? 1300 : 350;
  setTimeout(() => {
    if (relatorio?.fim !== fim) return;
    $("#relatorio").scrollIntoView();
    $("#veredito").focus({ preventScroll: true });
  }, espera);
}

function grita() {
  ave.classList.add("gritando");
  setTimeout(() => ave.classList.remove("gritando"), 2600);
}

$("#parar").addEventListener("click", () => controle?.abort());

// Colar código

const dialogo = $("#colar");
function abreColar() {
  dialogo.returnValue = "";
  dialogo.showModal();
}
$("#abrir-colar").addEventListener("click", abreColar);
dialogo.addEventListener("close", async () => {
  const texto = $("#texto").value;
  if (dialogo.returnValue !== "varrer" || !texto.trim()) return;
  controle?.abort();
  controle = null;
  const olho = await detector;
  olho.limpa();
  olho.le("código colado", texto, /<[a-z!][^>]*>/i.test(texto) ? "html" : "texto");
  comeca("código colado");
  const pagina = { url: "código colado", situacao: "lida", detalhe: "texto", tamanho: texto.length };
  recebe({ tipo: "pagina", ...pagina });
  recebe({ tipo: "achados", achados: olho.achados() });
  recebe({ tipo: "fim", lidas: 1, restantes: 0, segundos: 0 });
});

// Relatório

function caminho(url) {
  if (!URL.canParse(url)) return url;
  const { pathname, search } = new URL(url);
  return decodeURI(pathname + search);
}

const contaNivel = (nivel) => relatorio.achados.filter((a) => a.nivel === nivel).length;

function veredito() {
  if (!relatorio.fim) return "Lendo o site…";
  const pior = Object.keys(NOMES).find(contaNivel);
  if (!pior) {
    const leu = relatorio.paginas.some((p) => p.situacao === "lida");
    return leu ? "Nada exposto no que foi lido." : "Não consegui ler nenhuma página.";
  }
  const n = contaNivel(pior);
  if (pior === "critico") {
    return `${quantos(n, "achado crítico", "achados críticos")}. ${n === 1 ? "Resolva hoje." : "Comece por eles."}`;
  }
  if (pior === "alto") return `${quantos(n, "achado de risco alto", "achados de risco alto")}.`;
  return pior === "medio" ? "Nada grave, mas vale conferir." : "Só dados de contato à vista.";
}

function resumo() {
  const { paginas, achados, fim } = relatorio;
  const lidas = paginas.filter((p) => p.situacao === "lida").length;
  let texto = `${quantos(lidas, "arquivo lido", "arquivos lidos")}, ${quantos(achados.length, "achado", "achados")}`;
  if (fim?.segundos) texto += ` em ${fim.segundos.toLocaleString("pt-BR")} s`;
  texto += ".";
  if (fim?.restantes) {
    texto += ` ${quantos(fim.restantes, "endereço ficou", "endereços ficaram")} além do limite desta varredura.`;
  }
  if (fim?.parada) texto += " Você parou antes do fim.";
  if (fim?.erro) texto += ` ${fim.erro}`;
  return texto;
}

function desenha() {
  $("#alvo").textContent = relatorio.url;
  $("#veredito").textContent = veredito();
  $("#resumo").textContent = resumo();
  desenhaHastes();
  desenhaFiltros();
  desenhaAchados();
  desenhaForaDaLeitura();
}

function achadosPorPagina() {
  const mapa = new Map();
  for (const achado of relatorio.achados) {
    for (const url of new Set(achado.locais.map((l) => l.url))) {
      if (!mapa.has(url)) mapa.set(url, []);
      mapa.get(url).push(achado.nivel);
    }
  }
  return mapa;
}

function desenhaHastes() {
  const caixa = $("#hastes");
  const porPagina = achadosPorPagina();
  const lidas = relatorio.paginas.filter((p) => p.situacao === "lida");
  lidas.forEach((pagina, i) => {
    const niveis = porPagina.get(pagina.url) ?? [];
    let haste = caixa.children[i];
    if (!haste) {
      haste = cria("button", { type: "button", class: "haste" });
      haste.addEventListener("click", () => {
        filtro.pagina = filtro.pagina === pagina.url ? null : pagina.url;
        desenhaHastes();
        desenhaAchados();
      });
      caixa.append(haste);
    }
    haste.setAttribute("aria-pressed", filtro.pagina === pagina.url);
    if (haste.dataset.conta === String(niveis.length)) return;
    haste.dataset.conta = niveis.length;
    const nome = `${caminho(pagina.url)}: ${quantos(niveis.length, "achado", "achados")}`;
    haste.title = nome;
    haste.setAttribute("aria-label", nome);
    haste.innerHTML = desenhoHaste(pagina.tamanho, niveis, i);
  });
}

// Só números e nomes de nível entram neste SVG; nada vem do site lido.
function desenhoHaste(tamanho, niveis, i) {
  const topo = 176 - Math.min(150, Math.max(30, Math.log10(Math.max(tamanho, 10)) * 30 - 20));
  const curva = i % 2 ? 1 : -1;
  const ponta = 40 + curva * 9;
  let desenho = `<path d="M40 220Q40 ${(220 + topo) / 2} ${ponta} ${topo}"/>`;
  desenho += `<path class="folha" d="M40 200Q${40 - curva * 6} 168 ${40 - curva * 28} 158 ${40 - curva * 24} 190 40 206Z"/>`;
  niveis.slice(0, 12).forEach((nivel, n) => {
    const lado = n % 2 ? 1 : -1;
    const y = topo + 4 + Math.floor((n + 1) / 2) * 13;
    const x = n === 0 ? ponta : ponta + lado * 9 - (curva * (y - topo)) / 24;
    const giro = n === 0 ? 0 : lado * 32;
    desenho += `<ellipse cx="${x}" cy="${y}" rx="6.5" ry="9.5" transform="rotate(${giro} ${x} ${y})" style="fill:var(--${nivel})"/>`;
  });
  if (!niveis.length) desenho += `<path d="M${ponta} ${topo}l-7-9M${ponta} ${topo}l1-13M${ponta} ${topo}l8-8"/>`;
  return `<svg viewBox="0 0 80 220" preserveAspectRatio="xMidYMax meet" aria-hidden="true"><g>${desenho}</g></svg>`;
}

function desenhaFiltros() {
  $("#filtros").replaceChildren(
    ...Object.keys(NOMES).map((nivel) => {
      const n = contaNivel(nivel);
      const botao = cria(
        "button",
        { type: "button", "data-nivel": nivel, "aria-pressed": filtro.niveis.has(nivel) },
        cria("b", {}, String(n)),
        n === 1 ? NOMES[nivel].toLowerCase() : PLURAIS[nivel],
      );
      botao.disabled = n === 0;
      botao.addEventListener("click", () => {
        if (!filtro.niveis.delete(nivel)) filtro.niveis.add(nivel);
        desenhaFiltros();
        desenhaAchados();
        $(`#filtros [data-nivel="${nivel}"]`).focus();
      });
      return botao;
    }),
  );
}

function desenhaAchados() {
  const aviso = $("#filtro-pagina");
  aviso.hidden = !filtro.pagina;
  if (filtro.pagina) {
    const limpa = cria("button", { type: "button" }, "Mostrar todos");
    limpa.addEventListener("click", () => {
      filtro.pagina = null;
      desenhaHastes();
      desenhaAchados();
    });
    aviso.replaceChildren(`Só em ${caminho(filtro.pagina)}. `, limpa);
  }
  const visiveis = relatorio.achados.filter(
    (a) =>
      (!filtro.niveis.size || filtro.niveis.has(a.nivel)) &&
      (!filtro.pagina || a.locais.some((l) => l.url === filtro.pagina)),
  );
  const lista = $("#achados");
  const grupos = new Map();
  for (const achado of visiveis) {
    if (!grupos.has(achado.regra)) grupos.set(achado.regra, []);
    grupos.get(achado.regra).push(achado);
  }
  if (grupos.size) lista.replaceChildren(...[...grupos.values()].map(cartao));
  else lista.replaceChildren(...(relatorio.fim ? [vazio()] : []));
}

function vazio() {
  const texto =
    relatorio.achados.length || filtro.pagina
      ? "Nenhum achado com este filtro."
      : "Isto cobre só o que o Sentinela conseguiu ler: páginas com login, imagens e PDFs ficam de fora.";
  return cria("li", { class: "vazio" }, texto);
}

function selo(nivel) {
  const caixa = cria("span", { class: "selo" });
  caixa.innerHTML = `<svg viewBox="0 0 17 23" aria-hidden="true"><ellipse cx="8.5" cy="12" rx="7.5" ry="10" fill="currentColor"/></svg>`;
  caixa.append(NOMES[nivel]);
  return caixa;
}

// Um cartão por tipo de dado, com cada valor encontrado dentro dele.
function cartao(grupo) {
  const [{ nivel, nome, conselho }] = grupo;
  const titulo = cria("h3", {}, nome);
  if (grupo.length > 1) titulo.append(cria("small", {}, ` ${grupo.length} diferentes`));
  return cria(
    "li",
    { class: "achado", "data-nivel": nivel },
    selo(nivel),
    titulo,
    cria("p", { class: "conselho" }, conselho),
    cria("div", { class: "valores" }, ...grupo.map(blocoValor)),
  );
}

function blocoValor(achado) {
  const locais = filtro.pagina
    ? achado.locais.filter((l) => l.url === filtro.pagina)
    : achado.locais;
  const itens = locais.map((l) => lugar(l, achado.valor));
  const resto = itens.splice(LUGARES_A_VISTA);
  const lugares = cria("ul", { class: "lugares" }, ...itens);
  if (resto.length) {
    const titulo = `Mais ${quantos(resto.length, "lugar", "lugares")}`;
    const mais = cria("details", {}, cria("summary", {}, titulo), cria("ul", {}, ...resto));
    lugares.append(cria("li", {}, mais));
  }
  return cria("div", {}, cria("p", { class: "valor" }, achado.valor), lugares);
}

function lugar({ url, linha, onde, trecho }, valor) {
  const link = /^https?:/.test(url)
    ? cria("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, caminho(url))
    : cria("span", { class: "url" }, url);
  const codigo = cria("pre");
  const i = trecho.indexOf(valor);
  if (i < 0) codigo.append(trecho);
  else codigo.append(trecho.slice(0, i), cria("mark", {}, valor), trecho.slice(i + valor.length));
  return cria("li", {}, link, `, linha ${linha}, ${onde}`, codigo);
}

function desenhaForaDaLeitura() {
  const fora = relatorio.paginas.filter((p) => p.situacao !== "lida");
  const caixa = $("#fora");
  caixa.hidden = !fora.length;
  caixa.querySelector("summary").textContent =
    `${quantos(fora.length, "endereço não foi lido", "endereços não foram lidos")}`;
  caixa
    .querySelector("ul")
    .replaceChildren(...fora.map((p) => cria("li", {}, `${caminho(p.url)}: ${p.detalhe}`)));
}

// Exportação

// Neutraliza textos que uma planilha executaria como fórmula.
const celula = (valor) => {
  const texto = String(valor).replace(/^(?=[=+\-@\t\r])/, "'");
  return /[",\n\r]/.test(texto) ? `"${texto.replaceAll('"', '""')}"` : texto;
};

function emCsv() {
  const linhas = [["nivel", "dado", "valor", "url", "linha", "coluna", "onde", "trecho"]];
  for (const a of relatorio.achados) {
    for (const l of a.locais) {
      linhas.push([a.nivel, a.nome, a.valor, l.url, l.linha, l.coluna, l.onde, l.trecho]);
    }
  }
  return `${linhas.map((l) => l.map(celula).join(",")).join("\n")}\n`;
}

function emJson() {
  const { url, quando, paginas, achados, fim } = relatorio;
  const limpas = paginas.map(({ tipo, ...pagina }) => pagina);
  const { tipo, ...resumoFinal } = fim;
  return `${JSON.stringify({ url, quando, paginas: limpas, achados, resumo: resumoFinal }, null, 2)}\n`;
}

function baixa(nome, texto) {
  const url = URL.createObjectURL(new Blob([texto], { type: "text/plain;charset=utf-8" }));
  cria("a", { href: url, download: nome }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$("#exporta").addEventListener("click", (e) => {
  const formato = e.target.dataset.exporta;
  if (formato === "pdf") print();
  if (formato === "json") baixa("sentinela.json", emJson());
  if (formato === "csv") baixa("sentinela.csv", `\ufeff${emCsv()}`);
});

// Os links de navegação continuam disponíveis nas telas estreitas.
const menu = $("#menu");
function mostrarMenu(aberto) {
  menu.setAttribute("aria-expanded", String(aberto));
  menu.setAttribute("aria-label", aberto ? "Fechar menu" : "Abrir menu");
}
menu.addEventListener("click", () => mostrarMenu(menu.getAttribute("aria-expanded") !== "true"));
document.addEventListener("click", (e) => {
  if (!menu.contains(e.target)) mostrarMenu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
    mostrarMenu(false);
    menu.focus();
  }
});
$(".topo").addEventListener("focusout", (e) => {
  if (!$(".topo").contains(e.relatedTarget)) mostrarMenu(false);
});
