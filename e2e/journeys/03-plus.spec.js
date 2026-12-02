// J3 · Persona Gratis pide Plus en /planes → consulta comercial → Hooklight activa Plus → Verify ilimitado
//      con saldo y renovación visibles → tope técnico diario.
const { test, expect } = require('@playwright/test');
const { crearCuentaGratis } = require('../soporte/cuentas');
const { ingresarPanel } = require('../soporte/sesion');
const { esperarCorreo } = require('../soporte/mailpit');
const { valor } = require('../soporte/base');
const { consultarVerify } = require('../soporte/productos');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

test.describe.serial('J3 · Suscribir Plus', () => {
  let cuenta;
  test.beforeAll(async ({ browser }) => { cuenta = await crearCuentaGratis(browser, { prefijo: 'e2e-plus' }); });
  test.afterAll(async () => { await cuenta?.context.close(); });

  test('desde la landing «Quiero Plus» abre /planes precargada y envía la consulta', async ({}, testInfo) => {
    const { page } = cuenta;
    const consola = vigilarConsola(page);
    await page.goto('/#planes');
    await page.getByRole('tab', { name: 'Personas', exact: true }).click();
    await page.locator('#plan-plus').getByRole('link', { name: 'Quiero Plus' }).click();
    await expect(page).toHaveURL(/\/planes\?aud=persona&plan=plus#resumen-suscripcion$/);
    const caja = page.locator('#resumen-suscripcion');
    await expect(caja.locator('[data-subscription-description]')).toHaveText('Plus');
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 10');
    const form = page.locator('#contact-form');
    await expect(form.locator('[name="need"]')).toHaveValue('plus');
    await expect(form.locator('[name="email"]')).toHaveValue(cuenta.email);
    await revisarPantalla(page, testInfo, { nombre: '/planes Persona Plus', consola });
    if (!(await form.locator('[name="name"]').inputValue())) await form.locator('[name="name"]').fill('Persona E2E Plus');
    const mensaje = form.locator('[name="message"]');
    if ((await mensaje.inputValue()).length < 10) await mensaje.fill('Quiero contratar el plan Plus para mi cuenta personal.');
    await form.locator('[name="privacy_accepted"]').check();
    const envio = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/public/contact' && r.request().method() === 'POST');
    await form.getByRole('button', { name: 'Enviar consulta' }).click();
    expect((await envio).status()).toBe(202);
    const aviso = await esperarCorreo('hooklightar@gmail.com', { asunto: 'Consulta recibida' , timeout: 30_000 });
    expect(aviso.Text).toContain(cuenta.email);
    expect(aviso.Text).toMatch(/Plus/);
  });

  test('el Administrador activa Plus desde Administración › Suscriptores', async ({ browser }, testInfo) => {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`http://127.0.0.1:8010/operator/#/administration/plans/subscribers?subscriber=${cuenta.suscriptor}`);
    const detalle = page.locator('.ent-subscriber-detail');
    await expect(detalle).toContainText('Gratis');
    await revisarPantalla(page, testInfo, { nombre: 'detalle de suscriptor (Administración)', consola });
    await detalle.getByRole('button', { name: 'Cambiar plan' }).click();
    const editor = page.locator('.ent-editor');
    await editor.locator('[name="plan_code"]').selectOption('plus');
    await editor.locator('[name="reason"]').fill('Alta de Plus solicitada por consulta comercial (E2E)');
    await editor.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect(page.locator('.ent-subscriber-detail')).toContainText('Plus');
    await expect(page.locator('[data-history]')).toContainText(/Plus/);
    expect(valor(`SELECT plan_code FROM entitlement_subscribers WHERE id=:'p1'`, [cuenta.suscriptor])).toBe('plus');
    await ctx.close();
  });

  test('con Plus, Verify no tiene tope comercial y muestra saldo y renovación', async ({}, testInfo) => {
    const { page } = cuenta;
    await page.goto('/soluciones/verify.html');
    await expect(page.locator('[data-product-section="verify"]').first()).toContainText(/Sin tope comercial|sin límite/i);
    for (let i = 1; i <= 4; i++) {
      const r = await consultarVerify(cuenta.token);
      expect(r.status, `consulta ${i} con Plus (más que el tope Gratis)`).toBe(200);
      expect(r.datos.quota.remaining).toBeNull();
    }
    await page.goto('/soluciones/verify.html#consulta');
    await expect(page.locator('#verify-plan-status')).toContainText('Tu plan: Plus');
    await revisarPantalla(page, testInfo, { nombre: 'Verify con Plus', consola: vigilarConsola(page) });
  });

  test('tope técnico diario de Plus: al llegar devuelve 429 de seguridad con hora de reintento', async ({}, testInfo) => {
    const tope = Number(valor("SELECT verify_daily_limit FROM entitlement_plans WHERE code='plus'"));
    expect(tope, 'Plus tiene tope técnico diario').toBeGreaterThan(0);
    // Ya hizo 4 consultas hoy en el paso anterior: el freno tiene que llegar justo en la número tope+1.
    let exitosas = 4, ultima;
    for (let i = 0; i < tope + 2; i++) {
      ultima = await consultarVerify(cuenta.token);
      if (ultima.status !== 200) break;
      exitosas++;
    }
    expect(ultima.status, 'al pasar el tope técnico diario se frena').toBe(429);
    expect(exitosas, 'cantidad de consultas aceptadas en el día').toBe(tope);
    expect(Number(ultima.headers.get('retry-after'))).toBeGreaterThan(0);
    expect(JSON.stringify(ultima.datos)).toMatch(/Llegaste al tope diario de seguridad de Verify\. Se renueva el/);
    const { page } = cuenta;
    // La pestaña quedó abierta de antes: al volver a ella, la página vuelve a consultar el saldo y avisa el tope
    // diario ANTES de que la persona envíe (sin «Consultas sin límite» ni botón habilitado).
    await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      document.dispatchEvent(new Event('visibilitychange')); });
    await expect(page.locator('#verify-quota')).toContainText('Llegaste al tope diario de seguridad de Verify. Se renueva el');
    await expect(page.locator('#verify-plan-status')).toContainText('Tu plan: Plus · Llegaste al tope diario de seguridad de Verify.');
    await expect(page.locator('#verify-plan-status')).not.toContainText('sin límite');
    await expect(page.locator('#verify-form button[type="submit"]')).toBeDisabled();
    // Y en una carga nueva también.
    await page.reload();
    await expect(page.locator('#verify-quota')).toContainText('Llegaste al tope diario de seguridad de Verify. Se renueva el');
    await expect(page.locator('#verify-form button[type="submit"]')).toBeDisabled();
    await revisarPantalla(page, testInfo, { nombre: 'Verify Plus con tope diario de seguridad', consola: vigilarConsola(page) });
  });
});
