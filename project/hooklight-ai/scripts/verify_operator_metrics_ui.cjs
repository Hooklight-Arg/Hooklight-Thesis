/* Real LOCAL data, existing real administrator, short-lived token kept in memory. */
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict'),{spawnSync}=require('node:child_process');
const {chromium}=require('C:/Users/marti/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root=path.resolve(__dirname,'../../..'),out=path.join(root,'outputs/operator-metrics-review');
const code=`import os,json,psycopg
from app.auth import issue_access_token
from app.auth_repository import Membership
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
 c.read_only=True
 u=c.execute("SELECT u.id::text,u.email FROM app_users u JOIN organization_memberships m ON m.user_id=u.id WHERE u.is_active AND m.is_active AND m.role='platform_admin' LIMIT 1").fetchone()
 print(json.dumps({'token':issue_access_token(Membership(u[0],u[1],None,None,'platform_admin',False),lifetime=600)}))
`;
(async()=>{
 await fs.mkdir(out,{recursive:true});
 const auth=spawnSync('docker',['compose','exec','-T','hooklight-ai','python','-'],{cwd:root,input:code,encoding:'utf8'});assert.equal(auth.status,0,auth.stderr);
 const {token}=JSON.parse(auth.stdout);
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 try{
 const context=await browser.newContext({viewport:{width:1440,height:1100},deviceScaleFactor:1});
 await context.addInitScript(value=>{sessionStorage.setItem('hooklight_operator_token',value);localStorage.setItem('hooklight_operator_theme','dark');},token);
 const page=await context.newPage(),errors=[],writes=[],checks=[];
 page.on('pageerror',e=>errors.push(e.stack||e.message));
 await page.route('**/*',route=>{if(!['GET','HEAD','OPTIONS'].includes(route.request().method())){writes.push(route.request().method()+' '+new URL(route.request().url()).pathname);return route.abort();}return route.continue();});
 await page.goto('http://127.0.0.1:8010/operator/#/metrics');
 const dashboard=page.locator('.operator-metrics');
 async function loaded(){await dashboard.locator('.metrics-filters').waitFor({timeout:60000});await page.waitForFunction(()=>document.querySelector('.operator-metrics')?.getAttribute('aria-busy')==='false');}
 async function screenshot(name){await loaded();const info=await dashboard.evaluate(e=>({width:e.clientWidth,scroll:e.scrollWidth,viewport:innerWidth,documentWidth:document.documentElement.scrollWidth,click:e.querySelector('[data-metrics-click-rate]').textContent,funnel:e.querySelector('.metrics-funnel').textContent}));assert(info.documentWidth<=info.viewport+1,JSON.stringify(info));assert(info.scroll<=info.width+1,JSON.stringify(info));await dashboard.screenshot({path:path.join(out,name+'.png'),style:'.topbar,.environment-banner{visibility:hidden!important}'});checks.push({name,...info});}
 await screenshot('real-general-dark');
 await dashboard.locator('.metrics-top-grid').screenshot({path:path.join(out,'real-general-funnel-dark.png'),style:'.topbar,.environment-banner{visibility:hidden!important}'});
 const response=await page.request.get('http://127.0.0.1:8010/v1/operator/metrics?scope=global&period=full',{headers:{Authorization:'Bearer '+token}});assert.equal(response.status(),200);const data=await response.json();
 const multi=data.organizations.find(o=>o.name==='Laboratorio ficticio Faro');assert(multi);
 await page.selectOption('[data-metrics-filter="organization_id"]',multi.id);await loaded();
 await page.selectOption('[data-metrics-filter="period"]','full');await screenshot('real-organization-dark');
 assert.equal(await dashboard.locator('.metrics-ranking').count(),1);
 await dashboard.locator('.metrics-funnel-layout').screenshot({path:path.join(out,'real-funnel-dark.png')});
 await page.click('#theme-toggle');await screenshot('real-organization-light');
 await dashboard.locator('.metrics-funnel-layout').screenshot({path:path.join(out,'real-funnel-light.png')});
 await dashboard.locator('[data-metrics-tech] summary').click();await dashboard.locator('[data-tech-body] h3').first().waitFor({timeout:60000});
 await dashboard.locator('[data-metrics-segments] summary').click();await dashboard.locator('[data-segments-body] h3').first().waitFor({timeout:60000});await screenshot('real-details-light');
 await dashboard.locator('[data-metrics-tech] summary').click();await dashboard.locator('[data-metrics-segments] summary').click();
 assert(await dashboard.locator('.metrics-map .leaflet-interactive').count()>=1,'Real site marker must be rendered');
 await dashboard.locator('.metrics-map .leaflet-interactive').first().click();await dashboard.locator('.leaflet-popup-content').waitFor();
 await dashboard.locator('[data-metrics-map]').screenshot({path:path.join(out,'real-map.png')});await page.keyboard.press('Escape');
 for(const width of [390,320]){await page.setViewportSize({width,height:1000});await screenshot('real-mobile-'+width);await dashboard.locator('.metrics-funnel-layout').screenshot({path:path.join(out,'real-funnel-'+width+'.png')});}
 await page.setViewportSize({width:1440,height:1100});
 const one=data.campaigns.find(c=>c.sent>0&&c.organization_id!==multi.id);assert(one);
 await page.selectOption('[data-metrics-filter="organization_id"]',one.organization_id);await screenshot('real-single-campaign');
 assert.equal(await dashboard.locator('.metrics-ranking').count(),0);assert.equal(await dashboard.locator('[data-metrics-line]').count(),0);assert.equal(await dashboard.locator('[data-metrics-filter="site_id"]').count(),0);
 const empty=data.organizations.find(o=>o.name==='Hooklight');await page.selectOption('[data-metrics-filter="organization_id"]',empty.id);await screenshot('real-no-sends');
 assert.equal(await dashboard.locator('[data-metrics-click-rate]').textContent(),'N/D');assert.equal(await dashboard.locator('[data-metrics-effectiveness]').textContent(),'N/D');
 await page.click('[data-metrics-clear]');await loaded();
 const fail=route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Fallo controlado de QA'})});
 await page.route('**/v1/operator/metrics?*',fail);await page.selectOption('[data-metrics-filter="organization_id"]',multi.id);await dashboard.locator('[data-metrics-retry]').waitFor();assert.equal(await dashboard.locator('.metrics-funnel').count(),0);await page.unroute('**/v1/operator/metrics?*',fail);await page.click('[data-metrics-retry]');await loaded();
 const original=page.url();
 await page.route('**/v1/operator/metrics?*',async route=>{await new Promise(r=>setTimeout(r,700));await route.continue();});
 await page.selectOption('[data-metrics-filter="period"]','full');await page.evaluate(()=>location.hash='#/organizations');await page.waitForTimeout(1200);assert.equal(await page.locator('.operator-metrics').count(),0);assert(!page.url().includes('#/metrics'));
 assert.equal(errors.length,0,errors.join('\n'));assert.equal(writes.length,0,JSON.stringify(writes));
 await fs.writeFile(path.join(out,'ui.json'),JSON.stringify({result:'PASS',checks,errors,writes,realLocalData:true,manualAcceptance:false},null,2));
 console.log(JSON.stringify({result:'PASS',screens:checks.map(c=>c.name),errors,writes}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
