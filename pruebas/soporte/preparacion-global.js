// Verifica que el entorno nativo esté arriba y deja constancia del commit probado.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { entorno, URLS } = require('./entorno');

module.exports = async config => {
  const datos = entorno();
  for (const [nombre, url] of [['API', `${URLS.api}/health/ready`], ['sitio', `${URLS.web}/`], ['Mailpit', `${URLS.mailpit}/api/v1/info`]]) {
    const r = await fetch(url).catch(() => null);
    if (!r || r.status !== 200) throw new Error(`${nombre} no responde HTTP 200 en ${url}.`);
  }
  // El buzón pertenece exclusivamente a esta red Docker descartable. Una base
  // nueva con un buzón anterior daría duplicados falsos en J9/J13.
  if (process.env.HOOKLIGHT_QA_DOCKER === '1') {
    if (URLS.mailpit !== 'http://127.0.0.1:18025' || !process.env.HOOKLIGHT_DATABASE_URL?.endsWith(':25490/hooklight_e2e')) {
      throw new Error('Se rechazó limpiar un buzón fuera del entorno Docker E2E.');
    }
    const limpieza = await fetch(`${URLS.mailpit}/api/v1/messages`, { method: 'DELETE' });
    if (!limpieza.ok) throw new Error(`No se pudo vaciar el buzón E2E: ${limpieza.status}`);
  }
  const salida = path.resolve(config.configFile ? path.dirname(config.configFile) : __dirname, '../outputs/qa', process.env.QA_PASADA || 'local');
  fs.mkdirSync(salida, { recursive: true });
  fs.writeFileSync(path.join(salida, 'entorno-probado.json'), JSON.stringify({
    commit: datos.commit, producto: datos.producto, iniciado: datos.iniciado, corrida: new Date().toISOString(),
    aislamiento: datos.aislamiento,
    diffSha256: crypto.createHash('sha256').update(execFileSync('git', ['-c', `safe.directory=${datos.producto}`, '-C', datos.producto, 'diff', '--binary', '--', 'e2e', 'aplicacion/servidor/api/app', 'aplicacion/sql'], { maxBuffer: 64 * 1024 * 1024 })).digest('hex'),
  }, null, 2));
};
