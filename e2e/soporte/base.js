// Consultas a la base E2E (solo el cluster exclusivo 127.0.0.1:25490/hooklight_e2e).
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { raizRepo } = require('./entorno');

const psql = process.env.HOOKLIGHT_QA_DOCKER === '1' ? 'psql' : path.join(raizRepo, 'datos-locales/qa-nativo/postgresql/bin/psql.exe');

function consultar(sql, params = []) {
  // Parámetros como variables de psql (:'p1', :'p2'...) para no interpolar valores en el SQL.
  const args = ['-X', '-q', '-At', '-F', '\t', '-v', 'ON_ERROR_STOP=1', '-h', '127.0.0.1', '-p', '25490', '-U', 'hooklight', '-d', 'hooklight_e2e'];
  params.forEach((valor, i) => args.push('-v', `p${i + 1}=${valor}`));
  const salida = execFileSync(psql, args, { input: sql, encoding: 'utf8' });
  return salida.split(/\r?\n/).filter(Boolean).map(linea => linea.split('\t'));
}

function valor(sql, params) {
  const filas = consultar(sql, params);
  return filas.length ? filas[0][0] : null;
}

module.exports = { consultar, valor };
