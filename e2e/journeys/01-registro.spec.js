// J1 · Registro → verificación por correo → login → recuperación de contraseña (cuenta de productos).
const { test, expect } = require('@playwright/test');
const { esperarCorreo, enlaces, contar } = require('../soporte/mailpit');
const { api } = require('../soporte/sesion');
const { valor } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla, palabrasInglesas } = require('../soporte/barridos');

const email = `e2e-registro-${Date.now()}@example.com`;
const clave = 'Hooklight2026qa';
const claveNueva = 'Faro7Recupero2026';

test.describe.serial('J1 · Registro, verificación, login y recuperación', () => {
  let contexto, page, consola;
  test.beforeAll(async ({ browser }) => {
    contexto = await browser.newContext({ locale: 'es-AR' });
    page = await contexto.newPage();
    consola = vigilarConsola(page);
  });
  test.afterAll(async () => { await contexto.close(); });

  test('crear cuenta gratis desde la landing envía el correo de verificación', async ({}, testInfo) => {
    await page.goto('/#plan-gratis');
    await page.locator('#plan-gratis [data-product-signup]').click();
    const dialogo = page.locator('#product-account-dialog');
    await expect(dialogo.getByRole('tab', { name: 'Crear cuenta', exact: true })).toHaveAttribute('aria-selected', 'true');
    await revisarPantalla(page, testInfo, { nombre: 'modal de registro', consola, accesibilidad: true });
    await dialogo.locator('[data-account-login] [name="email"]').fill(email);
    const alta = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/auth/account/register' && r.request().method() === 'POST');
    await dialogo.locator('[data-account-login] button[type="submit"]').click();
    expect((await alta).status()).toBe(202);
    await expect(dialogo.locator('[data-step-copy]')).toBeVisible();
    const correo = await esperarCorreo(email);
    const texto = `${correo.Subject}\n${correo.Text}`;
    const ingles = palabrasInglesas(texto.split(/\n+/));
    if (ingles.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'idioma', titulo: 'Correo de verificación con inglés', detalle: ingles.join('\n') });
    const links = enlaces(correo).filter(l => l.includes('127.0.0.1:8765'));
    expect(links.length, 'el correo trae el enlace de activación al sitio').toBeGreaterThan(0);
    await testInfo.attach('correo-verificacion.txt', { body: `${correo.Subject}\n\n${correo.Text}`, contentType: 'text/plain' });
    test.info().annotations.push({ type: 'enlace', description: links[0] });
    process.env.E2E_J1_ENLACE = links[0];
  });

  test('el enlace abre el paso de contraseña y aplica la política (8+, letras y números)', async ({}, testInfo) => {
    await page.goto(process.env.E2E_J1_ENLACE);
    const dialogo = page.locator('#product-account-dialog');
    const formulario = dialogo.locator('[data-step-form]');
    await expect(formulario.locator('[name="password"]')).toBeVisible();
    // Solo letras: debe rechazarse.
    await formulario.locator('[name="password"]').fill('soloLetrasAqui');
    await formulario.locator('[name="confirmation"]').fill('soloLetrasAqui');
    await formulario.getByRole('button', { name: 'Activar mi cuenta' }).click();
    await expect(dialogo.locator('[data-account-feedback]')).toContainText(/letras y n[uú]meros/);
    // Contraseña filtrada conocida que cumple el formato: NIST SP 800-63B pide rechazarla.
    for (const filtrada of ['password123', 'Qwerty123']) {
      await formulario.locator('[name="password"]').fill(filtrada);
      await formulario.locator('[name="confirmation"]').fill(filtrada);
      const respuesta = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/auth/account/verify/confirm');
      await formulario.getByRole('button', { name: 'Activar mi cuenta' }).click();
      const estado = (await respuesta).status();
      if (estado < 400) await hallazgo(testInfo, { severidad: 'alto', dimension: 'seguridad', titulo: `Se acepta una contraseña filtrada («${filtrada}»)`, pagina: page });
      expect(estado, `la contraseña filtrada «${filtrada}» se rechaza`).toBe(422);
      await expect(dialogo.locator('[data-account-feedback]')).toContainText('aparece en filtraciones conocidas');
    }
    // Con una contraseña propia, la cuenta se activa.
    await formulario.locator('[name="password"]').fill(clave);
    await formulario.locator('[name="confirmation"]').fill(clave);
    await formulario.getByRole('button', { name: 'Activar mi cuenta' }).click();
    await revisarPantalla(page, testInfo, { nombre: 'rechazo de contraseña filtrada', consola, accesibilidad: false });
  });

  test('la cuenta queda activa con plan Gratis y sesión iniciada', async ({}, testInfo) => {
    const activa = valor("SELECT count(*) FROM app_users WHERE lower(email)=lower(:'p1')", [email]);
    expect(Number(activa)).toBe(1);
    await expect.poll(() => page.evaluate(() => window.HooklightProductAccess?.state().ent?.plan?.code), { timeout: 20_000 }).toBe('free');
    await revisarPantalla(page, testInfo, { nombre: 'landing con sesión Gratis', consola });
  });

  test('registrarse de nuevo con el mismo correo avisa «Ya tenés cuenta» al abrir el enlace', async ({}, testInfo) => {
    const otro = await page.context().browser().newContext();
    const p = await otro.newPage();
    await p.goto('/#plan-gratis');
    await p.locator('#plan-gratis [data-product-signup]').click();
    const dialogo = p.locator('#product-account-dialog');
    const previos = await contar(email);
    await dialogo.locator('[data-account-login] [name="email"]').fill(email);
    const alta = p.waitForResponse(r => new URL(r.url()).pathname === '/v1/auth/account/register');
    await dialogo.locator('[data-account-login] button[type="submit"]').click();
    // No revela por pantalla si la cuenta existe: la respuesta es la misma que para un alta nueva.
    expect((await alta).status()).toBe(202);
    const correo = await esperarCorreo(email, { cantidad: previos + 1 });
    await p.goto(enlaces(correo).find(l => l.includes('127.0.0.1:8765')));
    await expect(dialogo.getByText('Ya tenés cuenta', { exact: false })).toBeVisible();
    await expect(dialogo.getByRole('tab', { name: 'Iniciar sesión', exact: true })).toHaveAttribute('aria-selected', 'true');
    await revisarPantalla(p, testInfo, { nombre: 'aviso de cuenta existente', consola: vigilarConsola(p) });
    await otro.close();
  });

  test('recuperar contraseña: pedido, correo, cambio y login con la nueva', async ({}, testInfo) => {
    const otro = await page.context().browser().newContext();
    const p = await otro.newPage();
    await p.goto('/');
    const previos = await contar(email);
    const pedido = await api('/v1/password-recovery/account/request', { metodo: 'POST', cuerpo: { email } });
    expect(pedido.status).toBe(200);
    // Misma respuesta para un correo inexistente (no revela cuentas).
    const inexistente = await api('/v1/password-recovery/account/request', { metodo: 'POST', cuerpo: { email: `nadie-${Date.now()}@example.com` } });
    expect(inexistente.status).toBe(pedido.status);
    expect(JSON.stringify(inexistente.datos)).toBe(JSON.stringify(pedido.datos));
    const correo = await esperarCorreo(email, { cantidad: previos + 1 });
    const enlace = enlaces(correo).find(l => l.includes('#account-reset='));
    expect(enlace, 'el correo de recuperación trae el enlace de cambio').toBeTruthy();
    expect(correo.Subject).toContain('Recuperá tu contraseña');
    await p.goto(enlace);
    const dialogo = p.locator('#product-account-dialog');
    const formulario = dialogo.locator('[data-step-form]');
    await formulario.locator('[name="password"]').fill(claveNueva);
    await formulario.locator('[name="confirmation"]').fill(claveNueva);
    await formulario.getByRole('button', { name: 'Guardar contraseña' }).click();
    await expect(dialogo.getByText('Contraseña actualizada. Ya podés iniciar sesión.')).toBeVisible();
    await revisarPantalla(p, testInfo, { nombre: 'recuperación de contraseña', consola: vigilarConsola(p) });
    // El enlace sirve una sola vez.
    const reuso = await api('/v1/password-recovery/account/change', { metodo: 'POST',
      cuerpo: { token: new URL(enlace).hash.split('=')[1], new_password: 'OtraClave2026x', confirmation: 'OtraClave2026x' } });
    expect(reuso.status, 'el token de recuperación no se puede reutilizar').toBeGreaterThanOrEqual(400);
    // Login con la clave nueva.
    const login = await api('/v1/auth/account/login', { metodo: 'POST', cuerpo: { email, password: claveNueva } });
    expect(login.status).toBe(200);
    expect(login.datos.access_token).toBeTruthy();
    const malo = await api('/v1/auth/account/login', { metodo: 'POST', cuerpo: { email, password: 'otraClave999' } });
    expect(malo.status).toBeGreaterThanOrEqual(400);
    await otro.close();
  });
});
