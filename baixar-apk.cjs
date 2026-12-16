const fs = require('node:fs/promises');
const path = require('node:path');
const { pipeline } = require('node:stream/promises');
const { createWriteStream } = require('node:fs');

async function baixar(resultado, pasta) {
  const builds = Array.isArray(resultado) ? resultado : [resultado];
  const build = builds.find(b => b.status === 'FINISHED' && b.platform === 'ANDROID');
  const url = build?.artifacts?.applicationArchiveUrl || build?.artifacts?.buildUrl;
  if (!url || new URL(url).protocol !== 'https:') throw Error('APK indisponivel.');
  const resposta = await fetch(url);
  if (!resposta.ok) throw Error('Erro HTTP ' + resposta.status);
  await fs.mkdir(pasta, {recursive: true});
  const destino = path.join(pasta, 'Controle do Celular.apk');
  const tmp = destino + '.' + process.pid + '.part';
  try {
    await pipeline(resposta.body, createWriteStream(tmp));
    const arquivo = await fs.open(tmp);
    try {
      const header = Buffer.alloc(4);
      await arquivo.read(header);
      if (header.toString('hex') !== '504b0304') throw Error('Formato inesperado.');
    } finally {
      await arquivo.close();
    }
    await fs.rename(tmp, destino);
  } finally {
    await fs.rm(tmp, {force: true});
  }
}

module.exports = baixar;
if (require.main === module) {
  fs.readFile(process.argv[2], 'utf8')
    .then(texto => baixar(JSON.parse(texto), path.join(__dirname, 'APK - Celular')))
    .catch(() => {
      console.error('Nao foi possivel salvar o APK. Verifique a conexao e a pasta de destino.');
      process.exitCode = 1;
    });
}
