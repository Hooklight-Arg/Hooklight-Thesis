// Ingresos reales (por pantalla) y tokens de API para preparar datos de prueba.
const { expect } = require('@playwright/test');
const { URLS, cuenta } = require('./entorno');

async function api(ruta, { metodo = 'GET', token, cuerpo, cabeceras = {} } = {}) {
  const r = await fetch(`${URLS.api}${ruta}`, {
    method: metodo,
    headers: { ...(cuerpo !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}), Origin: URLS.web, ...cabeceras },
    body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
  });
  let datos = null;
  const texto = await r.text();
  try { datos = texto ? JSON.parse(texto) : null; } catch { datos = texto; }
  return { status: r.status, datos, headers: r.headers };
}

// Token de panel (Operativo o Partner) por API, para preparar datos. contexto: organization|global|auto|products
async function tokenPanel(clave, contexto = 'auto') {
  const { email, password } = cuenta(clave);
  const r = await api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { email, password, context: contexto } });
  if (r.status !== 200) throw new Error(`No se pudo ingresar como ${clave}: ${r.status} ${JSON.stringify(r.datos)}`);
  return r.datos.access_token;
}

// Ingreso real al panel por la pantalla de login (Operativo en /operator/, Partner en /partner/).
async function ingresarPanel(page, clave, { panel = 'operator', ruta = '' } = {}) {
  const { email, password } = cuenta(clave);
  await page.goto(`${URLS.api}/${panel}/${ruta}`);
  await page.locator('#local-email').fill(email);
  await page.locator('#local-password').fill(password);
  await page.getByRole('button', { name: 'Ingresar', exact: true }).click();
  await expect(page.locator('#local-login-form')).toBeHidden({ timeout: 20_000 });
}

module.exports = { api, tokenPanel, ingresarPanel };
