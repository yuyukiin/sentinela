// Lê [[url, texto, tipo], ...] e devolve o que o detector do navegador encontra em cada caso.
import { readFileSync } from "node:fs";
import { Detector } from "../web/detector.js";

const regras = JSON.parse(readFileSync(new URL("../web/regras.json", import.meta.url), "utf8"));
const casos = JSON.parse(readFileSync(0, "utf8"));
const saida = casos.map((caso) => {
  const detector = new Detector(regras);
  detector.le(...caso);
  return detector.achados();
});
process.stdout.write(JSON.stringify(saida));
