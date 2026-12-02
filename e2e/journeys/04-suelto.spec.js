// J4 · Persona Gratis suma productos sueltos (add-ons) → la cuota se suma → se recomienda Plus.
const { test, expect } = require('@playwright/test');
const { crearCuentaGratis } = require('../soporte/cuentas');
const { ingresarPanel, api } = require('../soporte/sesion');
const { consultarVerify } = require('../soporte/productos');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

test.describe.serial('J4 · Suelto: add-ons que suman cuota', () => {
  let cuenta;
  test.beforeAll(async ({ browser }) => { cuenta = await crearCuentaGratis(browser, { prefijo: 'e2e-suelto' }); });
  test.afterAll(async () => { await cuenta?.context.close(); });

  test('/planes con Verify + Guard sueltos calcula el precio y recomienda Plus', async ({}, testInfo) => {
    const { page } = cuenta;
    const consola = vigilarConsola(page);
    await page.goto('/planes?aud=persona&productos=verify,guard');
    const caja = page.locator('#resumen-suscripcion');
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 11');
    await expect(caja.locator('[data-subscription-advice]')).toContainText('Plus te da todo ilimitado');
    await revisarPantalla(page, testInfo, { nombre: '/planes sueltos Persona', consola });
    const form = page.locator('#contact-form');
    await expect(form.locator('[name="email"]')).toHaveValue(cuenta.email);
    if (!(await form.locator('[name="name"]').inputValue())) await form.locator('[name="name"]').fill('Persona E2E Suelto');
    await form.locator('[name="privacy_accepted"]').check();
    const envio = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/public/contact' && r.request().method() === 'POST');
    await form.getByRole('button', { name: 'Enviar consulta' }).click();
    const r = await envio;
    expect(r.status()).toBe(202);
    expect(r.request().postDataJSON().addon_selection).toEqual({ verify_pack_30: 1, guard_pack_60: 1 });
  });

  test('el Administrador habilita el pack de Verify y la cuota se suma a la base', async ({ browser }, testInfo) => {
    const antes = await api('/v1/verify/quota', { token: cuenta.token });
    expect(antes.datos.limit).toBe(3);
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`http://127.0.0.1:8010/operator/#/administration/plans/subscribers?subscriber=${cuenta.suscriptor}`);
    await expect(page.getByRole('heading', { name: 'Add-ons mensuales' })).toBeVisible();
    await page.getByRole('button', { name: 'Habilitar add-on' }).click();
    const editor = page.locator('.ent-editor');
    await editor.locator('[name="addon_code"]').selectOption('verify_pack_30');
    await editor.locator('[name="quantity"]').fill('1');
    await editor.locator('[name="reason"]').fill('Pack pedido por consulta comercial (E2E)');
    await editor.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect(page.locator('[data-addons]')).toContainText('verify_pack_30');
    await expect(page.locator('[data-addons]')).toContainText('Activo');
    await expect(page.locator('[data-history]')).toContainText('Alta de verify_pack_30');
    await revisarPantalla(page, testInfo, { nombre: 'add-ons en Administración', consola });
    await ctx.close();
    const despues = await api('/v1/verify/quota', { token: cuenta.token });
    expect(despues.datos.addon_limit).toBe(30);
    expect(despues.datos.remaining).toBe(antes.datos.remaining + 30);
    expect(despues.datos.next_renewal_at, 'informa la próxima renovación').toBeTruthy();
  });

  test('usar Verify consume primero la base y la pantalla muestra base, add-ons y renovación', async ({}, testInfo) => {
    for (let i = 0; i < 4; i++) expect((await consultarVerify(cuenta.token)).status).toBe(200);
    const cuota = await api('/v1/verify/quota', { token: cuenta.token });
    expect(cuota.datos.base_remaining).toBe(0);
    expect(cuota.datos.addon_remaining).toBe(29);
    const { page } = cuenta;
    await page.goto('/soluciones/verify.html#consulta');
    await expect(page.locator('#verify-plan-status')).toContainText('Saldo base: 0. Saldo de add-ons: 29.');
    const reco = await api('/v1/plans/addons/recommendation', { metodo: 'POST', token: cuenta.token,
      cuerpo: { addons: { verify_pack_30: 1, guard_pack_60: 1 }, base_plan: 'free', audience: 'person' } });
    expect(reco.status).toBe(200);
    expect(JSON.stringify(reco.datos)).toMatch(/plus/i);
    await revisarPantalla(page, testInfo, { nombre: 'Verify con add-on', consola: vigilarConsola(page) });
  });
});
