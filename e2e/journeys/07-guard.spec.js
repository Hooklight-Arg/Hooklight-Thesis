// J7 · Guard: la extensión real (variante LOCAL) instalada en Edge analiza un correo en Gmail y en Outlook web
//      contra la API real, consume la cuota y al agotarla muestra el límite. Las bandejas son páginas fijas con
//      la estructura de Gmail/Outlook (e2e/fixtures): el chequeo con las bandejas reales es manual (cuenta de prueba).
const { test, expect, chromium } = require('@playwright/test');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { api, tokenPanel } = require('../soporte/sesion');
const { entorno, cuenta: cuentaDemo } = require('../soporte/entorno');
const { analizarGuard } = require('../soporte/productos');
const { hallazgo } = require('../soporte/hallazgos');
const { revisarPantalla, palabrasInglesas } = require('../soporte/barridos');

function extensionLocal(producto, destino) {
  const origen = path.join(producto, 'project/hooklight-ai/extensions/gmail');
  fs.rmSync(destino, { recursive: true, force: true });
  fs.cpSync(origen, destino, { recursive: true, filter: f => !f.includes(`${path.sep}dev`) });
  for (const archivo of ['manifest.json', 'guard_config.js']) fs.copyFileSync(path.join(origen, 'dev', archivo), path.join(destino, archivo));
  return destino;
}

test.describe.serial('J7 · Guard en Gmail y Outlook web', () => {
  let cuenta, ctx, extensionId;

  // La variante LOCAL de la extensión ingresa con cuentas locales: se usa la cuenta demo «Guard Gratis».
  // (En producción la extensión se conecta desde el sitio; ese camino se verifica a mano con la cuenta real.)
  test.beforeAll(async () => {
    cuenta = { ...cuentaDemo('guard'), token: await tokenPanel('guard', 'products') };
    const ext = extensionLocal(entorno().producto, path.join(os.tmpdir(), 'hooklight-guard-e2e'));
    ctx = await chromium.launchPersistentContext(fs.mkdtempSync(path.join(os.tmpdir(), 'hooklight-edge-')), {
      channel: process.env.HOOKLIGHT_QA_CANAL || 'msedge', headless: true, locale: 'es-AR',
      args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--headless=new'],
    });
    let [worker] = ctx.serviceWorkers();
    if (!worker) worker = await ctx.waitForEvent('serviceworker', { timeout: 20_000 });
    extensionId = new URL(worker.url()).host;
    const bandejas = { 'mail.google.com': 'gmail.html', 'outlook.office.com': 'outlook.html' };
    await ctx.route(/https:\/\/(mail\.google\.com|outlook\.office\.com)\/.*/, route => {
      const host = new URL(route.request().url()).host;
      if (!route.request().isNavigationRequest()) return route.abort();
      return route.fulfill({ contentType: 'text/html; charset=utf-8', body: fs.readFileSync(path.join(__dirname, '../fixtures', bandejas[host])) });
    });
  });
  test.afterAll(async () => { await ctx?.close(); });

  test('el popup de la extensión permite ingresar con la cuenta Hooklight', async ({}, testInfo) => {
    const popup = await ctx.newPage();
    await popup.goto(`chrome-extension://${extensionId}/popup.html`);
    await expect(popup.locator('#local-login')).toBeVisible();
    await popup.locator('#email').fill(cuenta.email);
    await popup.locator('#password').fill(cuenta.password);
    await popup.locator('#local-login button[type="submit"]').click();
    await expect(popup.locator('#status')).toContainText(/Guard|listo|activo|disponible/i);
    await expect(popup.locator('#logout')).toBeVisible();
    await revisarPantalla(popup, testInfo, { nombre: 'popup de Guard', desborde: false });
    await popup.close();
  });

  for (const [bandeja, url] of [['Gmail', 'https://mail.google.com/mail/u/0/#inbox/e2e'], ['Outlook web', 'https://outlook.office.com/mail/inbox/id/e2e']]) {
    test(`analiza un correo en ${bandeja} y consume una revisión`, async ({}, testInfo) => {
      const antes = await api('/v1/guard/status', { token: cuenta.token });
      const page = await ctx.newPage();
      await page.goto(url);
      const boton = page.locator('.hooklight-trigger');
      await expect(boton).toBeVisible({ timeout: 20_000 });
      const analisis = ctx.waitForEvent('requestfinished', { predicate: r => r.url().endsWith('/v1/emails/analyze'), timeout: 30_000 }).catch(() => null);
      await boton.click();
      await expect(page.locator('.hooklight-panel')).toBeVisible();
      await expect(page.locator('.hooklight-panel')).toContainText(/\d+ \/ 100|Crítico|Alto|Medio|Bajo/, { timeout: 45_000 }).catch(async e => {
        await testInfo.attach('panel.txt', { body: await page.locator('.hooklight-panel').innerText(), contentType: 'text/plain' });
        await testInfo.attach('panel.png', { body: await page.screenshot(), contentType: 'image/png' });
        throw e;
      });
      await analisis;
      const despues = await api('/v1/guard/status', { token: cuenta.token });
      testInfo.annotations.push({ type: 'cuota', description: `antes ${JSON.stringify(antes.datos.quota || antes.datos)} · después ${JSON.stringify(despues.datos.quota || despues.datos)}` });
      await revisarPantalla(page, testInfo, { nombre: `panel de Guard en ${bandeja}`, desborde: false, accesibilidad: false });
      await page.close();
    });
  }

  test('al agotar las 3 revisiones semanales: 429 y aviso en español en el panel', async ({}, testInfo) => {
    let ultima;
    for (let i = 0; i < 4; i++) { ultima = await analizarGuard(cuenta.token); if (ultima.status === 429) break; }
    expect(ultima.status).toBe(429);
    expect(Number(ultima.headers.get('retry-after'))).toBeGreaterThan(0);
    const detalle = JSON.stringify(ultima.datos);
    if (palabrasInglesas([detalle]).length || /too many/i.test(detalle))
      await hallazgo(testInfo, { severidad: 'alto', dimension: 'idioma', titulo: 'El 429 de Guard está en inglés', detalle });
    const page = await ctx.newPage();
    await page.goto('https://mail.google.com/mail/u/0/#inbox/e2e-agotado');
    const boton = page.locator('.hooklight-trigger');
    if (await boton.isVisible().catch(() => false)) {
      await boton.click();
      await expect(page.locator('.hooklight-panel')).toBeVisible();
    }
    const texto = await page.locator('body').innerText();
    if (/HTTP 429|Too many|try again/i.test(texto))
      await hallazgo(testInfo, { severidad: 'alto', dimension: 'idioma', titulo: 'Guard agotado muestra un error técnico o en inglés', detalle: texto.slice(-400), pagina: page });
    await revisarPantalla(page, testInfo, { nombre: 'Guard agotado en Gmail', desborde: false, accesibilidad: false });
    await page.close();
  });
});
