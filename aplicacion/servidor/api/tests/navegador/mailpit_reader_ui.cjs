/* Read received fictional mail through the real Mailpit UI; no sending. */
const {chromium}=require('playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const output=process.argv[2],state=JSON.parse(await fs.readFile(path.join(output,'result.json'),'utf8'));
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),external=[];
  await context.route('**/*',route=>{const u=new URL(route.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)||!['8010','8025'].includes(u.port)){external.push(u.origin);return route.abort();}return route.continue();});
  const list=await (await fetch('http://127.0.0.1:8025/api/v1/messages')).json();
  const m=list.messages.find(m=>(m.To||[]).some(t=>t.Address==='eva@faro.example.org'));assert.ok(m);
  await page.goto('http://127.0.0.1:8025');await page.getByText(m.Subject,{exact:true}).first().click();await page.waitForTimeout(1000);
  console.log(JSON.stringify({url:page.url(),buttons:await page.locator('button').allTextContents(),frames:page.frames().length}));
  await page.screenshot({path:path.join(output,'mailpit-reader.png'),fullPage:true});
  assert.deepEqual(external,[]);await fs.writeFile(path.join(output,'mailpit-reader.json'),JSON.stringify({result:'PASS',subject:m.Subject,url:page.url(),external_attempts:external},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
