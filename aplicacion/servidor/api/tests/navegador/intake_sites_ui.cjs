const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Actual intake assets; default HTTP fixtures or --served LOCAL GET-only mode.
   No authorization or message is submitted in either mode. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});
 const served=process.argv.includes('--served'),base=served?'http://127.0.0.1:8010':'http://127.0.0.1:8998';
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390,320]){
  const context=await browser.newContext({viewport:{width,height:2400}}),page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const url=new URL(route.request().url());
   if(served){
    if(url.origin!==base)return route.abort();
    if(route.request().method()!=='GET'){errors.push('Business write blocked: '+url.pathname);return route.abort();}
    return route.continue();
   }
   assert.equal(url.origin,base);
   if(url.pathname==='/intake/catalog')return route.fulfill({json:{items:[]}});
   if(url.pathname.includes('/intake/drafts'))return route.fulfill({json:{exists:false}});
   if(url.pathname.endsWith('manifest.json'))return route.fulfill({json:{}});
   if(route.request().method()!=='GET')throw new Error('No business writes permitted: '+url.pathname);
   const name=url.pathname.endsWith('/')?'intake.html':path.basename(url.pathname);
   const type=name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html';
   return route.fulfill({body:await fs.readFile(path.join(__dirname,'../../app/static',name)),contentType:type});
  });
  await page.goto(base+'/intake/');
  for(const [key,value]of Object.entries({organization_name:'Empresa de ejemplo',contact_name:'Ana Ejemplo',contact_role:'Directora',contact_email:'ana@example.org'}))await page.locator(`[name=${key}]`).fill(value);
  await page.locator('#sector').selectOption('Educación');await page.locator('#country').selectOption('Argentina');
  await page.locator('#province').selectOption('Mendoza');await page.locator('#department').selectOption('Capital');await page.locator('#locality').fill('Ciudad de Mendoza');
  await page.locator('[name=email_setup_type][value=external_service]').check();await page.locator('[name=recipient_mode][value=mixed]').check();
  for(const [key,value]of Object.entries({first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',area:'Soporte',role:'Analista',age:'26-35'})){
   const field=page.locator(`#participants [data-field=${key}]`);if(key==='age')await field.selectOption(value);else await field.fill(value);
  }
  for(const [key,value]of Object.entries({label:'Administración',email:'administracion@example.org',area:'Administración',estimated_users:'1'}))await page.locator(`#shared-mailboxes [data-field=${key}]`).fill(value);
  const minimum=await page.locator('#allowed-start-date').getAttribute('min');await page.locator('#allowed-start-date').fill(minimum);await page.locator('#allowed-end-date').fill(minimum);
  await page.evaluate(()=>{customSystems.push('Sistema interno');renderSelectedSystems();detailedInformationOpened=true;updateInformationStatus();});
  await page.locator('[name=participants_informed]').check();await page.locator('[name=authorization_confirmed]').check();
  let payload=await page.evaluate(()=>buildValidatedPayload());assert(payload);
  assert.equal(payload.sites.length,1);assert.equal(payload.sites[0].locality,'Ciudad de Mendoza');
  assert.equal(payload.participants[0].site_id,payload.sites[0].id);assert.equal(payload.shared_mailboxes[0].site_id,payload.sites[0].id);
  assert.equal(await page.locator('#participants [data-field=site_id]').isVisible(),false);
  await page.evaluate(()=>scrollTo(0,0));await page.locator('.form-section').first().screenshot({path:path.join(output,`real-intake-single-${width}.png`)});
  await page.locator('[name=multiple_sites][value=yes]').check();await page.locator('#primary-site-name').fill('Casa central');
  const second=page.locator('.organization-site').first();
  for(const [key,value]of Object.entries({name:'Sede Sur',country:'Argentina',province:'Mendoza',department:'San Rafael',locality:'Ciudad de San Rafael'})){
   const field=second.locator(`[data-site-field=${key}]`);if(['country','province'].includes(key))await field.selectOption(value);else await field.fill(value);
  }
  assert.equal(await page.locator('#participants [data-field=site_id]').inputValue(),'');
  const sites=await page.evaluate(()=>siteController.sites());
  await page.locator('#participants [data-field=site_id]').selectOption(sites[1].id);await page.locator('#shared-mailboxes [data-field=site_id]').selectOption(sites[0].id);
  payload=await page.evaluate(()=>buildValidatedPayload());assert(payload);assert.equal(payload.sites[1].locality,'Ciudad de San Rafael');
  assert.equal(payload.participants[0].site_id,payload.sites[1].id);assert.equal(payload.shared_mailboxes[0].estimated_users,1);
  const draft=await page.evaluate(()=>captureDraft());assert.equal(draft.version,2);
  await page.evaluate(d=>restoreDraft(d),draft);
  assert.equal(await page.locator('#participants [data-field=site_id]').inputValue(),sites[1].id);
  assert.equal(await page.locator('#locality').inputValue(),'Ciudad de Mendoza');
  assert.equal(await page.locator('[data-site-field=locality]').inputValue(),'Ciudad de San Rafael');
  assert.equal(await page.locator('[name=authorization_confirmed]').isChecked(),false);
  await page.locator('#add-site').click();assert.equal(await page.locator('.organization-site').count(),2);
  const thirdId=(await page.evaluate(()=>siteController.sites()))[2].id;
  await page.locator('#participants [data-field=site_id]').selectOption(thirdId);
  await page.locator('.organization-site').last().locator('button').click();assert.match(await page.locator('#sites-error').textContent(),/Reasigná/);
  await page.locator('#participants [data-field=site_id]').selectOption(sites[1].id);await page.locator('.organization-site').last().locator('button').click();
  assert.equal(await page.locator('.organization-site').count(),1);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.evaluate(()=>scrollTo(0,0));await page.locator('.form-section').first().screenshot({path:path.join(output,`real-intake-multi-${width}.png`)});
  await page.locator('#participants').screenshot({path:path.join(output,`real-intake-recipient-${width}.png`)});
  await page.locator('#shared-mailboxes').screenshot({path:path.join(output,`real-intake-mailbox-${width}.png`)});
  page.once('dialog',d=>d.accept());await page.locator('[name=multiple_sites][value=no]').click();
  assert.equal(await page.locator('#participants [data-field=site_id]').isVisible(),false);
  assert.equal(await page.locator('#participants [data-field=site_id]').inputValue(),sites[0].id);
  assert.deepEqual(errors,[]);checks.push({width,passed:true,single_default:true,multi_explicit:true,locality_roundtrip:true,mailbox_one:true,draft_v2:true,protected_removal:true,consolidation:true,overflow:false});
  await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'intake-sites-ui.json'),JSON.stringify(checks,null,2));console.log(JSON.stringify(checks));
})().catch(e=>{console.error(e);process.exitCode=1;});
