const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Synthetic browser coverage of confirmation/edit and both signature gates. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 const base={organization_name:'Cooperativa Ejemplo',organization_sector:'Educación',organization_country:'Argentina',organization_province:'Mendoza',organization_department:'Capital',organization_logo:null,organization_domains:[],email_setup_type:'external_service',recipient_mode:'mixed',contact_name:'Ana Ejemplo',contact_role:'Directora',contact_email:'ana@example.org',contact_phone:null,campaign_goal:'Reconocer comunicaciones sospechosas',participants:[{participant_id:'00000000-0000-4000-8000-000000000001',first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',area:'Soporte',role:'Analista',age:'26-35',location:'Capital'}],shared_mailboxes:[{participant_id:'00000000-0000-4000-8000-000000000002',label:'Mesa de ayuda',email:'mesa@example.org',area:'Soporte',usage_scope:'single_area',estimated_users:3,location:null}],systems:[{system_id:'00000000-0000-4000-8000-000000000003',name:'Banco Nación',sector:'Educación',declared_usage:'Portal interno',visibility:'commercial_internal_use'}],allowed_start_date:'2025-01-01',allowed_end_date:'2025-01-07',campaign_difficulty:'media'};
 base.systems=['Banco Nación','Banco Macro','ARCA','EDEMSA','BBVA Argentina','Mercado Pago','ITC','Movistar Argentina','Banco Galicia','Santander Argentina'].map((name,index)=>({...base.systems[0],name,system_id:'00000000-0000-4000-8000-'+String(index+10).padStart(12,'0')}));
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:950}}),page=await context.newPage(),errors=[],submitted=[],previews=[];
  let currentBaseline=base;
  page.on('pageerror',e=>errors.push(e.message));
  await context.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const url=new URL(route.request().url());if(url.origin!=='http://127.0.0.1:8996')throw new Error('External request '+url.origin);
   if(url.pathname.startsWith('/intake/brand-logos/')){const name=path.basename(url.pathname);return route.fulfill({contentType:name.endsWith('.json')?'application/json':'image/png',body:await fs.readFile(path.join(__dirname,'../../app/static/brand-logos',name))});}
   if(url.pathname==='/intake/catalog')return route.fulfill({json:{items:[{name:'Banco Nación',category:'Bancos',aliases:['BNA']},{name:'Banco Macro',category:'Bancos',aliases:[]}]}});
   if(url.pathname==='/intake/drafts')return route.fulfill({json:{exists:false}});
   if(url.pathname==='/intake/renewal'&&route.request().method()==='GET')return route.fulfill({json:{baseline:currentBaseline}});
   if(url.pathname==='/intake/renewal/preview'){
    const p=route.request().postDataJSON();previews.push(p);const changes=[];
    if(p.participants[0]?.email!==base.participants[0].email)changes.push({section:'recipient_data',label:'email',before:base.participants[0].email,after:p.participants[0]?.email,scope:true});
    if(p.participants.length>1)changes.push({section:'recipient_count',label:'Agregar',before:null,after:p.participants[1],scope:true});
    if(!p.shared_mailboxes.length)changes.push({section:'recipient_count',label:'Dar de baja',before:base.shared_mailboxes[0],after:null,scope:true});
    return route.fulfill({json:{document:p,changes,period:{before:{allowed_start_date:base.allowed_start_date,allowed_end_date:base.allowed_end_date},after:{allowed_start_date:p.allowed_start_date,allowed_end_date:p.allowed_end_date}}}});
   }
   if(url.pathname==='/intake/renewal'&&route.request().method()==='POST'){submitted.push(route.request().postDataJSON());return route.fulfill({json:{submission_id:'synthetic-renewal',receipt_pdf_base64:'c3ludGhldGlj'}});}
   if(url.pathname.endsWith('intake-complete.html'))return route.fulfill({contentType:'text/html',body:'<p>Renovación recibida</p>'});
   const name=path.basename(url.pathname);if(!['intake.html','intake.css','intake.js','intake-sites.js','intake-renewal.js','renewal-diff.js','intake-terms.html'].includes(name))throw new Error('Unexpected '+name);
   return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',name))});
  });
  async function open(){await page.goto('http://127.0.0.1:8996/intake/intake.html#renewal=synthetic-private-capability');await page.locator('#intake-form[data-renewal-ready=true]').waitFor();}
  async function newPeriodAndConsent(){const day=await page.locator('#allowed-start-date').getAttribute('min');await page.locator('#allowed-start-date').fill(day);await page.locator('#allowed-end-date').fill(day);const popup=context.waitForEvent('page');await page.locator('#detailed-information-link').click();await (await popup).close();await page.locator('[name=participants_informed]').check();await page.locator('[name=authorization_confirmed]').check();}
  async function same(){for(const key of ['organization','addresses','authority','systems','recipient_data','recipient_count','purpose'])await page.locator(`[name=confirm_${key}][value=same]`).check();}
  await open();assert.equal(await page.locator('.renewal-editor:visible').count(),0);assert.equal(await page.locator('#allowed-start-date').inputValue(),'');assert.equal(await page.locator('[name=authorization_confirmed]').isChecked(),false);
  assert.match(await page.locator('.renewal-roster').innerText(),/eva@example.org/);assert.match(await page.locator('.renewal-roster').innerText(),/mesa@example.org/);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.screenshot({path:path.join(output,`${width}-precarga.png`),fullPage:true});
  await page.locator('.document-heading').screenshot({path:path.join(output,`${width}-introduccion.png`)});
  await page.locator('.form-section').nth(0).screenshot({path:path.join(output,`${width}-organizacion.png`)});
  await page.locator('.form-section').nth(1).screenshot({path:path.join(output,`${width}-direcciones.png`)});
  await page.locator('.renewal-systems').scrollIntoViewIfNeeded();await page.waitForFunction(()=>document.querySelectorAll('.renewal-systems img').length===10&&[...document.querySelectorAll('.renewal-systems img')].every(i=>i.complete&&i.naturalWidth>0));
  assert.equal(await page.locator('.renewal-systems p').count(),0);await page.locator('.form-section').nth(3).screenshot({path:path.join(output,`${width}-marcas.png`)});await page.locator('.form-section').nth(4).screenshot({path:path.join(output,`${width}-destinatarios.png`)});
  await same();await newPeriodAndConsent();await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});
  assert.match(await page.locator('.renewal-diff').innerText(),/Renovación sin cambios/i);assert.equal(await page.locator('#final-submit').isDisabled(),true);assert.equal(await page.locator('#final-signature-confirmation').isChecked(),false);
  assert.equal(previews[0].participants[0].participant_id,base.participants[0].participant_id);
  assert.deepEqual(previews[0].systems,base.systems);
  await page.locator('#final-signature-confirmation').check();await page.locator('#edit-authorization').click();await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});assert.equal(await page.locator('#final-submit').isDisabled(),true);
  await page.locator('#final-signature-confirmation').check();await page.locator('#final-submit').click();await page.waitForURL('**/intake-complete.html');assert.equal(submitted[0].final_signature_confirmation,true);
  await open();await same();await page.locator('[name=confirm_recipient_data][value=update]').check();await page.locator('#participants [data-field=email]').fill('eva@example.com');
  assert.equal(await page.locator('#add-participant').isVisible(),false);
  await page.locator('[name=confirm_recipient_count][value=update]').check();await page.locator('[data-renewal-add=individual]').click();
  const added=page.locator('#renewal-new-participants .participant-card').last();for(const [key,value] of Object.entries({first_name:'Luz',last_name:'Ejemplo',email:'luz@example.net',area:'Soporte',role:'Analista',age:'26-35'})){const field=added.locator(`[data-field=${key}]`);if(key==='age')await field.selectOption(value);else await field.fill(value);}
  await page.locator('[data-renewal-remove="'+base.shared_mailboxes[0].participant_id+'"]').click();assert.match(await page.locator('[data-renewal-membership-status]').innerText(),/1 baja/);await newPeriodAndConsent();assert.match(await page.locator('[data-renewal-membership-status]').innerText(),/1 baja/);
  await page.locator('.form-section').nth(4).screenshot({path:path.join(output,`${width}-destinatarios-edicion.png`)});
  await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});
  assert.match(await page.locator('.renewal-diff').innerText(),/eva@example.org.*eva@example.com/s);assert.match(await page.locator('.renewal-diff').innerText(),/Dar de baja/);
  const changed=previews.at(-1);assert.equal(changed.participants[0].participant_id,base.participants[0].participant_id);assert.equal(changed.participants[1].participant_id,null);assert.equal(changed.shared_mailboxes.length,0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.screenshot({path:path.join(output,`${width}-revision-diff.png`),fullPage:true});await page.locator('.renewal-diff').screenshot({path:path.join(output,`${width}-diff-detalle.png`)});
  await page.reload();await page.locator('#intake-form[data-renewal-ready=true]').waitFor();await same();await page.locator('[name=confirm_recipient_count][value=update]').check();assert.equal(await page.locator('.renewal-recipient-step').first().locator('.renewal-editor').isVisible(),false);
  const sharedRemoval=page.locator('[data-renewal-remove="'+base.shared_mailboxes[0].participant_id+'"]');await sharedRemoval.click();assert.match(await sharedRemoval.innerText(),/Restablecer/);await sharedRemoval.click();assert.match(await sharedRemoval.innerText(),/Dar de baja/);await sharedRemoval.click();
  await page.locator('.renewal-recipient-step').last().screenshot({path:path.join(output,`${width}-solo-altas-bajas.png`)});
  await newPeriodAndConsent();await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});assert.equal(previews.at(-1).participants[0].email,base.participants[0].email);assert.equal(previews.at(-1).shared_mailboxes.length,0);assert.equal(previews.at(-1).recipient_mode,'individual');assert.equal(previews.at(-1).confirmations.recipient_data,'same');
  await page.reload();await page.locator('#intake-form[data-renewal-ready=true]').waitFor();await same();await page.locator('[name=confirm_recipient_count][value=update]').check();await page.locator('[data-renewal-add=individual]').click();await page.locator('[name=confirm_recipient_count][value=same]').check();await newPeriodAndConsent();await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});assert.equal(previews.at(-1).participants.length,base.participants.length);assert.equal(previews.at(-1).shared_mailboxes.length,base.shared_mailboxes.length);
  for(const setup of ['external_service','corporate_domain','mixed']){
   currentBaseline=structuredClone(base);currentBaseline.email_setup_type=setup;currentBaseline.organization_domains=setup==='external_service'?[]:['empresa.example.org'];currentBaseline.participants[0].email=setup==='external_service'?'eva@gmail.com':'eva@empresa.example.org';currentBaseline.shared_mailboxes[0].email=setup==='corporate_domain'?'mesa@empresa.example.org':'mesa@outlook.com';
   await page.reload();await page.locator('#intake-form[data-renewal-ready=true]').waitFor();const info=page.locator('.form-section:has(.email-setup-fieldset)').locator('.renewal-information');assert.match(await info.innerText(),setup==='external_service'?/@gmail.com/:/@empresa.example.org/);if(setup!=='corporate_domain')assert.match(await info.innerText(),/@outlook.com/);
   const accounts=info.locator('.renewal-domain-accounts > li');assert.equal(await accounts.count(),2);assert.equal(await accounts.filter({hasText:currentBaseline.participants[0].email}).innerText(),currentBaseline.participants[0].email+'\nCuenta personal');assert.equal(await accounts.filter({hasText:currentBaseline.shared_mailboxes[0].email}).innerText(),currentBaseline.shared_mailboxes[0].email+'\nCuenta compartida');assert.equal(await info.locator('.renewal-domain-accounts').count(),setup==='corporate_domain'?1:2);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);await page.locator('.form-section').nth(1).screenshot({path:path.join(output,`${width}-direcciones-${setup}.png`)});
  }
  await fs.writeFile(path.join(output,`${width}-payloads.json`),JSON.stringify(previews));
  await page.goto('http://127.0.0.1:8996/intake/intake.html');await page.reload();await page.locator('#intake-form').waitFor();
  await page.locator('[name=organization_name]').fill(base.organization_name);await page.locator('#sector').selectOption('Educación');await page.locator('#country').selectOption('Argentina');await page.locator('#province').selectOption('Mendoza');await page.locator('#department').selectOption('Capital');await page.locator('#locality').fill('Ciudad de Mendoza');
  for(const name of ['contact_name','contact_role','contact_email'])await page.locator('[name='+name+']').fill(base[name]);
  await page.locator('[name=email_setup_type][value=external_service]').check();await page.locator('[name=recipient_mode][value=individual]').check();await page.locator('.system-option[value="Banco Nación"]').check();
  await page.locator('#selected-systems .brand-mark img').waitFor();await page.waitForFunction(()=>[...document.querySelectorAll('#selected-systems img')].every(i=>i.complete&&i.naturalWidth>0));await page.locator('.catalog-panel').screenshot({path:path.join(output,`${width}-inscripcion-marcas.png`)});
  for(const [name,value] of Object.entries({first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',area:'Soporte',role:'Analista',age:'26-35'})){const field=page.locator('#participants [data-field='+name+']');if(name==='age')await field.selectOption(value);else await field.fill(value);}
  await newPeriodAndConsent();await page.locator('button[type=submit]').click();await page.locator('#review-screen').waitFor({state:'visible'});assert.match(await page.locator('.document-brand').innerText(),/Banco Nación/);assert.equal(await page.locator('.document-brand img').count(),1);
  assert.deepEqual(errors,[]);checks.push(`${width}: read-only prefill; seven explicit decisions; fresh dates, consent and signature; unchanged instrument; edit existing email; add recipient; deactivate mailbox; highlighted scope diff; three explained email modes with actual domains; no overflow`);await context.close();
 }
 const operator=await browser.newPage({viewport:{width:1440,height:950}});await operator.route('http://127.0.0.1:8996/operator/',r=>r.fulfill({contentType:'text/html',body:'<h1 id="navigation-title"></h1><main id="fixture"></main>'}));await operator.goto('http://127.0.0.1:8996/operator/');
 await operator.addScriptTag({path:path.join(__dirname,'../../app/static/renewal-diff.js')});await operator.addScriptTag({path:path.join(__dirname,'../../app/static/operator-flow.js')});
 const operatorResult=await operator.evaluate(async p=>{
  const calls=[],r={id:'synthetic',state:'pending',version:1,payload:{...p,_renewal:{label:'Renovación con cambios',scope_changed:true,changes:[{section:'recipient_data',label:'email',before:'eva@example.org',after:'eva@example.com',scope:true}]}},decisions:[]};
  const flow=createOperatorFlow({api:async(url,options)=>{calls.push({url,options});return url.endsWith('/review')?{state:'linked'}:url.includes('?')?{items:[{id:'synthetic',name:p.organization_name,state:'pending',renewal_label:'Renovación sin cambios',created_at:new Date().toISOString()}]}:r;},context:()=>({user:{role:'platform_admin'}}),escapeHtml:v=>String(v??'').replace(/</g,'&lt;').replace(/>/g,'&gt;'),ask:async()=>'',onSaved:async()=>{}});
  const host=document.querySelector('#fixture');await flow.request(host,'synthetic');const diff=host.querySelector('.renewal-diff').textContent,approve=host.querySelector('[data-action=approved]');const action=approve.textContent;await approve.onclick();await flow.inbox(host);return {diff,action,request:calls.find(c=>c.url.endsWith('/review')),inbox:host.textContent};
 },base);
 assert.match(operatorResult.diff,/eva@example.org.*eva@example.com/s);assert.match(operatorResult.action,/cambios de alcance/);assert.match(operatorResult.inbox,/Renovación sin cambios/);assert.equal(JSON.parse(operatorResult.request.options.body).action,'approved');checks.push('Operator: renewal inbox label, highlighted scope diff and one explicit approval command');await operator.close();
 }finally{await browser.close();}
 console.log(JSON.stringify({status:'PASS',synthetic:true,checks}));await fs.writeFile(path.join(output,'results.json'),JSON.stringify({status:'PASS',checks},null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
