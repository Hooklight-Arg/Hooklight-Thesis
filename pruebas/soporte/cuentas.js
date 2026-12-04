// Alta real de una cuenta de productos (Gratis) por la pantalla, con verificación desde Mailpit.
const { expect } = require('@playwright/test');
const { esperarCorreo, enlaces } = require('./mailpit');
const { valor } = require('./base');

let secuencia = 0;

async function crearCuentaGratis(browser, { prefijo = 'e2e', referido = null } = {}) {
  const email = `${prefijo}-${Date.now()}-${++secuencia}@example.com`;
  const password = `Hooklight${Date.now() % 100000}qa`;
  const context = await browser.newContext({ locale: 'es-AR' });
  const page = await context.newPage();
  await page.goto(referido ? `/?ref=${encodeURIComponent(referido)}#plan-gratis` : '/#plan-gratis');
  await page.locator('#plan-gratis [data-product-signup]').click();
  const dialogo = page.locator('#product-account-dialog');
  if (referido) await expect(dialogo.locator('[name="referral_code"]')).toHaveValue(referido.toUpperCase());
  await dialogo.locator('[data-account-login] [name="email"]').fill(email);
  await dialogo.locator('[data-account-login] button[type="submit"]').click();
  const correo = await esperarCorreo(email);
  await page.goto(enlaces(correo).find(l => l.includes('#account-verify=')));
  const paso = dialogo.locator('[data-step-form]');
  await paso.locator('[name="password"]').fill(password);
  await paso.locator('[name="confirmation"]').fill(password);
  await paso.getByRole('button', { name: 'Activar mi cuenta' }).click();
  await expect.poll(() => page.evaluate(() => window.HooklightProductAccess?.state().ent?.plan?.code), { timeout: 20_000 }).toBe('free');
  const token = await page.evaluate(() => sessionStorage.getItem('hooklight_product_token'));
  const suscriptor = valor(`SELECT s.id FROM entitlement_subscribers s JOIN app_users u ON u.id=s.user_id
                            WHERE lower(u.email)=lower(:'p1') AND s.kind='person'`, [email]);
  return { email, password, context, page, token, suscriptor };
}

module.exports = { crearCuentaGratis };
