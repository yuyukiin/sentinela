// Arquivo fictício com falhas de propósito. A chave da AWS é a que a própria AWS usa na documentação.
const config = {
  banco: "postgres://aurora:p4o-Quentinho@db.padaria-aurora.test:5432/loja",
  awsAccessKeyId: "AKIAIOSFODNN7EXAMPLE",
  mapa: "/lojas/centro",
};

console.info("Padaria Aurora", config.mapa);
