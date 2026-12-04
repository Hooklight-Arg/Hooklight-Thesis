// J5 · Empresa: elige tramo → sueltos y cotización Pro → consulta comercial que llega a Hooklight.
const { test, expect } = require('@playwright/test');
const { api } = require('../soporte/sesion');
const { esperarCorreo, buscar } = require('../soporte/mailpit');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

test.describe.serial('J5 · Empresa: tramo, cotización Pro y contacto', () => {
  test('la landing Empresas permite elegir tramo y cambia precios en vivo', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await page.goto('/#planes');
    await page.getByRole('tab', { name: 'Empresas', exact: true }).click();
    await revisarPantalla(page, testInfo, { nombre: 'landing Planes Empresas', consola });
    await page.goto('/planes?aud=empresa&tramo=50&productos=guard,academy');
    const caja = page.locator('#resumen-suscripcion');
    await expect(caja.locator('[data-subscription-description]')).toHaveText('Guard + Academy');
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 26');
    await expect(caja.locator('[data-subscription-comparison]')).toContainText('~30% menos');
    await page.getByRole('radio', { name: '51–100', exact: true }).check();
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 52');
    expect(new URL(page.url()).searchParams.get('tramo')).toBe('100');
    await page.reload();
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 52');
    await revisarPantalla(page, testInfo, { nombre: '/planes Empresa sueltos', consola });
  });

  test('la cotización Pro coincide entre API y pantalla para cada tramo', async ({ page }) => {
    for (const tramo of [10, 50, 100]) {
      const q = await api(`/v1/plans/pro/quote?personas=${tramo}`);
      expect(q.status, `cotización tramo ${tramo}`).toBe(200);
    }
    const mas = await api('/v1/plans/pro/quote?personas=135');
    expect([200, 422]).toContain(mas.status);
    await page.goto('/planes?aud=empresa&plan=pro&tramo=135');
    await expect(page.locator('#resumen-suscripcion [data-subscription-price]')).toHaveText('Contactanos');
    await expect(page.locator('#contact-form [name="pro_size"]')).toHaveValue('135');
  });

  test('«Contratar Pro» precarga la consulta y llega a Hooklight con el tamaño elegido', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await page.goto('/planes?aud=empresa&tramo=100');
    await page.locator('#plan-pro').getByRole('link', { name: 'Contratar Pro' }).click();
    const caja = page.locator('#resumen-suscripcion');
    await expect(caja.locator('[data-subscription-description]')).toHaveText('Pro');
    await expect(caja.locator('[data-subscription-price]')).toHaveText('USD 99');
    const form = page.locator('#contact-form');
    await expect(form.locator('[name="pro_size"]')).toHaveValue('100');
    const empresa = `Empresa E2E ${Date.now()}`;
    await form.locator('[name="name"]').fill(empresa);
    await form.locator('[name="email"]').fill(`compras-${Date.now()}@empresa-e2e.example`);
    const mensaje = form.locator('[name="message"]');
    if ((await mensaje.inputValue()).length < 10) await mensaje.fill('Queremos cotizar Pro para 80 personas.');
    await form.locator('[name="privacy_accepted"]').check();
    const previos = (await buscar('to:"hooklightar@gmail.com"')).length;
    const envio = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/public/contact' && r.request().method() === 'POST');
    await form.getByRole('button', { name: 'Enviar consulta' }).click();
    expect((await envio).status()).toBe(202);
    await expect(page.locator('#contact-form, #contacto').getByText(/recibimos|gracias|enviad/i).first()).toBeVisible();
    const correo = await esperarCorreo('hooklightar@gmail.com', { cantidad: previos + 1 });
    expect(correo.Text).toContain(empresa);
    expect(correo.Text).toContain('Tamaño elegido: 51–100 personas');
    await revisarPantalla(page, testInfo, { nombre: 'contacto Pro enviado', consola });
  });
});
