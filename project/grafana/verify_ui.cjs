/* LOCAL visual check. Credentials stay in memory; no login or config mutations. */
const { chromium } = require('playwright');
const { spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const root = path.resolve(__dirname, '../..');
const out = path.join(root, 'outputs/grafana-alignment');
let activeBrowser;
function env(name) {
  const r = spawnSync('docker', ['compose', 'exec', '-T', 'grafana', 'printenv', name], {cwd:root,encoding:'utf8'});
  if (r.status !== 0) throw new Error('Cannot read LOCAL Grafana authentication');
  return r.stdout.trim();
}
(async()=>{
  const browser = await chromium.launch({headless:true,channel:process.env.HOOKLIGHT_QA_BROWSER||'chrome'});
  activeBrowser=browser;
  const context = await browser.newContext({viewport:{width:1440,height:1000},
    extraHTTPHeaders:{Authorization:'Basic '+Buffer.from(env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).toString('base64')}});
  const page = await context.newPage();
  const queryErrors=[];
  page.on('response', async response=>{
    if(!response.url().includes('/api/ds/query'))return;
    try { const body=await response.json(); for(const r of Object.values(body.results||{})) if(r.error)queryErrors.push(r.error); } catch {}
  });
  await page.goto('http://127.0.0.1:3000/d/dashboard/hooklight-dashboard', {waitUntil:'domcontentloaded'});
  await page.getByText('Historial de campañas · resultados del rango',{exact:true}).waitFor();
  await page.getByText('Individuales',{exact:true}).first().waitFor();
  await page.screenshot({path:path.join(out,'dashboard-main.png')});
  await page.getByRole('link',{name:'Ver período completo',exact:true}).click();
  await page.waitForURL(url=>Number(url.searchParams.get('from'))>0);
  const fullFrom=new URL(page.url()).searchParams.get('from');
  await page.goto('http://127.0.0.1:3000/d/dashboard/hooklight-dashboard?from='+fullFrom+'&to=now&var-state=completed',{waitUntil:'domcontentloaded'});
  await page.getByText('Historial de campañas · resultados del rango',{exact:true}).evaluate(el=>el.scrollIntoView({block:'start'}));
  await page.getByText('Ensayo validado ficticio Mailpit',{exact:true}).first().waitFor();
  await page.screenshot({path:path.join(out,'dashboard-history.png')});
  await page.goto('http://127.0.0.1:3000/d/dashboard/hooklight-dashboard?from='+fullFrom+'&to=now&viewPanel=20',{waitUntil:'domcontentloaded'});
  await page.getByText('Índice de riesgo del informe · por campaña',{exact:true}).scrollIntoViewIfNeeded();
  await page.getByText('Índice (0–100)',{exact:true}).waitFor();
  await page.screenshot({path:path.join(out,'dashboard-risk.png')});
  const errors=await page.locator('[data-testid="data-testid Panel status error"]').count();
  const result={status:errors||queryErrors.length?'FAIL':'PASS',panel_errors:errors,query_errors:queryErrors,full_from:Number(fullFrom),title:await page.title()};
  fs.writeFileSync(path.join(out,'ui-verification.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
  await browser.close();
  if(errors||queryErrors.length)process.exitCode=1;
})().catch(async e=>{console.error(e.message);if(activeBrowser){const pages=activeBrowser.contexts()[0]?.pages();if(pages?.length)await pages[0].screenshot({path:path.join(out,'dashboard-ui-failure.png')});await activeBrowser.close();}process.exitCode=1;});
