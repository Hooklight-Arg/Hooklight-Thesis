const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');
const { serveTestAsset } = require('../support/offline_assets.cjs');

const origin = 'http://127.0.0.1:8995';
const manifestPath = path.join(__dirname, '../../app/static/brand-logos/manifest.json');
const items = [
  {name:'Asociart ART', aliases:['Asociart Sociedad Anónima'], category:'Riesgos del trabajo (ART)', group:'Seguros y ART'},
  {name:'La Caja', aliases:[], category:'Seguros', group:'Seguros y ART'},
  {name:'Superintendencia de Riesgos del Trabajo', aliases:['SRT'], category:'Organismo público', group:'Organismos públicos'},
  {name:'Coca-Cola Argentina', aliases:[], category:'Consumo masivo', group:'Otros'},
];
const baseline = {
  organization_name:'Organización de prueba', organization_sector:'Educación',
  organization_country:'Argentina', organization_province:'Mendoza', organization_department:'Capital',
  contact_name:'Ejemplo', contact_email:'qa@example.invalid', contact_role:'Administración',
  email_setup_type:'external_service', organization_domains:[], recipient_mode:'individual',
  participants:[], shared_mailboxes:[], systems:[{name:'La Caja'}],
  allowed_start_date:'2026-12-01', allowed_end_date:'2026-12-11', campaign_difficulty:'media',
};

async function simulateConsent(browser, mode, width, output) {
  const context = await browser.newContext({viewport:{width,height:880},colorScheme:width<500?'dark':'light'});
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === '/intake/catalog') return route.fulfill({json:{items}});
    if (url.pathname === '/intake/invitation') return route.fulfill({json:{company_name:'Ejemplo',partner_name:'Partner de prueba'}});
    if (url.pathname === '/intake/renewal') return route.fulfill({json:{baseline}});
    if (url.pathname.startsWith('/intake/drafts')) return route.fulfill({json:{exists:false}});
    if (url.pathname.endsWith('/manifest.json')) {
      return route.fulfill({body:await fs.readFile(manifestPath),contentType:'application/json'});
    }
    if (await serveTestAsset(route)) return;
    return route.abort();
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const fragment = {directo:'', partner:'#invite=' + 'a'.repeat(43), renovacion:'#renewal=capacidad-de-prueba'}[mode];
  await page.goto(origin + '/intake/' + fragment);
  if (mode === 'partner') await page.getByText(/Invitación de Partner de prueba/).waitFor();
  if (mode === 'renovacion') {
    await page.locator('[name="confirm_systems"][value="update"]').check();
    assert.match(await page.locator('#selected-systems').innerText(), /La Caja/);
  }

  const catalog = page.locator('#suggested-systems');
  const search = page.locator('#system-search');
  const groups = catalog.locator('details');
  const publicGroup = groups.filter({has:page.getByText('Organismos públicos · 1 marca', {exact:true})});
  await publicGroup.locator('summary').waitFor();
  assert.equal(await groups.count(), 3);
  assert.equal(await catalog.locator('details[open]').count(), 0);
  await publicGroup.locator('summary').press('Enter');
  await publicGroup.locator('.system-option').waitFor({state:'visible'});
  await search.fill('asociart sociedad anonima');
  assert.equal(await groups.count(), 1);
  assert.match(await catalog.locator('details[open] summary').innerText(), /Seguros y ART · 1 de 2/);
  await catalog.getByRole('checkbox', {name:'Asociart ART'}).check();
  assert.match(await page.locator('#selected-systems').innerText(), /Asociart ART/);
  assert.equal(await catalog.evaluate(node => Boolean(document.querySelector('#selected-systems')
    .compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)), true);

  await search.fill('seguros y art');
  assert.equal(await catalog.locator('.system-option:visible').count(), 2);
  const logo = catalog.getByRole('checkbox', {name:'Asociart ART'}).locator('..').locator('img');
  assert.equal(await logo.evaluate(async image => { await image.decode(); return image.naturalWidth > 0; }), true);
  if (output) await page.locator('.catalog-panel').screenshot({path:path.join(output,`catalogo-${mode}-${width}.png`)});
  await search.fill('srt');
  assert.equal(await catalog.getByRole('checkbox', {name:'Superintendencia de Riesgos del Trabajo'}).count(), 1);
  await search.fill('');
  assert.equal(await catalog.locator('details[open]').count(), 1);
  assert.equal(await publicGroup.locator('.system-option').isVisible(), true);
  assert.match(await page.locator('#selected-systems').innerText(), /Asociart ART/);
  assert.deepEqual(errors, []);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
  await context.close();
}

async function simulateOperator(browser) {
  const page = await browser.newPage();
  await page.setContent('<h1 id="navigation-title"></h1><p id="navigation-description"></p><a id="navigation-back"></a><main id="navigation-results"></main>');
  await page.addScriptTag({path:path.join(__dirname,'../../app/static/operator-brand-catalog.js')});
  await page.evaluate(async items => {
    const brands = items.map(({name,aliases,category,group}, i) => ({
      canonical_name:name, aliases, sector:category, group, origin:'Argentina',
      id:String(i), status:'no_case', submissions:[],
    }));
    const data = {brands, pending:[], totals:{pending_human_review:0, with_case:0, no_case:4, pending:0, catalog:4}};
    const catalog = createBrandCatalog({
      api:async () => data, state:{user:{role:'platform_admin'}}, current:() => true,
      escapeHtml:value => String(value).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;'),
    });
    await catalog.render({subsection:'catalog'}, 1);
  }, items);
  const groups = page.locator('[data-bc-group]');
  const search = page.locator('[data-bc-search]');
  assert.equal(await groups.count(), 3);
  assert.equal(await page.locator('[data-bc-group][open]').count(), 0);
  await page.getByText('Seguros y ART · 2 marcas', {exact:true}).press('Enter');
  await search.fill('srt');
  assert.equal(await groups.count(), 1);
  assert.match(await page.locator('[data-bc-brand]:visible').innerText(), /Superintendencia/);
  await search.fill('asociart sociedad anonima');
  assert.match(await groups.locator('summary').innerText(), /Seguros y ART · 1 de 2/);
  await search.fill('');
  assert.equal(await page.locator('[data-bc-group][open]').count(), 1);
  assert.match(await page.locator('[data-bc-group][open] summary').innerText(), /Seguros y ART/);
  await page.close();
}

(async () => {
  const output = process.argv[2];
  if (output) await fs.mkdir(output, {recursive:true});
  const executablePath = process.env.HOOKLIGHT_CATALOG_CHROMIUM;
  const browser = await chromium.launch(executablePath ? {executablePath} : {channel:'msedge'});
  try {
    await simulateConsent(browser, 'directo', 1440, output);
    await simulateConsent(browser, 'directo', 390, output);
    await simulateConsent(browser, 'partner', 1440, output);
    await simulateConsent(browser, 'renovacion', 1440, output);
    await simulateOperator(browser);
    console.log('PASS: alta directa (escritorio y móvil), Partner, renovación y catálogo del Operativo.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
