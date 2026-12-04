const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Ingreso a Partner aislado: API sintética, proveedor de identidad falso y sin datos reales.
 * Uso: node partner_login_ui.cjs <carpeta-de-capturas>  (HOOKLIGHT_QA_CANAL=chromium para el Chromium de Playwright). */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

const ORIGIN = 'http://127.0.0.1:8996';
const PRODUCTION = {environment:'production', oidc_enabled:true, local_login_enabled:false, technical_token_enabled:false,
  operator_password_login_enabled:true, operator_password_recovery_enabled:false, operator_identity_provider:'google',
  partner_password_login_enabled:true, partner_password_recovery_enabled:false, partner_oidc_enabled:true};

(async () => {
  const output = process.argv[2];
  await fs.mkdir(output, {recursive:true});
  const channel = process.env.HOOKLIGHT_QA_CANAL === 'chromium' ? undefined : 'msedge';
  const browser = await chromium.launch({headless:true, ...(channel ? {channel} : {})});
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({viewport:{width, height:900}});
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      const scenario = {capabilities:PRODUCTION, exchange:403, calls:[]};
      await page.route('**/*', async route => {
        const url = new URL(route.request().url());
        const reply = (body, status = 200) => route.fulfill({status, contentType:'application/json', body:JSON.stringify(body)});
        if (url.hostname === 'accounts.example.test') {
          scenario.calls.push('provider');
          scenario.authorize = url;
          return route.fulfill({status:200, contentType:'text/html', body:'<p>Proveedor sintético</p>'});
        }
        if (await serveTestAsset(route)) return;
        assert.equal(url.origin, ORIGIN);
        if (url.pathname === '/v1/auth/capabilities') return reply(scenario.capabilities);
        if (url.pathname === '/v1/auth/config') return reply({authorization_endpoint:'https://accounts.example.test/authorize',
          client_id:'synthetic-client', scope:'openid email profile', operator_redirect_uri:ORIGIN + '/operator/', partner_redirect_uri:ORIGIN + '/partner/'});
        if (url.pathname === '/v1/auth/partner-login' || url.pathname === '/v1/auth/local-login') {
          scenario.calls.push(url.pathname);
          return reply({detail:'Correo o contraseña incorrectos.'}, 401);
        }
        if (url.pathname === '/v1/auth/exchange') {
          scenario.calls.push(url.pathname);
          scenario.exchangeBody = route.request().postDataJSON();
          if (scenario.hold) await new Promise(resolve => { scenario.release = resolve; });
          return scenario.exchange === 403 ? reply({detail:'Tu usuario no tiene acceso a Hooklight.'}, 403) : reply({access_token:'synthetic-token'});
        }
        // Se corta después del ingreso: el resto del panel tiene sus propias pruebas.
        if (url.pathname === '/v1/auth/me') return scenario.me ? reply(scenario.me) : reply({detail:'Falla temporal sintética'}, 503);
        if (url.pathname === '/v1/partner/portfolios') return reply(scenario.portfolios || []);
        if (url.pathname === '/partner/' || url.pathname === '/partner/partner.js' || url.pathname === '/partner/partner.css') {
          const file = url.pathname === '/partner/' ? 'partner.html' : url.pathname.slice('/partner/'.length);
          return route.fulfill({body:await fs.readFile(path.join(__dirname, '../../app/static', file)),
            contentType:file.endsWith('.css') ? 'text/css' : file.endsWith('.js') ? 'application/javascript' : 'text/html'});
        }
        return reply({detail:'No disponible en la prueba.'}, 404);
      });
      const message = () => page.locator('#auth-message').textContent();

      // 1. Producción: contraseña habilitada y Google con su propia vuelta.
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').waitFor({state:'visible'});
      assert.equal((await page.locator('#provider-login').textContent()).trim(), 'Continuar con Google');
      assert.equal(await page.locator('#provider-login img').getAttribute('src'), '/operator/sso-google.svg?v=20261202-2');
      assert.equal(await page.locator('#login-email').isEnabled(), true);
      assert.equal(await page.locator('#password-help').isHidden(), true);
      assert.equal(await page.locator('#password-availability').isHidden(), true);
      assert.equal(await page.locator('#auth-divider').isVisible(), true);
      await page.screenshot({path:path.join(output, `partner-login-${width}.png`), fullPage:true});

      // 2. La contraseña va por la entrada de Partner y el error queda arriba del formulario.
      await page.locator('#login-email').fill('partner@example.org');
      await page.locator('#login-password').fill('SyntheticPassword123!');
      await page.getByRole('button', {name:'Ingresar a Partner', exact:true}).click();
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent === 'Correo o contraseña incorrectos.');
      assert.deepEqual(scenario.calls, ['/v1/auth/partner-login']);
      assert.equal(await page.evaluate(() => {
        const notice = document.querySelector('#auth-message'), form = document.querySelector('#login-form');
        return Boolean(notice.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING);
      }), true);

      // 3. Google con una cuenta sin acceso: un solo aviso, con el nombre del proveedor, y la dirección limpia.
      scenario.calls = [];
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      const params = scenario.authorize.searchParams;
      assert.equal(params.get('redirect_uri'), ORIGIN + '/partner/');
      assert.equal(params.get('code_challenge_method'), 'S256');
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(params.get('state')));
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent.startsWith('Esa cuenta de Google'));
      assert.equal(await message(), 'Esa cuenta de Google no tiene acceso a Partner. Probá con otra cuenta o pedile acceso al administrador de tu empresa.');
      assert.equal(new URL(page.url()).search, '');
      assert.equal(scenario.exchangeBody.redirect_uri, ORIGIN + '/partner/');
      assert.equal(scenario.exchangeBody.context, 'auto');
      assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(key => key.includes('oidc'))), false);
      await page.screenshot({path:path.join(output, `partner-google-sin-acceso-${width}.png`), fullPage:true});

      // 4. Recargar no reintenta el código usado; un estado ajeno no se canjea.
      scenario.calls = [];
      await page.reload();
      await page.locator('#provider-login').waitFor({state:'visible'});
      assert.deepEqual(scenario.calls, []);
      await page.goto(ORIGIN + '/partner/?code=otro&state=ajeno');
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent !== '');
      assert.equal(await message(), 'El ingreso no se pudo completar. Volvé a intentar.');
      assert.deepEqual(scenario.calls, []);

      // 5. Proveedor configurado con otro nombre: el aviso lo nombra.
      scenario.capabilities = {...PRODUCTION, operator_identity_provider:'microsoft'};
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent.startsWith('Esa cuenta de Microsoft'));

      // 6. Solo proveedor: el formulario se ve desactivado con su aviso; nunca una tarjeta vacía.
      scenario.capabilities = {...PRODUCTION, partner_password_login_enabled:false, operator_password_login_enabled:false};
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').waitFor({state:'visible'});
      assert.equal(await page.locator('#login-form').isVisible(), true);
      assert.equal(await page.locator('#login-email').isDisabled(), true);
      assert.equal(await page.locator('#password-availability').isVisible(), true);

      // 7. Sin vuelta propia de Partner: no aparece Google y la contraseña sigue disponible.
      scenario.capabilities = {...PRODUCTION, partner_oidc_enabled:false};
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#login-email').waitFor({state:'visible'});
      await page.waitForFunction(() => document.querySelector('#provider-login').hidden);
      assert.equal(await page.locator('#auth-divider').isHidden(), true);
      assert.equal(await page.locator('#login-email').isEnabled(), true);

      // 8. Ingreso exitoso con Google: guarda la sesión y sigue a cargar el panel.
      scenario.capabilities = PRODUCTION; scenario.exchange = 200;
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent !== '');
      assert.equal(await page.evaluate(() => sessionStorage.getItem('hooklight_partner_token')), null); // la falla de /me cierra la sesión
      assert.equal(scenario.exchangeBody.code, 'synthetic-code');

      // 9. Mientras vuelve de Google se ve «Comprobando tu acceso…» y no el formulario.
      scenario.hold = true;
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
      await page.waitForFunction(() => document.querySelector('#auth-title').textContent === 'Comprobando tu acceso…');
      assert.equal(await page.locator('#auth-entry').isHidden(), true);
      assert.equal(await page.locator('#auth-progress').isVisible(), true);
      await page.screenshot({path:path.join(output, `partner-comprobando-${width}.png`), fullPage:true});
      scenario.hold = false; scenario.release();
      await page.waitForFunction(() => document.querySelector('#auth-title').textContent === 'Ingresá a tu panel Partner');
      assert.equal(await page.locator('#auth-entry').isVisible(), true);

      // 10. El administrador de Hooklight entra aunque todavía no haya Partners: ve el panel vacío y cómo dar de alta el primero.
      scenario.me = {user_id:'u', email:'admin@example.org', role:'platform_admin', organization_id:'o', organization_name:'Hooklight'};
      scenario.portfolios = [];
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
      await page.locator('#section-empty').waitFor({state:'visible'});
      assert.equal(await page.locator('#auth-view').isHidden(), true);
      assert.equal(await page.locator('#section-empty h1').textContent(), 'Todavía no hay ningún Partner');
      assert.equal(await page.locator('#section-empty a.button').getAttribute('href'), '/operator/#/administration/partners');
      for (const hidden of ['#partner-org-label', '#partner-navigation', '#partner-bell', '#partner-go', '#section-overview'])
        assert.equal(await page.locator(hidden).isHidden(), true, hidden);
      assert.equal(await page.evaluate(() => sessionStorage.getItem('hooklight_partner_token')), 'synthetic-token');
      await page.screenshot({path:path.join(output, `partner-admin-sin-partners-${width}.png`), fullPage:true});
      await page.locator('#app-view .product-lockup').click();
      assert.equal(await page.locator('#section-empty').isVisible(), true);
      await page.locator('#account-button').click();
      assert.equal(await page.locator('#account-panel a[href="#/profile"]').isHidden(), true);
      await page.locator('#logout').click();
      assert.equal(await page.locator('#auth-entry').isVisible(), true);
      scenario.me = {...scenario.me, role:'partner_admin'};
      await page.goto(ORIGIN + '/partner/');
      await page.locator('#provider-login').click();
      await page.waitForURL(/accounts\.example\.test/);
      await page.goto(ORIGIN + '/partner/?code=synthetic-code&state=' + encodeURIComponent(scenario.authorize.searchParams.get('state')));
      await page.waitForFunction(() => document.querySelector('#auth-message').textContent.startsWith('Tu cuenta todavía'));
      scenario.me = null; scenario.portfolios = null;

      assert.deepEqual(errors, []);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      console.log(`PASS ${width}px: contraseña por partner-login, Google con vuelta propia, aviso único arriba, dirección limpia, «Comprobando tu acceso…» y panel vacío para Hooklight`);
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
