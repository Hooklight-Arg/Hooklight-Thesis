const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const {serveTestAsset}=require('../support/offline_assets.cjs');

async function run() {
  const base = process.env.HOOKLIGHT_QA_URL || 'http://127.0.0.1:19463';
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  try {
    const page = await browser.newPage();
    await page.route('**/*', async route => {
      if(await serveTestAsset(route))return;
      if(new URL(route.request().url()).pathname==='/health/ready')return route.fulfill({json:{status:'ready',mode:'local_safe'}});
      throw new Error('Unexpected non-API browser request: '+route.request().url());
    });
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
      if (path === '/v1/administration/entitlements/product-summary/verify') {
        return route.fulfill({ json: {start:'2026-11-01',end:'2026-11-18',partners:[],organizations:[],subscribers:[],
          total:7,previous_total:0,active:1,previous_active:0,attention:[],ranking:[],
          daily:[{date:'2026-11-18',direct:7,partner:0,total:7}],record_count:1,
          records:[{subscriber_name:'Empresa sintética',created_at:'2026-11-18',risk_level:'Alto',risk_score:80,reasons:[{description:'Pedido de credenciales'}]}] } });
      }
      return route.fulfill({ json: { items: [], total: 0, next_cursor: null, organizations: [] } });
    });
    await page.goto(base + '/operator/');
    await page.locator('#local-email').fill(user.email);
    await page.locator('#local-password').fill('fixture-password');
    await page.locator('#local-password').press('Enter');
    await page.waitForFunction(() => !document.getElementById('app-view').hidden);
    const sections = [
      ['verify', 'Verify', 'Suscriptores con actividad'],
      ['verify/consultations', 'Verify', 'Alto'],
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
      if(section==='verify/consultations')assert.equal(await page.getByRole('heading',{name:'Consultas',exact:true}).count(),1);
      console.log(hash, title);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
