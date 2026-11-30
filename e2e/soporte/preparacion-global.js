// Verifica que el entorno nativo esté arriba y deja constancia del commit probado.
const fs = require('node:fs');
const path = require('node:path');
const { entorno, URLS } = require('./entorno');

module.exports = async config => {
  const datos = entorno();
  for (const [nombre, url] of [['API', `${URLS.api}/health/ready`], ['sitio', `${URLS.web}/`], ['Mailpit', `${URLS.mailpit}/api/v1/info`]]) {
    const r = await fetch(url).catch(() => null);
    if (!r || r.status >= 500) throw new Error(`${nombre} no responde en ${url}. Corré npm run entorno.`);
  }
  const salida = path.resolve(config.configFile ? path.dirname(config.configFile) : __dirname, '../outputs/qa', process.env.QA_PASADA || 'local');
  fs.mkdirSync(salida, { recursive: true });
  fs.writeFileSync(path.join(salida, 'entorno-probado.json'), JSON.stringify({
    commit: datos.commit, producto: datos.producto, iniciado: datos.iniciado, corrida: new Date().toISOString(),
  }, null, 2));
};
