// J2 · Cuenta Gratis usa Verify hasta el límite → 429 con Retry-After → camino a planes.
const { test, expect } = require('@playwright/test');
const { crearCuentaGratis } = require('../soporte/cuentas');
const { api } = require('../soporte/sesion');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const CONSULTA = { consultation_type: 'email', sender: 'Soporte <aviso@banco-falso.example>', subject: 'Último aviso',
  content: 'Tu cuenta será suspendida hoy. Ingresá en el enlace y confirmá tu clave para evitar el bloqueo.',
  links: 'https://banco-falso.example/verificar' };

async function consultar(page) {
  const form = page.locator('#verify-form');
  await form.locator('[name="consultation_type"]').selectOption(CONSULTA.consultation_type);
  await form.locator('[name="sender"]').fill(CONSULTA.sender);
  await form.locator('[name="subject"]').fill(CONSULTA.subject);
  await form.locator('[name="content"]').fill(CONSULTA.content);
  await form.locator('[name="links"]').fill(CONSULTA.links);
  await form.locator('[name="voluntary_submission"]').check();
  const respuesta = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/verify/consultations');
  await form.getByRole('button', { name: /Analizar situación/ }).click();
  return respuesta;
}

test.describe.serial('J2 · Gratis: Verify hasta el límite', () => {
  let cuenta, consola;
  test.beforeAll(async ({ browser }) => {
    cuenta = await crearCuentaGratis(browser, { prefijo: 'e2e-gratis' });
    consola = vigilarConsola(cuenta.page);
  });
  test.afterAll(async () => { await cuenta?.context.close(); });

  test('sin cuenta: una consulta y después pide registrarse', async ({ browser }, testInfo) => {
    const ctx = await browser.newContext({ locale: 'es-AR' });
    const page = await ctx.newPage();
    const errores = vigilarConsola(page);
    await page.goto('/soluciones/verify.html#consulta');
    await expect(page.locator('#verify-quota')).toHaveText('Podés hacer una consulta sin cuenta.');
    expect((await consultar(page)).status()).toBe(200);
    await expect(page.locator('#verify-result')).toBeVisible();
    await expect(page.locator('#verify-quota')).toContainText('Registrate para seguir usando Verify');
    await expect(page.locator('[data-verify-register]')).toBeVisible();
    await expect(page.locator('#verify-form button[type="submit"]')).toBeDisabled();
    await revisarPantalla(page, testInfo, { nombre: 'Verify sin cuenta agotado', consola: errores });
    await ctx.close();
  });

  test('con cuenta Gratis: 3 consultas por semana, saldo visible y botón bloqueado al agotar', async ({}, testInfo) => {
    const { page } = cuenta;
    await page.goto('/soluciones/verify.html#consulta');
    await expect(page.locator('#verify-plan-status')).toContainText('Tu plan: Gratis');
    for (let i = 1; i <= 3; i++) {
      const r = await consultar(page);
      expect(r.status(), `consulta ${i}`).toBe(200);
      const cuerpo = await r.json();
      expect(cuerpo.quota.remaining).toBe(3 - i);
      await expect(page.locator('#verify-form-status')).toHaveText('Consulta completada.');
    }
    await expect(page.locator('#verify-form button[type="submit"]')).toBeDisabled();
    await expect(page.locator('#verify-quota')).toContainText('Ya usaste todas tus consultas.');
    await expect(page.locator('#verify-quota')).toContainText('Podés volver a consultar el');
    await revisarPantalla(page, testInfo, { nombre: 'Verify Gratis agotado', consola });
  });

  test('la API responde 429 con Retry-After y mensaje en español al agotar', async ({}, testInfo) => {
    const r = await api('/v1/verify/consultations', { metodo: 'POST', token: cuenta.token, cuerpo: {
      consultation_type: 'email', sender: CONSULTA.sender, subject: CONSULTA.subject, content: CONSULTA.content,
      links: [CONSULTA.links], attachment_names: [], voluntary_submission: true } });
    expect(r.status).toBe(429);
    const retry = Number(r.headers.get('retry-after'));
    expect(retry, 'Retry-After en segundos').toBeGreaterThan(0);
    expect(retry).toBeLessThanOrEqual(7 * 24 * 3600);
    const detalle = typeof r.datos === 'object' ? JSON.stringify(r.datos.detail) : String(r.datos);
    if (!/[áéíóúñ]|consulta|Volvé|límite|saldo/i.test(detalle) || /too many|try again/i.test(detalle)) {
      await hallazgo(testInfo, { severidad: 'alto', dimension: 'idioma', titulo: 'El 429 de Verify no está en español', detalle });
    }
    const cuota = await api('/v1/verify/quota', { token: cuenta.token });
    expect(cuota.datos.remaining).toBe(0);
    expect(cuota.datos.next_available_at || cuota.datos.next_renewal_at, 'informa cuándo renueva').toBeTruthy();
  });

  test('al agotar, la ficha del producto ofrece contratar y lleva a planes/contacto', async ({}, testInfo) => {
    const { page } = cuenta;
    await page.goto('/soluciones/verify.html');
    const caja = page.locator('[data-product-section="verify"]').first();
    await expect(caja).toContainText(/Saldo: 0 de 3|Ya usaste/);
    const comprar = caja.locator('[data-acquisition-buy]');
    if (!(await comprar.isVisible().catch(() => false))) {
      await hallazgo(testInfo, { severidad: 'medio', dimension: 'flujo', titulo: 'Con Verify agotado no hay un botón visible para pasar a un plan pago', pagina: page });
      return;
    }
    await comprar.click();
    await expect(page).toHaveURL(/contact=verify|planes/);
    await expect(page.locator('#contact-form, #resumen-suscripcion').first()).toBeVisible();
    await revisarPantalla(page, testInfo, { nombre: 'paso a planes desde Verify agotado', consola });
  });
});
