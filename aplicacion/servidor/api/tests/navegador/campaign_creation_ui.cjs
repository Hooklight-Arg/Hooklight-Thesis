const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Full Operator UI with isolated synthetic API fixtures, no live mutations. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { randomUUID } = require('node:crypto');

(async () => {
  const output = process.argv[2] || path.join(os.tmpdir(), 'hooklight-b03-visual');
  await fs.mkdir(output, { recursive: true });
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge' });
  const checks = [];
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 1000 } });
      const page = await context.newPage();
      const errors = [], unexpected = [];
      let expectedFailure = false, loseResponse = false, rejected = false, noConsent = false, posts = 0;
      const org = { organization_id: '11111111-1111-4111-8111-111111111111', organization_name: 'AXION energy', classification: 'operational', archived: false };
      const other = { ...org, organization_id: '22222222-2222-4222-8222-222222222222', organization_name: 'Organización B' };
      let user = { email: 'fixture@example.com', ...org, role: 'campaign_manager' };
      const consent = { id: '33333333-3333-4333-8333-333333333333', authority_first_name: 'Ana', authority_last_name: 'Pérez', allowed_start_date: '2026-10-01T03:00:00Z', allowed_end_date: '2026-11-30T23:00:00Z', authorized_brand_names: 'Portal interno' };
      const items = [{ id: 'legacy', name: 'Campaña histórica', status: 'completed', organization_id: org.organization_id }];
      const receipts = new Map();
      page.on('pageerror', error => errors.push(error.message));
      page.on('console', msg => { if (msg.type() === 'error' && !expectedFailure) errors.push(msg.text()); });
      await context.addInitScript(() => sessionStorage.setItem('hooklight_operator_token', 'synthetic-browser-fixture'));
      await page.route('**/*', async route => {
    if(await serveTestAsset(route)) return;
        const url = new URL(route.request().url());
        const json = body => route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) });
        if (url.origin !== 'http://127.0.0.1:8993') { unexpected.push(url.origin); return route.abort(); }
        if (url.pathname === '/operator/' || /^\/operator\/[\w-]+\.(js|css)$/.test(url.pathname)) {
          const file = url.pathname === '/operator/' ? 'operator.html' : path.basename(url.pathname);
          return route.fulfill({ contentType: file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html', body: await fs.readFile(path.join(__dirname, '../../app/static', file)) });
        }
        if (url.pathname === '/health/ready') return json({ status: 'ready', mode: 'local_safe' });
        if (url.pathname === '/v1/auth/capabilities') return json({ local_login_enabled: true });
        if (url.pathname === '/v1/auth/me') return json(user);
        if (url.pathname === '/v1/auth/organizations') return json({ organizations: [org, other], selected_organization_id: user.organization_id, selected_organization: user, total: 2, offset: 0, limit: 50, alerts: [] });
        if (url.pathname === '/v1/auth/organization') {
          user = { ...user, ...(route.request().postDataJSON().organization_id === other.organization_id ? other : org) };
          return json({ user, access_token: 'synthetic-' + user.organization_id });
        }
        if (url.pathname === '/v1/operator/overview') return json({ counts: { pending_intakes: 0, pending_systems: 0, pending_drafts: 0, open_campaigns: items.length, individual_count: 0, shared_count: 0 }, guard: {} });
        if (url.pathname.endsWith('/campaign-options')) return json({ authorizations: noConsent ? [] : [consent] });
        if (url.pathname.endsWith('/campaigns')) {
          if (route.request().method() === 'GET') return json({ items: items.filter(item => url.pathname.includes(item.organization_id)), has_more: false });
          posts++;
          if (rejected) return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: 'Elegí una autorización institucional vigente y aprobada para esta organización.' }) });
          const body = route.request().postDataJSON();
          let item = receipts.get(body.idempotency_key);
          const replayed = Boolean(item);
          if (!item) {
            item = { id: randomUUID(), name: body.name, organization_id: user.organization_id, status: 'draft', is_active: false };
            receipts.set(body.idempotency_key, item); items.unshift(item);
          }
          if (loseResponse) { loseResponse = false; return route.abort('failed'); }
          return json({ campaign: item, replayed });
        }
        if (url.pathname.endsWith('/monitoring')) return json({ campaign: { name: items[0].name, status: 'draft', execution_mode: 'local_safe' }, events: [], recipient_metrics: [] });
        unexpected.push(url.pathname); return json({});
      });
      await page.goto('http://127.0.0.1:8993/operator/');
      await page.getByRole('button', { name: '+ Nueva campaña', exact: true }).click();
      await page.locator('#campaign-create-name').fill('   ');
      await page.locator('#campaign-create-submit').click();
      assert.equal(posts, 0);
      assert.equal(await page.locator('#campaign-create-name').evaluate(el => el.validationMessage), 'Escribí un nombre visible para la campaña.');
      await page.locator('#campaign-create-name').fill('Concientización Octubre 2026');
      const visibleForm = await page.locator('#campaign-create-name').evaluate(el => {
        const r = el.getBoundingClientRect(), top = document.querySelector('.topbar').getBoundingClientRect().bottom;
        return r.top >= top && r.bottom <= innerHeight;
      });
      assert(visibleForm, 'Sticky header must not cover the name input');
      await page.locator('#campaign-create-form').screenshot({ path: path.join(output, `form-${width}.png`) });
      await page.locator('#campaign-create-submit').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'creada en AXION energy' }).waitFor();
      assert.equal(items.length, 2);
      assert.equal(await page.locator('#context-campaign-list strong').first().textContent(), 'Concientización Octubre 2026');
      await page.reload();
      await page.locator('#context-campaign-list strong').filter({ hasText: 'Concientización Octubre 2026' }).waitFor();
      assert.equal(posts, 1, 'Reload must not create');
      await page.getByRole('button', { name: '+ Nueva campaña', exact: true }).click();
      await page.locator('#campaign-create-name').fill('Concientización Noviembre 2026');
      await page.locator('#campaign-create-submit').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'Noviembre' }).waitFor();
      assert.equal(items.length, 3);
      await page.screenshot({ path: path.join(output, `success-${width}.png`) });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Viewport overflow');
      assert.deepEqual(errors, []);
      await page.locator('#context-campaign-list button').first().click();
      await page.locator('#monitoring-content h2').filter({ hasText: 'Concientización Noviembre 2026' }).waitFor();
      if (width === 390) await page.locator('#menu-button').click();
      await page.locator('[data-section="overview"]').click();
      checks.push(`${width}: normal_create_two_reload_invalid_name_no_overflow_no_console_errors`);

      expectedFailure = true; rejected = true;
      await page.getByRole('button', { name: '+ Nueva campaña', exact: true }).click();
      await page.locator('#campaign-create-name').fill('Sin consentimiento');
      await page.locator('#campaign-create-submit').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'Elegí una autorización' }).waitFor();
      assert.equal(await page.locator('#campaign-create-name').isEnabled(), true);
      rejected = false; loseResponse = true;
      await page.locator('#campaign-create-name').fill('Simulación Portal Interno');
      await page.locator('#campaign-create-submit').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'No se pudo confirmar' }).waitFor();
      assert.equal(await page.locator('#campaign-create-name').isDisabled(), true);
      await page.reload();
      await page.locator('#campaign-create-message').filter({ hasText: 'Hay una creación pendiente' }).waitFor();
      await page.locator('#campaign-create-submit').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'creada en AXION energy' }).waitFor();
      assert.equal(items.filter(item => item.name === 'Simulación Portal Interno').length, 1);
      expectedFailure = false;
      checks.push(`${width}: readable_consent_error_lost_response_reload_retry_no_duplicate`);
      const postsBeforeSwitch = posts;
      await page.locator('#organization-select').selectOption(other.organization_id);
      await page.locator('#campaign-organization-name').filter({ hasText: 'Organización B' }).waitFor();
      await page.locator('#context-campaign-list').filter({ hasText: 'Todavía no hay campañas' }).waitFor();
      assert.equal(posts, postsBeforeSwitch);
      assert.equal(await page.locator('#campaign-create-form').isHidden(), true);
      noConsent = true;
      await page.locator('#campaign-list-refresh').click();
      await page.locator('#campaign-create-message').filter({ hasText: 'No hay una autorización' }).waitFor();
      assert.equal(await page.locator('#new-campaign').isDisabled(), true);
      assert.deepEqual(unexpected, []);
      assert.deepEqual(errors, []);
      checks.push(`${width}: switch_clears_form_list_no_implicit_creation_missing_consent`);
      await context.close();
    }
    console.log(JSON.stringify({ passed: checks.length, checks, screenshots: output, external_requests: 0 }));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
