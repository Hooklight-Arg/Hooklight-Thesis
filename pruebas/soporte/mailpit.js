// Lectura de correos reales capturados por Mailpit (API v1).
const { URLS } = require('./entorno');

async function json(url, opciones) {
  const r = await fetch(url, opciones);
  if (!r.ok) throw new Error(`Mailpit respondió ${r.status} en ${url}`);
  return r.status === 204 ? null : r.json();
}

async function buscar(consulta) {
  const datos = await json(consulta.trim()
    ? `${URLS.mailpit}/api/v1/search?query=${encodeURIComponent(consulta)}&limit=200`
    : `${URLS.mailpit}/api/v1/messages?limit=200`);
  return datos.messages || [];
}

async function mensaje(id) {
  return json(`${URLS.mailpit}/api/v1/message/${id}`);
}

async function cabeceras(id) {
  return json(`${URLS.mailpit}/api/v1/message/${id}/headers`);
}

// Espera hasta que llegue al menos `cantidad` correos para `para` y devuelve el más reciente completo.
async function esperarCorreo(para, { asunto, cantidad = 1, timeout = 30_000 } = {}) {
  const limite = Date.now() + timeout;
  let consulta = `to:"${para}"`;
  if (asunto) consulta += ` subject:"${asunto}"`;
  while (Date.now() < limite) {
    const lista = await buscar(consulta);
    if (lista.length >= cantidad) return mensaje(lista[0].ID);
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error(`No llegó a Mailpit un correo para ${para}${asunto ? ` con asunto «${asunto}»` : ''}.`);
}

async function contar(para) {
  return (await buscar(`to:"${para}"`)).length;
}

// Enlaces de un mensaje de Mailpit (HTML y texto plano), sin duplicados.
function enlaces(correo) {
  const html = [...String(correo.HTML || '').matchAll(/href="([^"]+)"/g)].map(m => m[1].replace(/&amp;/g, '&'));
  const texto = [...String(correo.Text || '').matchAll(/https?:\/\/[^\s<>"')]+/g)].map(m => m[0]);
  return [...new Set([...html, ...texto])];
}

module.exports = { buscar, mensaje, cabeceras, esperarCorreo, contar, enlaces };
