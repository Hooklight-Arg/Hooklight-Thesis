const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{const root=process.argv[2],html=await fs.readFile(path.join(root,'awareness.html'),'utf8'),browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
try{for(const width of [1440,390]){const ctx=await browser.newContext({viewport:{width,height:width===390?844:1000},reducedMotion:'reduce'}),page=await ctx.newPage(),external=[];
await page.route('**/*',r=>r.request().url()==='http://127.0.0.1:8998/'?r.fulfill({contentType:'text/html',body:html}):(external.push(r.request().url()),r.abort()));
await page.goto('http://127.0.0.1:8998/');await page.locator('#documented-case').waitFor();await page.locator('#documented-case summary').click();
assert.ok((await page.locator('#documented-case').innerText()).includes('Basado en caso documentado'));
assert.equal(await page.locator('#documented-case a').count(),0);assert.deepEqual(external,[]);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
await page.screenshot({path:path.join(root,'awareness-'+width+'.png'),fullPage:true});checks.push({width,case_and_sources_visible:true,no_external_content:true,no_overflow:true});await ctx.close();}}
finally{await browser.close();}await fs.writeFile(path.join(root,'awareness-ui.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',checks}));})().catch(e=>{console.error(e);process.exit(1);});
