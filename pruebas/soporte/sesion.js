// Ingresos reales (por pantalla) y tokens de API para preparar datos de prueba.
const { expect } = require('@playwright/test');
const { URLS, cuenta, secreto } = require('./entorno');

// Lista blanca del runner (solo QA nativo): con esta cabecera los pedidos no consumen los frenos por IP.
// Las pruebas que verifican esos frenos llaman con { sinListaBlanca: true }.
function cabeceraRunner() {
  try { const t = secreto('qa_runner_token'); return t ? { 'X-Hooklight-QA-Runner': t } : {}; } catch { return {}; }
}

async function api(ruta, { metodo = 'GET', token, cuerpo, cabeceras = {}, sinListaBlanca = false } = {}) {
  // Un reintento si el socket keep-alive ya lo cerró el servidor (ECONNRESET antes de enviar el pedido).
  const pedir = () => fetch(`${URLS.api}${ruta}`, {
    method: metodo,
    headers: { ...(cuerpo !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}), Origin: URLS.web, ...(sinListaBlanca ? {} : cabeceraRunner()), ...cabeceras },
    body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
  });
  const r = await pedir().catch(() => new Promise(res => setTimeout(res, 300)).then(pedir));
  let datos = null;
  const texto = await r.text();
  try { datos = texto ? JSON.parse(texto) : null; } catch { datos = texto; }
  return { status: r.status, datos, headers: r.headers };
}

// Token de panel (Operativo o Partner) por API, para preparar datos. contexto: organization|global|auto|products
// El freno por IP del producto (10 ingresos cada 5 minutos) también aplica a las pruebas: se reutilizan tokens
// vigentes y, si frena, se espera el Retry-After que informa la API.
const tokens = new Map();
async function tokenPanel(clave, contexto = 'auto') {
  const guardado = tokens.get(`${clave}:${contexto}`);
  if (guardado && Date.now() - guardado.en < 200_000) return guardado.token;
  const { email, password } = cuenta(clave);
  for (let intento = 0; intento < 6; intento++) {
    const r = await api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { email, password, context: contexto } });
    if (r.status === 200) { tokens.set(`${clave}:${contexto}`, { token: r.datos.access_token, en: Date.now() }); return r.datos.access_token; }
    if (r.status !== 429) throw new Error(`No se pudo ingresar como ${clave}: ${r.status} ${JSON.stringify(r.datos)}`);
    await new Promise(res => setTimeout(res, (Number(r.headers.get('retry-after')) || 30) * 1000 + 500));
  }
  throw new Error(`El freno de ingresos no se liberó para ${clave}.`);
}

// El freno por IP es una ventana deslizante de 5 minutos: para tener los 10 ingresos disponibles hay que dejar
// pasar 5 minutos sin ingresar (lo usa la prueba de fuerza bruta).
async function esperarFrenoIngresos() {
  await new Promise(res => setTimeout(res, 305_000));
}

// El panel usa la entrada que corresponde a su configuración: local-login (LOCAL clásico), operator-login u
// partner-login. La espera acepta cualquiera de las tres para no atarse a una sola.
const RUTAS_INGRESO = new Set(['/v1/auth/local-login', '/v1/auth/operator-login', '/v1/auth/partner-login']);
const esIngreso = r => r.request().method() === 'POST' && RUTAS_INGRESO.has(new URL(r.url()).pathname);

// Ingreso real al panel por la pantalla de login (Operativo en /operator/, Partner en /partner/).
// En el navegador la cabecera se agrega solo a los pedidos hacia la API del panel (mismo origen: no dispara CORS).
// No usar en páginas del sitio (8765): la API no acepta esa cabecera en pedidos de otro origen.
async function listaBlancaNavegador(page) {
  const extra = cabeceraRunner();
  if (!Object.keys(extra).length || page.__listaBlanca) return;
  page.__listaBlanca = true;
  // Solo pedidos a la API (/v1/...): no se toca nada de otros orígenes (p. ej. fuentes), así no hay preflight extra.
  await page.route(`${URLS.api}/v1/**`, async route => route.continue({ headers: { ...(await route.request().allHeaders()), ...extra } }));
}

async function ingresarPanel(page, clave, { panel = 'operator', ruta = '' } = {}) {
  const { email, password } = cuenta(clave);
  await listaBlancaNavegador(page);
  const pre = panel === 'partner' ? '#login' : '#local';
  for (let intento = 0; intento < 6; intento++) {
    await page.goto(`${URLS.api}/${panel}/${ruta}`);
    await page.locator(`${pre}-email`).fill(email);
    await page.locator(`${pre}-password`).fill(password);
    const respuesta = page.waitForResponse(esIngreso);
    await page.getByRole('button', { name: panel === 'partner' ? 'Ingresar a Partner' : 'Ingresar', exact: true }).click();
    const r = await respuesta;
    if (r.status() === 429) { await page.waitForTimeout((Number(r.headers()['retry-after']) || 30) * 1000 + 500); continue; }
    await expect(page.locator(panel === 'partner' ? '#login-form' : '#local-login-form')).toBeHidden({ timeout: 20_000 });
    return;
  }
  throw new Error(`El freno de ingresos no se liberó para ${clave}.`);
}

module.exports = { api, tokenPanel, ingresarPanel, esperarFrenoIngresos, listaBlancaNavegador, esIngreso };
