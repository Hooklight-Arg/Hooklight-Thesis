/* Run against the candidate web and API on an isolated local database.
   node public_plans_ui.cjs http://127.0.0.1:18827 path/to/captures */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium, expect} = require('playwright/test');

const base = new URL(process.argv[2] || 'http://127.0.0.1:18827');
const output = path.resolve(process.argv[3] || 'outputs/planes-publicos/capturas');
const quotePath = '/v1/plans/company/quote';
const usd = value => 'USD ' + new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2}).format(Number(value));

assert.ok(['localhost', '127.0.0.1', '[::1]'].includes(base.hostname), 'Usá una API local de QA');

async function quote(page, size) {
  const response = await page.request.get(new URL(`${quotePath}?personas=${size}`, base).href);
  assert.equal(response.status(), 200);
  const plan = await response.json();
  assert.equal(plan.currency, 'USD');
  assert.equal(plan.personas, size);
  return plan.contact_required ? 'Contactanos' : usd(plan.pro_price_usd);
}

async function checkProducts(section, expectedNames, expectedPrices) {
  const summary = section.locator('.plan-products summary:visible');
  await expect(summary).toHaveCount(1);
  await summary.click();
  const visible = section.locator('.plan-product:visible');
  await expect(visible.getByRole('heading')).toHaveText(expectedNames);
  await expect(visible.locator('.plan-product-price')).toHaveText(expectedPrices);
}

