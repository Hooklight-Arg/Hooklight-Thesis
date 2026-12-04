// J6 · Partner: Hooklight invita → inscripción → aprobación → activación → el Partner obtiene su código/link →
//      una persona se registra con ese link y queda atribuida al Partner (y no a otro).
const { test, expect } = require('@playwright/test');
const { api, tokenPanel, ingresarPanel } = require('../soporte/sesion');
const { esperarCorreo, enlaces } = require('../soporte/mailpit');
const { crearCuentaGratis } = require('../soporte/cuentas');
const { valor } = require('../soporte/base');
const { URLS } = require('../soporte/entorno');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const sufijo = Date.now();
const contacto = `partner-${sufijo}@consultora-e2e.example`;
const clave = `Partner${sufijo % 100000}qa`;

test.describe.serial('J6 · Partner: alta y atribución', () => {
  const s = {};

  test('el Administrador invita al Partner desde Administración › Partners', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`${URLS.panel}#/administration/partners`);
    await page.getByRole('button', { name: '+ Invitar partner' }).click();
    const dialogo = page.locator('dialog.company-invitation-dialog[open]');
    await dialogo.locator('[name="contact_email"]').fill(contacto);
    await dialogo.locator('[name="contact_name"]').fill('Consultora E2E');
    await dialogo.getByRole('button', { name: 'Enviar invitación' }).click();
    await expect(dialogo).toBeHidden({ timeout: 15_000 });
    await revisarPantalla(page, testInfo, { nombre: 'Gobierno de Partners', consola });
    const correo = await esperarCorreo(contacto);
    s.invitacion = enlaces(correo).find(l => l.includes('/partner/inscripcion#invite='));
    expect(s.invitacion, 'el correo trae el enlace privado de inscripción').toBeTruthy();
  });

  test('el Partner completa la inscripción (Revendedor/MSSP) y descarga la constancia', async ({ page, context }, testInfo) => {
    const consola = vigilarConsola(page);
    await page.goto(s.invitacion);
    const form = page.locator('form').filter({ has: page.locator('[name="legal_name"]') });
    await expect(form.locator('[name="contact_email"]')).toHaveValue(contacto);
    await form.locator('[name="partner_type"][value="reseller"]').check();
    await form.locator('[name="legal_name"]').fill(`Consultora E2E ${sufijo} SRL`);
    await form.locator('[name="country"]').selectOption({ label: 'Argentina' });
    await expect(form.locator('[name="province"]')).toBeEnabled();
    await form.locator('[name="province"]').selectOption({ label: 'Mendoza' });
    await expect(form.locator('[name="department"]')).toBeEnabled();
    await form.locator('[name="department"]').selectOption({ index: 1 });
    await form.locator('[name="locality"]').fill('Ciudad de Mendoza');
    await form.locator('[name="contact_role"]').fill('Socia gerente');
    const pestaña = context.waitForEvent('page').catch(() => null);
    await page.locator('#terms-link').click();
    const terminos = await pestaña; if (terminos) await terminos.close();
    await expect(form.locator('[name="accepts_terms"]')).toBeEnabled();
    await form.locator('[name="accepts_terms"]').check();
    await form.locator('[name="declares_authority"]').check();
    await revisarPantalla(page, testInfo, { nombre: 'inscripción de Partner', consola });
    await form.getByRole('button', { name: 'Enviar inscripción' }).click();
    await expect(page.locator('#done')).toBeVisible();
    await expect(page.locator('#download-receipt')).toBeVisible();
  });

  test('Hooklight aprueba la inscripción y el Partner activa su cuenta', async ({ page }, testInfo) => {
    const admin = await tokenPanel('administrador', 'global');
    const lista = await api('/v1/administration/partner-enrollments', { token: admin });
    expect(lista.status).toBe(200);
    const fila = JSON.stringify(lista.datos).includes(contacto) &&
      (Array.isArray(lista.datos) ? lista.datos : lista.datos.items || lista.datos.enrollments || []).find(e => JSON.stringify(e).includes(contacto));
    expect(fila, 'la inscripción aparece para revisar').toBeTruthy();
    const ok = await api(`/v1/administration/partner-enrollments/${fila.id}/approve`, { metodo: 'POST', token: admin, cuerpo: { note: 'Aprobado en E2E' } });
    expect([200, 201], JSON.stringify(ok.datos).slice(0, 200)).toContain(ok.status);
    const correo = await esperarCorreo(contacto, { cantidad: 2 });
    const activar = enlaces(correo).find(l => l.includes('/partner/activar#token='));
    expect(activar, 'llega el correo de activación').toBeTruthy();
    await page.goto(activar);
    const form = page.locator('#activation-form');
    await form.locator('[name="new_password"]').fill(clave);
    await form.locator('[name="confirmation"]').fill(clave);
    await form.getByRole('button', { name: 'Activar mi cuenta' }).click();
    await expect(page.getByText(/activ|listo|ingres/i).first()).toBeVisible();
    await revisarPantalla(page, testInfo, { nombre: 'activación de Partner', consola: vigilarConsola(page) });
  });

  test('el Partner ingresa a su panel y ve su código y link de referido', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await page.goto(`${URLS.api}/partner/`);
    await page.locator('#login-email').fill(contacto);
    await page.locator('#login-password').fill(clave);
    await page.getByRole('button', { name: 'Ingresar a Partner', exact: true }).click();
    await expect(page.locator('#login-form')).toBeHidden({ timeout: 20_000 });
    const token = await page.evaluate(() => sessionStorage.getItem('hooklight_partner_token') || sessionStorage.getItem('hooklight_operator_token'))
      || (await api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { email: contacto, password: clave, context: 'auto' } })).datos.access_token;
    const comercial = await api('/v1/partner/commercial', { token });
    expect(comercial.status).toBe(200);
    s.codigo = comercial.datos.referral_code || comercial.datos.code || (JSON.stringify(comercial.datos).match(/HL-[A-F0-9]{20}/i) || [])[0];
    expect(s.codigo, 'el Partner tiene código de referido').toMatch(/^HL-[A-F0-9]{20}$/i);
    await page.goto(`${URLS.api}/partner/#/referrals`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
    await expect(page.getByLabel('Código de referido')).toHaveValue(s.codigo);
    await expect(page.getByLabel('Link de referido')).toHaveValue(`http://127.0.0.1:8765/?ref=${s.codigo}`);
    await revisarPantalla(page, testInfo, { nombre: 'Referidos del Partner', consola });
  });

  test('una persona que entra con el link del Partner queda atribuida a ese Partner', async ({ browser }) => {
    const cuenta = await crearCuentaGratis(browser, { prefijo: 'e2e-referida', referido: s.codigo });
    await expect(cuenta.page.locator('.referral-context')).toContainText('Partner de origen');
    const atribuido = valor(`SELECT p.referral_code FROM partner_referral_clients p JOIN app_users u ON u.id=p.client_user_id
      WHERE lower(u.email)=lower(:'p1')`, [cuenta.email]);
    expect(atribuido).toBe(s.codigo.toUpperCase());
    const otro = await crearCuentaGratis(browser, { prefijo: 'e2e-sin-ref' });
    expect(valor(`SELECT count(*) FROM partner_referral_clients p JOIN app_users u ON u.id=p.client_user_id
      WHERE lower(u.email)=lower(:'p1')`, [otro.email])).toBe('0');
    const invalido = await api('/v1/public/partner-referrals/HL-00000000000000000000');
    expect(invalido.status).toBeGreaterThanOrEqual(400);
    await cuenta.context.close(); await otro.context.close();
  });
});
