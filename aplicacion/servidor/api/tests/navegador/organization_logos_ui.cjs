const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Full intake UI with synthetic submissions, no real API writes. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],external=[],submitted=[];
  page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const url=new URL(route.request().url());
   if(url.origin!=='http://127.0.0.1:8996'){external.push(url.origin);return route.abort();}
   if(url.pathname==='/intake/catalog')return route.fulfill({json:{items:[]}});
   if(url.pathname.endsWith('/brand-logos/manifest.json'))return route.fulfill({json:{}});
   if(url.pathname==='/intake/submissions'){submitted.push(route.request().postDataJSON());return route.fulfill({json:{submission_id:'synthetic-receipt',receipt_pdf_base64:'c3ludGhldGlj'}});}
   if(url.pathname.endsWith('intake-complete.html'))return route.fulfill({contentType:'text/html',body:'<p>Solicitud sintética registrada</p>'});
   const name=path.basename(url.pathname);
   if(!/^intake(?:-terms)?\.(html|css|js)$/.test(name))throw new Error('Unexpected fixture asset '+name);
   return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',name))});
  });
  await page.goto('http://127.0.0.1:8996/intake.html');
  const png=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=320;c.height=160;const g=c.getContext('2d');g.fillStyle='#183149';g.fillRect(0,0,320,160);g.fillStyle='#fff';g.font='bold 88px sans-serif';g.textAlign='center';g.fillText('AC',160,112);return c.toDataURL('image/png').split(',')[1];});
  const input=page.locator('#organization-logo');
  await input.setInputFiles({name:'bad.png',mimeType:'image/png',buffer:Buffer.from('not an image')});
  await page.waitForFunction(()=>document.querySelector('#organization-logo').validationMessage.includes('imagen válida'));
  await page.locator('#remove-organization-logo').click();assert.equal(await input.evaluate(e=>e.validationMessage),'');
  await input.setInputFiles({name:'logo.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg></svg>')});
  assert.match(await input.evaluate(e=>e.validationMessage),/PNG, JPG o WebP/);
  await input.setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  await page.getByText('Logo listo.',{exact:false}).waitFor();
  assert.equal(await page.locator('#organization-logo-preview').evaluate(e=>e.naturalWidth),128);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.locator('.company-logo-field').screenshot({path:path.join(output,`${width}-carga-opcional.png`)});
  async function fill(){
   await page.locator('[name=organization_name]').fill('Acme Cooperativa sintética');await page.locator('#sector').selectOption('Educación');
   await page.locator('#country').selectOption('Argentina');await page.locator('#province').selectOption('Mendoza');await page.locator('#department').selectOption('Capital');
   await page.locator('[name=email_setup_type][value=external_service]').check();await page.locator('[name=recipient_mode][value=individual]').check();
   for(const [name,value] of Object.entries({contact_name:'Ana Ejemplo',contact_role:'Responsable',contact_email:'ana@example.org'}))await page.locator(`[name=${name}]`).fill(value);
   await page.locator('#custom-system-name').fill('Portal sintético');await page.locator('#add-system').click();
   for(const [name,value] of Object.entries({first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',area:'Soporte',role:'Analista',age:'26-35'})){const field=page.locator(`#participants [data-field=${name}]`);if(name==='age')await field.selectOption(value);else await field.fill(value);};
   const today=await page.locator('#allowed-start-date').getAttribute('min');await page.locator('#allowed-start-date').fill(today);await page.locator('#allowed-end-date').fill(today);
   const popup=context.waitForEvent('page');await page.locator('#detailed-information-link').click();await (await popup).close();
   await page.locator('[name=participants_informed]').check();await page.locator('[name=authorization_confirmed]').check();await page.locator('button[type=submit]').click();
   await page.locator('#review-screen').waitFor({state:'visible'});
  }
  await fill();assert.equal(await page.locator('#authorization-document img').count(),1);
  await page.reload();await page.locator('#review-screen').waitFor({state:'visible'});assert.equal(await page.locator('#authorization-document img').count(),1);
  await page.locator('#edit-authorization').click();assert.equal(await page.locator('#organization-logo-preview').isVisible(),true);
  await fill();await page.locator('#final-signature-confirmation').check();await page.locator('#final-submit').click();await page.waitForURL('**/intake-complete.html');
  assert.match(submitted[0].organization_logo,/^data:image\/png;base64,/);assert.ok(submitted[0].organization_logo.length<96000);
  await page.goto('http://127.0.0.1:8996/intake.html');await fill();assert.equal(await page.locator('#authorization-document img').count(),0);
  await page.locator('#final-signature-confirmation').check();await page.locator('#final-submit').click();await page.waitForURL('**/intake-complete.html');assert.equal('organization_logo' in submitted[1],false);
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);checks.push(`${width}: optional upload, raster validation, preview, thumbnail, remove, review, reload, edit, submit and no-logo flow`);await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'results.json'),JSON.stringify({status:'PASS',synthetic:true,checks},null,2));console.log(JSON.stringify({status:'PASS',checks}));
})().catch(e=>{console.error(e);process.exitCode=1;});
