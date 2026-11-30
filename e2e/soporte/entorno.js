// Datos del entorno nativo que dejó arrancar-qa-nativo.ps1 (puertos, cuentas demo, tokens).
const fs = require('node:fs');
const path = require('node:path');

const raizRepo = path.resolve(__dirname, '../..');
const estado = process.env.HOOKLIGHT_QA_ESTADO || path.join(raizRepo, 'datos-locales/qa-nativo/estado');

function leerJson(archivo) {
  return JSON.parse(fs.readFileSync(archivo, 'utf8').replace(/^﻿/, ''));
}

function entorno() {
  const archivo = path.join(estado, 'entorno.json');
  if (!fs.existsSync(archivo)) throw new Error(`No hay entorno nativo levantado (${archivo}). Corré npm run entorno.`);
  return leerJson(archivo);
}

const URLS = {
  api: 'http://127.0.0.1:8010',
  web: 'http://127.0.0.1:8765',
  panel: 'http://127.0.0.1:8010/operator/',
  mailpit: 'http://127.0.0.1:18025',
  grafana: 'http://127.0.0.1:13000',
};

// Cuentas demo creadas por crear_cuentas_demo.py: clave -> contraseña (nunca se imprime).
function cuenta(clave) {
  const claves = leerJson(path.join(estado, 'cuentas/.hooklight-demo-estado.json'));
  if (!claves[clave]) throw new Error(`No existe la cuenta demo «${clave}».`);
  return { email: `hooklight.demo.${clave}@example.com`, password: claves[clave] };
}

function secreto(nombre) {
  return leerJson(path.join(estado, 'secretos/tokens.json'))[nombre];
}

module.exports = { entorno, URLS, cuenta, secreto, estado, raizRepo };
