const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');

const assets = path.join(__dirname, '../../app/static');
const details = {
  status: 'Terminada',
  campaign: {id: 'synthetic', name: 'Evaluación educativa · Empresa de ejemplo'},
  organization: {name: 'Empresa de ejemplo'},
  recipient_counts: {enabled: 30, confirmed: 30},
  company_preferences: {},
  dates: {start_date: '2026-11-02', end_date: '2026-11-13', results_close_at: '2026-11-16'},
  today: '2026-11-20',
  schedule: {approved: true, deliveries: [{sent:true, sent_at:'2026-11-04T14:00:00Z'}]},
  metrics: {total: {accepted_deliveries:30, rates: [
    {population:'accepted', unit:'deliveries', metric:'opened_unique', numerator:12, denominator:30},
    {population:'accepted', unit:'deliveries', metric:'clicked_unique', numerator:8, denominator:30, percent:26.67},
  ]}},
  holidays: {},
  aggregate: {participants:30, click_rate:26.67, median:300, exposure_score:25},
  area_segments: [
    {label: 'Administración', sent_users: 10, click_users: 3},
    {label: 'Operaciones', sent_users: 11, click_users: 2},
    {label: 'Finanzas', unavailable_reason: 'Sin datos · para proteger otro grupo'},
    {label: 'Compras', unavailable_reason: 'Sin datos · menos de 5 personas'},
  ],
  report_available: true,
};

async function checkPanel(browser, partner, width, theme, output) {
  const page = await browser.newPage({viewport: {width, height: 940}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.setContent(`<html lang="es" data-theme="${theme}"><body><main id="host"></main></body></html>`);
  await page.addStyleTag({content: `body {background:${theme === 'dark' ? '#0b1322' : '#f4f7fb'}}`});
  await page.addStyleTag({path: path.join(assets, 'campaign-detail.css')});
  for (const script of ['ui-style-values.js', 'individual-report.js', 'campaign-detail.js']) {
    await page.addScriptTag({path: path.join(assets, script)});
  }
  await page.evaluate(async ({details, partner}) => {
    const individual = async () => ({visible: true, enabled: true});
    const controller = createCampaignDetail({
      api: async url => url.includes('/individual-reports') ? individual() : details,
      context: () => ({user:{role:'platform_admin'}}),
      partner: partner ? {load: async () => details, role: () => 'partner_admin',
                          individualReport: () => individual} : null,
    });
    await controller.mount(document.querySelector('#host'), {id: 'synthetic'}, 'results');
  }, {details, partner});
  await page.getByRole('button', {name:'Generar informe individual'}).waitFor();
  await page.getByRole('tab', {name:'Resultados e informe'}).scrollIntoViewIfNeeded();

  const chart = page.getByRole('region', {name:'Clic por área'});
  assert.equal(await chart.locator('.bar-fill').count(), 2);
  assert.match(await chart.innerText(), /Administración\s+30\s?%/);
  assert.match(await chart.innerText(), /Compras\s+Sin datos · menos de 5 personas/);
  assert.match(await chart.innerText(), /Finanzas\s+Sin datos · para proteger otro grupo/);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
  if (!partner) {
    await page.getByRole('heading', {name:'Interacción con los correos'}).waitFor();
    await page.getByRole('heading', {name:'Envíos por semana'}).waitFor();
  }
  assert.deepEqual(errors, []);
  if (output) await page.locator('#host').screenshot({path: path.join(output,
    `resultados-${partner ? 'partner' : 'operativo'}-${width}-${theme}.png`)});
  await page.close();
}

async function captureReport(browser, html, output) {
  const page = await browser.newPage({viewport: {width:1050,height:950}});
  await page.route(/^https?:/, route => route.abort());
  await page.goto(pathToFileURL(path.resolve(html)).href);
  const section = page.locator('#detalle');
  assert.equal(await section.locator('.area-withheld svg').count(), 0);
  assert.match(await section.innerText(), /Compras\s+Sin datos · menos de 5 personas/);
  assert.match(await section.innerText(), /Finanzas\s+Sin datos · para proteger otro grupo/);
  await section.screenshot({path: path.join(output, 'informe-agregado-por-area.png')});
  await page.close();
}

(async () => {
  const [output, html] = process.argv.slice(2);
  if (output) await fs.mkdir(output, {recursive:true});
  const executablePath = process.env.HOOKLIGHT_CATALOG_CHROMIUM;
  const browser = await chromium.launch(executablePath ? {executablePath} : {channel:'msedge'});
  try {
    for (const partner of [false, true]) {
      await checkPanel(browser, partner, 1366, 'light', output);
      await checkPanel(browser, partner, 390, 'dark', output);
    }
    if (html && output) await captureReport(browser, html, output);
    console.log('PASS: resultados en Operativo y Partner, móvil y escritorio, e informe individual conservado.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
