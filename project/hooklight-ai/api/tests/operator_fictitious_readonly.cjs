/* Real installed reads, no business commands, generation or sending. */
const {chromium}=require('playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const output=process.argv[2],evidence=JSON.parse(await fs.readFile(path.join(output,'result.json'),'utf8'));
 const token=require('node:fs').readFileSync(0,'utf8').trim();assert.ok(token);
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const entry of evidence.cases){
  // A browser outside Argentina must still see the campaign's operational timezone.
  const context=await browser.newContext({viewport:{width:entry.width,height:entry.width===390?844:1000},timezoneId:'UTC'});
  await context.addInitScript(t=>{if(location.origin==='http://127.0.0.1:8010')sessionStorage.setItem('hooklight_operator_token',t);},token);
  const page=await context.newPage(),errors=[],external=[];page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',route=>{const u=new URL(route.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)||!['8010','8025'].includes(u.port)){external.push(u.origin);return route.abort();}return route.continue();});
  await page.goto('http://127.0.0.1:8010/operator/#/campaigns/'+entry.campaign+'?tab=monitoring');
  await page.waitForFunction(()=>document.querySelector('#navigation-panel')?.dataset.route===location.hash&&document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');
  const result=await context.request.get('http://127.0.0.1:8010/v1/operator/campaigns/'+entry.campaign+'/monitoring',{headers:{Authorization:'Bearer '+await page.evaluate(()=>sessionStorage.getItem('hooklight_operator_token'))}});assert.equal(result.status(),200);
  const report=await result.json(),panel=page.locator('#monitoring-content');await panel.getByText('Transporte registrado: Mailpit (captura local)',{exact:true}).waitFor();
  for(const event of report.event_times){const value=new Date(event.first_at).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',dateStyle:'short',timeStyle:'short'});assert.ok((await panel.innerText()).includes(value));}
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:path.join(output,entry.width+'-monitoring-verified.png'),fullPage:true});
  await page.goto('http://127.0.0.1:8010/operator/#/intakes');await page.locator('.incoming-request-inbox').getByText('Laboratorio ficticio Faro',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);checks.push({width:entry.width,browser_timezone:'UTC',display_timezone:'Buenos_Aires',transport:'mailpit',console_errors:0,external_requests:0});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'readonly-result.json'),JSON.stringify({result:'PASS',checks,business_writes:0},null,2));
 console.log(JSON.stringify({result:'PASS',checks,business_writes:0}));
})().catch(e=>{console.error(e);process.exit(1);});
