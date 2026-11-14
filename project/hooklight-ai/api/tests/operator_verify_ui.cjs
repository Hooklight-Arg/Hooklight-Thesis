const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function run() {
  const base = process.env.HOOKLIGHT_QA_URL || 'http://127.0.0.1:19463';
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const page = await browser.newPage();
    const user = { email: 'admin@example.test', role: 'platform_admin', organization_id: null };
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('response', response => {
      if (response.url().startsWith(base + '/operator/') && response.status() >= 400) {
        if (/operator-(order|products)\./.test(response.url())) errors.push(response.url());
      }
    });
    await page.route('**/v1/**', route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith('/capabilities')) return route.fulfill({ json: { local_login_enabled: true } });
      if (path.endsWith('/local-login') || path.endsWith('/context/global')) {
        return route.fulfill({ json: { access_token: 'fixture-admin', user } });
      }
      if (path === '/v1/auth/me') return route.fulfill({ json: user });
      if (path === '/v1/entitlements/me') return route.fulfill({ json: { products: ['verify'] } });
      if (path === '/v1/operator/verify/activity') {
        return route.fulfill({ json: { consultations: 7, high_risk: 2, plan: 'Plan QA', distribution: { Bajo: 5, Alto: 2 } } });
      }
      return route.fulfill({ json: { items: [], total: 0, next_cursor: null, organizations: [] } });
    });
    await page.goto(base + '/operator/');
    await page.locator('#local-email').fill(user.email);
    await page.locator('#local-password').fill('fixture-password');
    await page.locator('#local-password').press('Enter');
    await page.waitForFunction(() => !document.getElementById('app-view').hidden);
    const sections = [
      ['verify', 'Verify', 'Plan QA'],
      ['verify/consultations', 'Consultas', 'Alto'],
      ['verify/quota', 'Configuración de Verify', 'Elegí una empresa'],
      ['guard/configuration', 'Configuración de Guard', 'Elegí una empresa'],
      ['academy/configuration', 'Configuración de Academy', 'Elegí una empresa'],
    ];
    for (const [section, title, content] of sections) {
      const hash = '#/products/' + section;
      await page.evaluate(value => { location.hash = value; }, hash);
      await page.waitForFunction(value => {
        const panel = document.getElementById('navigation-panel');
        return panel.dataset.route === value && panel.getAttribute('aria-busy') === 'false';
      }, hash);
      assert.equal(await page.locator('#navigation-title').innerText(), title);
      assert.ok((await page.locator('#navigation-results').innerText()).includes(content));
      console.log(hash, title);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
