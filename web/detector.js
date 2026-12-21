// Porte de src/sentinela/nucleo para o navegador. As regras vêm do mesmo regras.json, e
// tests/test_paridade.py exige os mesmos achados nos dois.

const MARGEM = 48;
const LOCAIS_POR_ACHADO = 20;
const MAXIMO = 1000;
const PONTO = "•";

// Validadores

const digitos = (texto) => Array.from(texto.replace(/[^0-9]/g, ""), Number);
const variados = (lista) => new Set(lista).size;

function modulo11(d, pesos) {
  const resto = pesos.reduce((soma, peso, i) => soma + d[i] * peso, 0) % 11;
  return resto < 2 ? 0 : 11 - resto;
}

function cpf(texto) {
  const d = digitos(texto);
  if (d.length !== 11 || variados(d) === 1) return false;
  const pesos = [11, 10, 9, 8, 7, 6, 5, 4, 3, 2];
  return d[9] === modulo11(d, pesos.slice(1)) && d[10] === modulo11(d, pesos);
}

function cnpj(texto) {
  const d = digitos(texto);
  if (d.length !== 14 || variados(d) === 1) return false;
  const pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  return d[12] === modulo11(d, pesos) && d[13] === modulo11(d, [6, ...pesos]);
}

function luhn(texto) {
  const d = digitos(texto).reverse();
  if (variados(d) < 2) return false;
  const soma = d.reduce((s, n, i) => s + (i % 2 ? (n > 4 ? n * 2 - 9 : n * 2) : n), 0);
  return soma % 10 === 0;
}

function entropia(texto) {
  const contagem = new Map();
  for (const c of texto) contagem.set(c, (contagem.get(c) ?? 0) + 1);
  const total = [...texto].length;
  let bits = 0;
  for (const n of contagem.values()) bits -= (n / total) * Math.log2(n / total);
  return bits;
}

const FICTICIOS = [
  "exemplo",
  "changeme",
  "placeholder",
  "your_",
  "your-",
  "xxxx",
  "undefined",
  "${",
  "{{",
];

function segredo(texto) {
  const minusculo = texto.toLowerCase();
  if (FICTICIOS.some((f) => minusculo.includes(f))) return false;
  return /[a-z]/.test(minusculo) && /[0-9]/.test(texto) && entropia(texto) >= 2.8;
}

const RESERVADOS = [
  "example.com",
  "example.org",
  "example.net",
  "sentry.io",
  "schema.org",
  "w3.org",
];
const EXTENSOES = new Set(
  "png jpg jpeg gif webp svg avif ico css js mjs json map woff woff2".split(" "),
);

function email(texto) {
  const dominio = texto.slice(texto.lastIndexOf("@") + 1).toLowerCase();
  if (EXTENSOES.has(dominio.slice(dominio.lastIndexOf(".") + 1))) return false;
  return !RESERVADOS.some((r) => dominio === r || dominio.endsWith(`.${r}`));
}

function criaDdd(lista) {
  const ddds = new Set(lista.split(" "));
  return (texto) => {
    let numero = texto.replace(/[^0-9]/g, "");
    if (numero.length > 11 && numero.startsWith("55")) numero = numero.slice(2);
    const tamanho = numero.length === 10 || numero.length === 11;
    return tamanho && ddds.has(numero.slice(0, 2)) && variados(numero.slice(2)) > 1;
  };
}

// Posições

/** Primeiro índice em que `passou` é verdadeiro, em uma lista ordenada. */
function busca(lista, passou) {
  let [baixo, alto] = [0, lista.length];
  while (baixo < alto) {
    const meio = (baixo + alto) >> 1;
    if (passou(lista[meio])) alto = meio;
    else baixo = meio + 1;
  }
  return baixo;
}

const ZONAS =
  /(<!--[\s\S]*?(?:-->|$))|(<script\b[^>]{0,5000}>[\s\S]*?(?:<\/script|$))|(<[a-z!/][^>]{0,5000}>)/gi;
const NOME_DA_ZONA = ["comentário HTML", "script na página", "atributo HTML"];
const NOME_DO_TIPO = { js: "arquivo JavaScript", json: "arquivo JSON" };

class Texto {
  constructor(motor, url, texto, tipo, ocorrencias) {
    Object.assign(this, { motor, texto, tipo, ocorrencias, url: motor.oculta(url) });
    this.quebras = Array.from(texto.matchAll(/\n/g), (m) => m.index);
    this.zonas =
      tipo === "html"
        ? Array.from(texto.matchAll(ZONAS), (m) => ({
            ini: m.index,
            fim: m.index + m[0].length,
            nome: NOME_DA_ZONA[m[1] ? 0 : m[2] ? 1 : 2],
          }))
        : [];
  }

