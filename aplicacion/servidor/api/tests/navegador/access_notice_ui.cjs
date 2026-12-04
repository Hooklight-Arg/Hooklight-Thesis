const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Aviso de cuenta no registrada: landing y Panel operativo con API y proveedor sintéticos.
 * Uso: node access_notice_ui.cjs <carpeta-de-capturas>
 *   HOOKLIGHT_QA_CANAL=chromium usa el Chromium de Playwright; SOLO_CAPTURA=1 solo toma capturas (para la versión anterior). */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

const OPERATOR = 'http://127.0.0.1:8996';
const SITE = 'http://127.0.0.1:8997';
const WEB = path.resolve(__dirname, '../../../../web');
const onlyCapture = process.env.SOLO_CAPTURA === '1';
const types = {'.html':'text/html', '.js':'application/javascript', '.css':'text/css', '.svg':'image/svg+xml', '.png':'image/png',
  '.jpg':'image/jpeg', '.ico':'image/x-icon', '.json':'application/json', '.woff2':'font/woff2', '.webp':'image/webp'};

async function operatorScenario(browser, width, output) {
  const context = await browser.newContext({viewport:{width, height:900}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const scenario = {exchange:403, role:'partner_admin'};
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const reply = (body, status = 200) => route.fulfill({status, contentType:'application/json', body:JSON.stringify(body)});
    if (url.hostname === 'accounts.example.test') { scenario.authorize = url; return route.fulfill({status:200, contentType:'text/html', body:'<p>Proveedor</p>'}); }
    if (await serveTestAsset(route)) return;
    assert.equal(url.origin, OPERATOR);
    if (url.pathname === '/health/ready') return reply({mode:'production', status:'ready'});
    if (url.pathname === '/v1/auth/capabilities') return reply({environment:'production', oidc_enabled:true, local_login_enabled:false,
      technical_token_enabled:false, operator_password_login_enabled:true, operator_password_recovery_enabled:false, operator_identity_provider:'google'});
    if (url.pathname === '/v1/auth/config') return reply({authorization_endpoint:'https://accounts.example.test/authorize', client_id:'synthetic',
      scope:'openid email profile', operator_redirect_uri:OPERATOR + '/operator/'});
    if (url.pathname === '/v1/auth/exchange') return scenario.exchange === 403
      ? reply({detail:'Tu usuario no tiene acceso a Hooklight.'}, 403) : reply({access_token:'synthetic-token'});
    if (url.pathname === '/v1/auth/me') return reply({user_id:'u', email:'partner@example.org', role:scenario.role, organization_id:'o', organization_name:'Partner QA'});
    return reply({detail:'No disponible en la prueba.'}, 404);
  });
  const goGoogle = async () => {
    await page.goto(OPERATOR + '/operator/');
    await page.locator('#login-button').click();
    await page.waitForURL(/accounts\.example\.test/);
    await page.goto(OPERATOR + '/operator/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
    await page.waitForFunction(() => document.querySelector('#auth-message').textContent !== '');
  };
  await goGoogle();
  await page.screenshot({path:path.join(output, `operativo-google-sin-acceso-${width}.png`), fullPage:true});
  if (!onlyCapture) {
    assert.equal(await page.locator('#auth-message').textContent(),
      'Esa cuenta de Google no tiene acceso al Panel operativo. Probá con otra cuenta o pedile acceso a un administrador.');
    assert.equal(new URL(page.url()).search, '');
    assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(k => k.startsWith('hooklight_oidc'))), false);
    assert.equal(await page.evaluate(() => Boolean(document.querySelector('#auth-message')
      .compareDocumentPosition(document.querySelector('#local-login-form')) & Node.DOCUMENT_POSITION_FOLLOWING)), true);
    // Recargar no vuelve a intentar el código usado.
    await page.reload();
    await page.locator('#local-email').waitFor({state:'visible'});
    assert.equal(await page.locator('#auth-message').textContent(), '');
    // Cancelar en el proveedor.
    await page.goto(OPERATOR + '/operator/?error=access_denied&state=x');
    await page.waitForFunction(() => document.querySelector('#auth-message').textContent !== '');
    assert.equal(await page.locator('#auth-message').textContent(), 'Cancelaste el ingreso con Google. Podés volver a intentar.');
    assert.equal(new URL(page.url()).search, '');
    // Una cuenta de Partner que entra por Operativo: un solo aviso, sin conservar la sesión.
    scenario.exchange = 200;
    await goGoogle();
    assert.equal(await page.locator('#auth-message').textContent(), 'Esa cuenta es de Partner: ingresá con el enlace «Ingresá en Partner» de abajo.');
    assert.equal(await page.evaluate(() => sessionStorage.getItem('hooklight_operator_token')), null);
    assert.deepEqual(errors, []);
  }
  await context.close();
}