async function checkPlans(browser, {width, theme, captures}) {
  const context = await browser.newContext({
    viewport: {width, height: 1000},
    colorScheme: theme,
    reducedMotion: 'reduce',
  });
  try {
    const page = await context.newPage();
    const errors = [];
    const writes = [];
    const requests = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => {
      const request = route.request();
      if (new URL(request.url()).origin !== base.origin) return route.abort();
      // The page's automatic visit counter is unrelated to plan enrollment.
      if (new URL(request.url()).pathname === '/v1/public/funnel/visit') return route.fulfill({status: 204});
      if (!['GET', 'HEAD'].includes(request.method())) {
        writes.push(request.url());
        return route.abort();
      }
      return route.continue();
    });
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname === quotePath) requests.push(Number(url.searchParams.get('personas')));
    });
    const section = page.locator('#planes');
    const heading = section.getByRole('heading', {level: 2});
    const subtitle = section.locator('#plans-subtitle');
    const plans = section.getByRole('tablist');
    const enterprises = plans.getByRole('tab', {name: 'Empresas'});
    const people = plans.getByRole('tab', {name: 'Personas'});
    const partners = plans.getByRole('tab', {name: 'Partners'});
    const price = section.locator('#pro-quote-value');
    const shot = async (name, locator = section) => {
      if (!captures) return;
      // These elements can overlap the section when a capture is taller than the viewport.
      const fixedElements = page.locator('.site-header, .skip-link');
      const visibility = await fixedElements.evaluateAll(elements => elements.map(element => {
        const previous = element.style.visibility;
        element.style.visibility = 'hidden';
        return previous;
      }));
      try {
        await locator.screenshot({path: path.join(output, `${width}-${theme}-${name}.png`), animations: 'disabled'});
      } finally {
        await fixedElements.evaluateAll((elements, values) => {
          elements.forEach((element, index) => { element.style.visibility = values[index]; });
        }, visibility);
      }
    };

    const catalogResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/v1/verify/plans');
    await page.goto(new URL('/#planes', base).href);
    const catalog = await catalogResponse;
    assert.equal(catalog.status(), 200);
    const plansByCode = Object.fromEntries((await catalog.json()).map(plan => [plan.code, plan]));
    assert.equal(plansByCode.free.verify_limit, 3);
    assert.equal(plansByCode.free.verify_window_hours, 168);
    for (const code of ['plus', 'pro', 'clients']) assert.equal(plansByCode[code].verify_limit, null);
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await expect(enterprises).toHaveAttribute('aria-selected', 'true');
    await expect(heading).toHaveText('Protegé a todo tu equipo');
    await expect(subtitle).toContainText('Medí el riesgo humano');
    await expect(price).toHaveText(await quote(page, 10));
    await expect(section.locator('#plan-pro [data-verify-plan="pro"]')).toHaveText('Verify: ilimitado');
    await expect(section.locator('.plan-products summary:visible')).toHaveCount(1);
    await expect(section.locator('.plan-product:visible')).toHaveCount(0);
    await expect(section.getByRole('table')).toBeHidden();
    await shot('empresas-01-hasta-10');

    for (const [name, size, capture] of [
      ['11–50', 50, 'empresas-02-11-a-50'],
      ['51–100', 100, 'empresas-03-51-a-100'],
      ['100+', 101, 'empresas-04-mas-de-100'],
    ]) {
      await section.getByRole('radio', {name, exact: true}).check();
      await expect(price).toHaveText(await quote(page, size));
      assert.equal(requests.at(-1), size);
      await shot(capture);
    }

    const teamSize = section.getByRole('spinbutton', {name: 'Cantidad exacta (101 o más)'});
    await teamSize.fill('135');
    await expect(price).toHaveText(await quote(page, 135));
    assert.equal(requests.at(-1), 135);
    await shot('empresas-05-135-personas');
    await teamSize.fill('100');
    await expect(price).toHaveText('Ingresá una cantidad entera de 101 a 1.000.000.');
    await expect(teamSize).toHaveAttribute('aria-invalid', 'true');
    assert.equal(requests.at(-1), 135);
    await section.getByRole('radio', {name: '≤10', exact: true}).check();
    await expect(price).toHaveText(await quote(page, 10));
    await checkProducts(section, ['Verify', 'Guard', 'Academy', 'Simulator'], ['USD 7 / mes', 'USD 7 / mes', 'USD 6 / mes', 'USD 15 / mes']);
    await shot('empresas-sueltos');

    await people.click();
    await expect(people).toHaveAttribute('aria-selected', 'true');
    await expect(heading).toHaveText('Verificá antes de actuar');
    await expect(subtitle).toContainText('Empezá gratis');
    for (const [id, code] of [['plan-gratis', 'free'], ['plan-plus', 'plus']]) {
      const plan = section.locator('#' + id);
      await expect(plan.locator('[data-plan-price]')).toHaveText(usd(plansByCode[code].price_usd));
    }
    await expect(section.locator('#plan-gratis [data-verify-plan]')).toHaveText('Verify: 3 consultas por semana');
    await expect(section.locator('#plan-plus [data-verify-plan]')).toHaveText('Verify: ilimitado');
    await expect(section.locator('#plan-plus [data-guard-plan]')).toHaveText('Guard: sin tope comercial');
    await checkProducts(section, ['Verify', 'Guard'], ['USD 5 / mes', 'USD 6 / mes']);
    const verifyStandalone = section.locator('#planes-personas .plan-product').filter({
      has: page.getByRole('heading', {name: 'Verify', exact: true}),
    });
    await expect(verifyStandalone.getByText('30 consultas por mes', {exact: true})).toBeVisible();
    await shot('personas');

    const account = page.getByRole('dialog');
    const headerAccount = page.getByRole('button', {name: 'Iniciar sesión / Registrate', exact: true});
    await headerAccount.click();
    await expect(account.getByRole('tab', {name: 'Iniciar sesión'})).toHaveAttribute('aria-selected', 'true');
    await account.getByRole('button', {name: 'Cerrar'}).click();
    await expect(headerAccount).toBeFocused();

    const signup = section.getByRole('button', {name: 'Crear cuenta gratis'});
    const plansUrl = page.url();
    await signup.press('Enter');
    await expect(account.getByRole('tab', {name: 'Crear cuenta'})).toHaveAttribute('aria-selected', 'true');
    await expect(account.getByRole('tab', {name: 'Crear cuenta'})).toBeFocused();
    await expect(account.getByText('Empezá con el plan Gratis.')).toBeVisible();
    await expect(signup).toHaveAttribute('aria-expanded', 'true');
    await expect(page).toHaveURL(plansUrl);
    await shot('registro-gratis', account);
    await page.keyboard.press('Escape');
    await expect(account).toBeHidden();
    await expect(signup).toBeFocused();
    await expect(signup).toHaveAttribute('aria-expanded', 'false');

    await people.press('ArrowLeft');
    await expect(partners).toBeFocused();
    await expect(partners).toHaveAttribute('aria-selected', 'true');
    await expect(heading).toHaveText('Llevá Hooklight a tus clientes');
    await expect(subtitle).toContainText('consultora');
    await expect(section.locator('#plan-clientes')).toContainText('30%');
    await expect(section.locator('#plan-clientes')).toContainText('50%');
    await expect(section.locator('#plan-clientes')).toContainText('USD 19 / mes');
    await expect(section.locator('.plan-products summary:visible')).toHaveCount(0);
    await expect(section.locator('.plan-product:visible')).toHaveCount(0);
    await shot('partners');

    await section.locator('#comparar-planes summary').click();
    const table = section.getByRole('table');
    for (const label of ['Protección personal', 'Para tu equipo', 'Soporte']) {
      await expect(table.getByRole('rowheader', {name: label, exact: true})).toBeVisible();
    }
    await expect(table.getByRole('columnheader', {name: 'Pro ★ Más elegido'})).toBeVisible();
    const clientsQuota = table.locator('[data-verify-plan="clients"]');
    await expect(clientsQuota).toHaveText('Ilimitado');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (width < 820) {
      const scroller = section.locator('.plan-comparison-scroll');
      assert.ok(await scroller.evaluate(el => el.scrollWidth > el.clientWidth));
      await scroller.evaluate(el => { el.scrollLeft = 165; });
    }
    await shot('comparar', section.locator('#comparar-planes'));
    await section.locator('#comparar-planes summary').click();
    for (const href of await section.locator('a.plan-card-cta').evaluateAll(links => links.map(link => link.getAttribute('href')))) {
      const target = new URL(href, base);
      assert.equal(target.pathname, '/planes');
      assert.match(target.searchParams.get('aud'), /^(persona|empresa|partner)$/);
      assert.equal(target.hash, '#resumen-suscripcion');
    }
    await section.getByRole('link', {name: 'Quiero ser revendedor'}).click();
    await expect(page).toHaveURL(/\/planes\?aud=partner&plan=reseller#resumen-suscripcion$/);
    await expect(page.getByText('Contanos tu caso', {exact: true})).toBeVisible();
    await expect(page.locator('#contacto textarea[name="message"]')).toHaveValue(/Partner Revendedor/);
    await expect(page.locator('#contacto select[name="need"]')).toHaveValue('partner_reseller');

    await page.goto(new URL('/#plan-plus', base).href);
    await expect(people).toHaveAttribute('aria-selected', 'true');
    await expect(section.locator('#plan-plus')).toBeInViewport();
    await page.goto(new URL('/#comparar-planes', base).href);
    await expect(table).toBeVisible();
    const verifyCatalog = page.waitForResponse(response => new URL(response.url()).pathname === '/v1/verify/plans');
    await page.goto(new URL('/soluciones/verify.html', base).href);
    assert.equal((await verifyCatalog).status(), 200);
    const faq = page.locator('.faq-answer');
    await expect(faq.locator('[data-verify-plan="plus"]')).toHaveText('Plus: ilimitado');
    await expect(faq.locator('[data-verify-plan="pro"]')).toHaveText('Pro: ilimitado');
    await expect(faq.locator('[data-verify-plan="clients"]')).toHaveText('Clientes: ilimitado');
    assert.deepEqual(writes, []);
    assert.deepEqual(errors, []);
    console.log(`${width}px ${theme}: Gratis 3/semana, Plus/Pro/Clientes ilimitado, Verify suelto 30/mes por USD 5, tramos, registro y contacto OK`);
  } finally {
    await context.close();
  }
}

