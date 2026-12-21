// Capim feito de código: cada folha é uma linha do site, letra por letra. O vento passa em ondas,
// o ponteiro abre caminho, e as folhas em destaque carregam um dado que não devia estar ali.

const LINHAS = [
  "<section class='lista'>", "const total = itens.length", "</article></main>", "fetch('/api/pedidos')",
  "<a href='/contato'>", "if (usuario) entra()", "return resposta.json()", "<meta charset='utf-8'>",
  "import { rota } from", "display: grid; gap: 1rem", "<script src='app.js'>", "document.title = nome",
  "export default pagina", "<label for='busca'>", "addEventListener('click'", "{ id: 42, ativo: true }",
];
const EXPOSTOS = ["cpf: 529.•••.•••-25", "senha = '••••••••'", "AKIA••••••••••••", "postgres://••••@db"];

export function plantaCapim(tela) {
  const pincel = tela.getContext("2d");
  const parado = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let [largura, altura, folhas, cores] = [0, 0, [], {}];
  let ponteiro = -1e4;
  let vento = 1;
  let alvoVento = 1;
  let visivel = true;
  let anterior = 0;

  // Sorteio com semente: o campo nasce igual em toda visita.
  let semente = 7;
  const sorteia = () => ((semente = (semente * 16807) % 2147483647) - 1) / 2147483646;

  function mede() {
    const escala = Math.min(devicePixelRatio, 2);
    [largura, altura] = [tela.clientWidth, tela.clientHeight];
    tela.width = largura * escala;
    tela.height = altura * escala;
    pincel.setTransform(escala, 0, 0, escala, 0, 0);
    semente = 7;
    folhas = [];
    for (const camada of [0, 1]) {
      const passo = camada ? 15 : 9;
      for (let x = -10; x < largura + 10; x += passo * (0.6 + sorteia() * 0.8)) {
        const exposto = camada === 1 && sorteia() < 0.055;
        const texto = exposto
          ? EXPOSTOS[Math.floor(sorteia() * EXPOSTOS.length)]
          : LINHAS[Math.floor(sorteia() * LINHAS.length)];
        const alto = altura * (camada ? 0.42 + sorteia() * 0.42 : 0.5 + sorteia() * 0.5);
        folhas.push({ x, camada, exposto, texto, alto: exposto ? altura * 0.86 : alto, pende: (sorteia() - 0.5) * 46, fase: sorteia() * 6 });
      }
    }
    pinta();
  }

  function pinta() {
    const estilo = getComputedStyle(document.documentElement);
    const cor = (nome) => estilo.getPropertyValue(nome).trim();
    cores = { escuro: cor("--capim"), claro: cor("--capim-claro"), coral: cor("--coral") };
    desenha(anterior);
  }

  function desenha(t) {
    pincel.clearRect(0, 0, largura, altura);
    pincel.font = "600 12.5px 'Red Hat Mono', monospace";
    pincel.textAlign = "center";
    for (const f of folhas) {
      const onda = Math.sin(t / 900 + f.x / 150) + 0.45 * Math.sin(t / 370 + f.fase);
      const perto = f.x - ponteiro;
      const abre = Math.exp(-(perto * perto) / 5200) * Math.sign(perto || 1) * 46;
      const ponta = f.pende + onda * 13 * vento + abre;
      if (!f.camada) {
        pincel.fillStyle = cores.escuro;
        pincel.beginPath();
        pincel.moveTo(f.x - 5, altura);
        pincel.quadraticCurveTo(f.x - 3, altura - f.alto * 0.55, f.x + ponta, altura - f.alto);
        pincel.quadraticCurveTo(f.x + 5, altura - f.alto * 0.5, f.x + 6, altura);
        pincel.fill();
        continue;
      }
      pincel.fillStyle = f.exposto ? cores.coral : cores.claro;
      const passo = 8.6;
      const total = Math.min(f.texto.length, Math.floor(f.alto / passo));
      for (let i = 0; i < total; i++) {
        const s = ((i + 0.5) * passo) / f.alto;
        const inclina = Math.atan2(2 * s * ponta, f.alto);
        const [c, n] = [Math.cos(inclina - Math.PI / 2), Math.sin(inclina - Math.PI / 2)];
        pincel.save();
        pincel.transform(c, n, -n, c, f.x + ponta * s * s, altura - s * f.alto);
        pincel.fillText(f.texto[i], 0, 4);
        pincel.restore();
      }
    }
  }

  function anima(t) {
    if (!visivel || document.hidden) return;
    requestAnimationFrame(anima);
    if (t - anterior < 30) return;
    anterior = t;
    vento += (alvoVento - vento) * 0.06;
    desenha(t);
  }

  new ResizeObserver(mede).observe(tela);
  document.fonts.ready.then(() => desenha(anterior));
  if (!parado) {
    const acorda = () => requestAnimationFrame(anima);
    new IntersectionObserver(([e]) => {
      const antes = visivel;
      visivel = e.isIntersecting;
      if (visivel && !antes) acorda();
    }).observe(tela);
    document.addEventListener("visibilitychange", () => !document.hidden && visivel && acorda());
    tela.parentElement.addEventListener("pointermove", (e) => {
      ponteiro = e.clientX - tela.getBoundingClientRect().left;
    });
    tela.parentElement.addEventListener("pointerleave", () => (ponteiro = -1e4));
    acorda();
  }
  return { pinta, sopra: (forca) => (alvoVento = forca) };
}
