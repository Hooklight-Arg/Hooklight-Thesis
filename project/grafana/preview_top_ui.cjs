/* Review only the separate preview. Does not save or modify dashboard settings. */
const {chromium}=require('playwright');
const {spawnSync}=require('child_process');
const fs=require('fs');
const path=require('path');
const root=path.resolve(__dirname,'../..');
const out=path.join(root,'outputs/grafana-top-preview');
const evidence=JSON.parse(fs.readFileSync(path.join(out,'verification.json'),'utf8'));
let browser;
function env(name){
 const r=spawnSync('docker',['compose','exec','-T','grafana','printenv',name],{cwd:root,encoding:'utf8'});
 if(r.status!==0)throw new Error('Cannot authenticate to LOCAL Grafana');return r.stdout.trim();
}
(async()=>{
 browser=await chromium.launch({headless:true,channel:'chrome'});
 const context=await browser.newContext({viewport:{width:1440,height:980},extraHTTPHeaders:{
  Authorization:'Basic '+Buffer.from(env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).toString('base64')}});
 const page=await context.newPage();
 const errors=[];
 page.on('response',async r=>{if(!r.url().includes('/api/ds/query'))return;try{for(const v of Object.values((await r.json()).results||{}))if(v.error)errors.push(v.error)}catch{}});
 await page.goto(evidence.preview_url,{waitUntil:'networkidle'});
 await page.getByText('① Riesgo de la organización',{exact:true}).waitFor();
 await page.getByText('② Efectividad del señuelo',{exact:true}).waitFor();
 await page.screenshot({path:path.join(out,'preview-desktop.png')});
 await page.screenshot({path:path.join(out,'preview-panels.png'),clip:{x:317,y:256,width:1110,height:375}});
 const mainBox=await page.getByText('4',{exact:true}).first().boundingBox();
 if(!mainBox||mainBox.x>1050||mainBox.y>630)throw new Error('Funnel values are outside the panel');
 fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify({query_errors:errors,body:(await page.locator('body').innerText()).slice(-9000)},null,2));
 if(errors.length)throw new Error(JSON.stringify(errors));
 await browser.close();
 console.log('Preview screenshot captured; no query errors');
})().catch(async e=>{console.error(e.message);if(browser)await browser.close();process.exitCode=1;});