async function checkQuoteRecovery(browser) {
  const page = await browser.newPage();
  try {
    await page.goto(new URL('/#planes', base).href);
    const price = page.locator('#pro-quote-value');
    await expect(price).toHaveText(await quote(page, 10));
    const slowQuote = page.waitForRequest(request => request.url().includes('personas=50'));
    await page.route('**/v1/plans/company/quote?personas=50', async route => {
      await new Promise(resolve => setTimeout(resolve, 450));
      await route.fulfill({json: {currency: 'USD', price_usd: '1.00', personas: 50}}).catch(() => {});
    });
    await page.getByRole('radio', {name: '11–50', exact: true}).check();
    await slowQuote;
    await page.getByRole('radio', {name: '51–100', exact: true}).check();
    await expect(price).toHaveText(await quote(page, 100));
    await page.unrouteAll({behavior: 'wait'});
    await expect(price).toHaveText(await quote(page, 100));

    const failedQuote = '**/v1/plans/company/quote?personas=50';
    await page.route(failedQuote, route => route.fulfill({status: 503, json: {detail: 'QA'}}));
    await page.getByRole('radio', {name: '11–50', exact: true}).check();
    await expect(price).toHaveText('La cotización no está disponible en este momento.');
    await page.unroute(failedQuote);
    await page.getByRole('button', {name: 'Volver a cotizar'}).click();
    await expect(price).toHaveText(await quote(page, 50));
    console.log('Respuesta demorada, fallo HTTP 503 y recuperación de la cotización OK');
  } finally {
    await page.close();
  }
}

(async () => {
  await fs.mkdir(output, {recursive: true});
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  try {
    await checkPlans(browser, {width: 1440, theme: 'dark', captures: true});
    await checkPlans(browser, {width: 390, theme: 'dark', captures: true});
    await checkPlans(browser, {width: 1440, theme: 'light', captures: true});
    await checkPlans(browser, {width: 390, theme: 'light', captures: true});
    await checkPlans(browser, {width: 320, theme: 'dark', captures: false});
    await checkQuoteRecovery(browser);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