  local({ ini, fim }) {
    const n = busca(this.quebras, (q) => q > ini - 1);
    const comeco = n ? this.quebras[n - 1] + 1 : 0;
    const fimDaLinha = n < this.quebras.length ? this.quebras[n] : this.texto.length;
    const de = Math.max(comeco, ini - MARGEM);
    const ate = Math.min(Math.max(fimDaLinha, fim), fim + MARGEM);
    const trecho = this.motor.recorta(this.texto, de, ate, this.ocorrencias);
    return {
      url: this.url,
      linha: n + 1,
      coluna: ini - comeco + 1,
      onde: this.onde(ini),
      trecho: trecho.trim().replace(/\s+/g, " "),
    };
  }

  onde(posicao) {
    if (this.tipo !== "html") return NOME_DO_TIPO[this.tipo] ?? "arquivo de texto";
    const zona = this.zonas[busca(this.zonas, (z) => z.ini > posicao) - 1];
    return zona && posicao < zona.fim ? zona.nome : "texto da página";
  }
}

export class Detector {
  constructor(dados) {
    const validadores = { cpf, cnpj, luhn, segredo, email, ddd: criaDdd(dados.ddds) };
    this.niveis = dados.niveis;
    this.regras = dados.regras.map((r) => ({
      ...r,
      expressao: new RegExp(r.padrao, r.ignora_caixa ? "dgi" : "dg"),
      valida: validadores[r.validador],
    }));
    this.guardados = new Map();
  }

  limpa() {
    this.guardados.clear();
  }

  mascara(regra, valor) {
    if (regra.id === "email") return `${valor[0]}${PONTO.repeat(5)}@${valor.split("@").pop()}`;
    const [inicio, fim] = regra.mascara;
    if (inicio + fim >= valor.length) return regra.id === "chave-privada" ? valor : PONTO.repeat(8);
    const miolo = valor.slice(inicio, valor.length - fim);
    let escondido = miolo.replace(/[A-Za-z0-9]/g, PONTO);
    if (miolo.length > 16) escondido = PONTO.repeat(12);
    else if (regra.id === "segredo-no-codigo" || regra.id === "banco-com-senha") {
      escondido = PONTO.repeat(8);
    }
    return valor.slice(0, inicio) + escondido + valor.slice(valor.length - fim);
  }

  procura(texto) {
    const achadas = [];
    for (const regra of this.regras) {
      for (const casado of texto.matchAll(regra.expressao)) {
        const grupo = casado.length > 1 && !regra.inteiro ? 1 : 0;
        const valor = casado[grupo];
        if (regra.valida && !regra.valida(valor)) continue;
        const [ini, fim] = casado.indices[grupo];
        const n = busca(achadas, (o) => o.ini > ini || (o.ini === ini && o.fim > fim));
        if (achadas[n - 1]?.fim > ini || achadas[n]?.ini < fim) continue;
        achadas.splice(n, 0, { regra, ini, fim, valor });
      }
    }
    return achadas;
  }

  oculta(texto) {
    return this.recorta(texto, 0, texto.length, this.procura(texto));
  }

  recorta(texto, ini, fim, ocorrencias) {
    let saida = "";
    let i = ini;
    for (let n = busca(ocorrencias, (o) => o.fim > ini); ocorrencias[n]?.ini < fim; n++) {
      const o = ocorrencias[n];
      saida += texto.slice(i, Math.max(i, o.ini)) + this.mascara(o.regra, o.valor);
      i = Math.max(i, o.fim);
    }
    return saida + texto.slice(i, Math.max(i, fim));
  }

  le(url, texto, tipo) {
    const ocorrencias = this.procura(texto);
    if (!ocorrencias.length) return false;
    const lido = new Texto(this, url, texto, tipo, ocorrencias);
    for (const ocorrencia of ocorrencias) {
      const { regra, valor } = ocorrencia;
      const chave = `${regra.id}\n${valor}`;
      let achado = this.guardados.get(chave);
      if (!achado) {
        if (this.guardados.size >= MAXIMO) continue;
        achado = {
          regra: regra.id,
          nome: regra.nome,
          grupo: regra.grupo,
          nivel: regra.nivel,
          valor: this.mascara(regra, valor),
          conselho: regra.conselho,
          total: 0,
          locais: [],
        };
        this.guardados.set(chave, achado);
      }
      achado.total++;
      if (achado.locais.length < LOCAIS_POR_ACHADO) achado.locais.push(lido.local(ocorrencia));
    }
    return true;
  }

  achados() {
    const peso = (a) => this.niveis.indexOf(a.nivel);
    return [...this.guardados.values()].sort((a, b) => peso(a) - peso(b));
  }
}