async function landingScenario(browser, width, output, provider) {
  const context = await browser.newContext({viewport:{width, height:900}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const reply = (body, status = 200) => route.fulfill({status, contentType:'application/json', body:JSON.stringify(body)});
    if (['fonts.googleapis.com', 'fonts.gstatic.com'].includes(url.hostname)) return route.abort();
    if (url.origin !== SITE) return route.abort();
    if (url.pathname === '/v1/auth/account/capabilities') return reply({email_signup:false, email_login:true,
      providers:{google:true, microsoft:provider === 'microsoft', apple:false}, guard_web_origin:SITE, guard_install_url:null});
    if (url.pathname === '/v1/auth/capabilities') return reply({environment:'production', local_login_enabled:false});
    if (url.pathname === '/v1/auth/account/oauth/finish') return reply({status:'use_signup', method:provider});
    if (url.pathname.startsWith('/v1/')) return reply({detail:'No disponible en la prueba.'}, 404);
    const file = path.join(WEB, decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname));
    if (!file.startsWith(WEB)) return route.abort();
    try { return route.fulfill({status:200, contentType:types[path.extname(file)] || 'application/octet-stream', body:await fs.readFile(file)}); }
    catch { return route.fulfill({status:404, body:''}); }
  });
  await page.goto(SITE + '/');
  await page.evaluate(() => localStorage.setItem('hooklight-account-proof:synthetic-state',
    JSON.stringify({verifier:'synthetic-verifier', expires:Date.now() + 600000})));
  await page.goto(SITE + '/#account-sso=synthetic-state');
  const feedback = page.locator('#product-account-dialog [data-account-feedback]');
  await page.waitForFunction(() => {
    const text = document.querySelector('#product-account-dialog [data-account-feedback]')?.textContent || '';
    return text && !text.startsWith('Esperá') && !text.startsWith('Consultando') && !text.startsWith('Un momento');
  });
  await page.screenshot({path:path.join(output, `landing-${provider}-sin-registrar-${width}.png`)});
  if (!onlyCapture) {
    const name = provider === 'microsoft' ? 'Microsoft' : 'Google';
    assert.equal(await feedback.textContent(), `Esa cuenta de ${name} todavía no está registrada. Tocá «Continuar con ${name}» para crearla.`);
    assert.equal(await page.locator('#product-signup-tab').getAttribute('aria-selected'), 'true');
    assert.equal(await page.locator('[data-signup-unavailable]').isHidden(), true);
    assert.equal(await page.evaluate(() => document.activeElement?.dataset.provider), provider);
    // Visible, una sola indicación: no queda otro texto de «no disponible» en el diálogo.
    const visible = await page.evaluate(() => [...document.querySelectorAll('#product-account-dialog p')]
      .filter(p => p.offsetParent && p.textContent.trim()).map(p => p.textContent.trim()));
    assert.equal(visible.filter(text => /no está disponible|Todavía no tenés/.test(text)).length, 0);
    assert.deepEqual(errors, []);
  }
  await context.close();
}

(async () => {
  const output = process.argv[2];
  await fs.mkdir(output, {recursive:true});
  const channel = process.env.HOOKLIGHT_QA_CANAL === 'chromium' ? undefined : 'msedge';
  const browser = await chromium.launch({headless:true, ...(channel ? {channel} : {})});
  try {
    for (const width of [1440, 390]) {
      await operatorScenario(browser, width, output);
      await landingScenario(browser, width, output, 'google');
      await landingScenario(browser, width, output, 'microsoft');
      console.log(`${onlyCapture ? 'CAPTURA' : 'PASS'} ${width}px: aviso único con el nombre del proveedor en Operativo y landing`);
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
