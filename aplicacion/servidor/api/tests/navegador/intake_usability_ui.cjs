const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Browser interaction with synthetic data; submission is intercepted, never sent. */
const {chromium}=require('playwright'), assert=require('node:assert/strict'), fs=require('node:fs/promises'), path=require('node:path');
(async()=>{
 const output=process.argv[2]; await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}), checks=[];
 try { for (const width of [1440,390]) {
  const context=await browser.newContext({viewport:{width,height:950}}), errors=[], submissions=[]; let serverDraft=null;
  const participant={first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',area:'Soporte',role:'Analista',age:'26-35',location:'Capital'};
  await context.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const url=new URL(route.request().url()); assert.equal(url.origin,'http://127.0.0.1:8995');
   if(url.pathname.startsWith('/intake/drafts')) {
    if(url.pathname.endsWith('/resume'))return route.fulfill({json:serverDraft?{...serverDraft}:{exists:false}});
    if(route.request().method()==='POST') {
      const body=route.request().postDataJSON();
      serverDraft={exists:true,updated_at:new Date().toISOString(),expires_at:new Date(Date.now()+14*86400000).toISOString(),version:(serverDraft?.version||0)+1,snapshot:body.snapshot};
      return route.fulfill({json:{...serverDraft,email_state:'sent',email_transport:'mailpit',resume_code:'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'}});
    }
    if(route.request().method()==='DELETE'){serverDraft=null;return route.fulfill({json:{deleted:true}});}
    return route.fulfill({json:serverDraft?{...serverDraft,...(url.searchParams.has('load')?{}:{snapshot:undefined})}:{exists:false}});
   }
   if(url.pathname==='/intake/catalog')return route.fulfill({json:{items:[]}});
   if(url.pathname.endsWith('/brand-logos/manifest.json'))return route.fulfill({json:{}});
   if(url.pathname==='/intake/participants/parse')return route.fulfill({json:{accepted:true,count:1,participants:[{...participant,source_row:6}]}});
   if(url.pathname==='/intake/submissions'){submissions.push(route.request().postDataJSON());return route.fulfill({status:503,json:{detail:'Prueba: no se registra autorización.'}});}
   const filename=url.pathname.endsWith('/')?'intake.html':path.basename(url.pathname);
   const types={'.html':'text/html','.js':'text/javascript','.css':'text/css'};
   return route.fulfill({body:await fs.readFile(path.join(__dirname,'../../app/static',filename)),contentType:types[path.extname(filename)]||'application/octet-stream'});
  });
  let page=await context.newPage(); page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8995/intake/');
  assert.equal(await page.locator('#intake-progress li').count(),7);
  assert.equal(await page.locator('.section-number').count(),0);
  assert.equal(await page.locator('#draft-banner').isVisible(),false);assert.equal(await page.locator('#draft-list').count(),0);
  assert.equal(await page.locator('#save-draft').evaluate(el=>Boolean(document.querySelector('button[type=submit]').compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING)),true);
  const usageHelp=page.locator('#recipient-mode-panel .field-help');assert.match(await usageHelp.textContent(),/cómo se utilizan/);
  assert.equal(await usageHelp.evaluate(el=>el.previousElementSibling.tagName),'LEGEND');
  assert.equal(await page.locator('.email-setup-fieldset').evaluate(el=>el.closest('section').querySelector('h2').textContent),'Destinatarios incluidos en la simulación');
  await page.locator('[name=organization_name]').fill('Cooperativa Ejemplo');
  await page.locator('#sector').selectOption('Educación'); await page.locator('#country').selectOption('Argentina');
  await page.locator('#province').selectOption('Mendoza'); await page.locator('#department').selectOption('Capital');
  await page.locator('#locality').fill('Ciudad de Mendoza');
  await page.locator('[name=contact_name]').fill('Ana Ejemplo');await page.locator('[name=contact_role]').fill('Directora');await page.locator('[name=contact_email]').fill('ana@example.org');
  await page.locator('#custom-system-name').fill('Portal Ejemplo'); await page.locator('#add-system').click();
  await page.locator('[name=email_setup_type][value=corporate_domain]').check();
  await page.locator('#organization-domains [data-field=domain]').first().fill('ejemplo.org');assert.match(await page.locator('#recipient-origin-guidance').textContent(),/@ejemplo.org/);
  assert.doesNotMatch(await page.locator('#recipient-origin-guidance').textContent(),/Gmail/);
  await page.locator('[name=email_setup_type][value=mixed]').check();assert.match(await page.locator('#recipient-origin-guidance').textContent(),/@ejemplo.org.*Gmail, Outlook/);
  await page.locator('[name=email_setup_type][value=external_service]').check();assert.match(await page.locator('#recipient-origin-guidance').textContent(),/Gmail, Outlook/);
  assert.doesNotMatch(await page.locator('#recipient-origin-guidance').textContent(),/@ejemplo.org/);
  await page.locator('[name=recipient_mode][value=individual]').check();
  const fillPerson=async(card)=>{for(const [key,value]of Object.entries(participant)){if(key==='location')continue;if(key==='age')await card.locator(`[data-field=${key}]`).selectOption(value);else await card.locator(`[data-field=${key}]`).fill(value);}};
  await fillPerson(page.locator('#participants .participant-card').first());
  const minimum=await page.locator('#allowed-start-date').getAttribute('min');
  await page.locator('#allowed-start-date').fill('2000-01-01'); assert.match(await page.locator('#period-error').textContent(),/dos días/);
  await page.locator('#allowed-start-date').fill(minimum); await page.locator('#allowed-end-date').fill('2000-01-01'); assert.match(await page.locator('#period-error').textContent(),/finalización/);
  await page.locator('#allowed-end-date').fill(minimum); assert.equal(await page.locator('#period-error').textContent(),'');
  await page.locator('#save-draft').click(); await page.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('Borrador guardado')); assert.match(await page.locator('#draft-status').textContent(),/guardado/);
  // Cancel changing methods: preserve manual data.
  page.once('dialog',dialog=>dialog.dismiss()); await page.locator('[name=participant_source][value=xlsx]').click();
  assert.equal(await page.locator('[name=participant_source][value=manual]').isChecked(),true);
  assert.equal(await page.locator('[data-field=email]').first().inputValue(),'eva@example.org');
  // Reject an overlapping second file, preserving the first load for correction.
  page.once('dialog',dialog=>dialog.accept());await page.locator('[name=participant_source][value=xlsx]').check();
  const upload={name:'personas.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:Buffer.from('synthetic')};
  await page.locator('#xlsx-file').setInputFiles(upload);await page.waitForFunction(()=>document.querySelector('#csv-summary').textContent.includes('1 persona(s)'));
  await page.locator('#xlsx-file').setInputFiles({...upload,name:'segunda.xlsx'});await page.waitForFunction(()=>document.querySelector('#csv-summary').textContent.includes('repetido'));
  const importError=await page.locator('#csv-summary').textContent();
  assert.match(importError,/eva@example.org/);assert.match(importError,/fila 6 de «personas.xlsx»/);assert.match(importError,/fila 6 de «segunda.xlsx»/);assert.match(importError,/Se conserva la carga anterior/);
  assert.equal(await page.evaluate(()=>importedParticipants.length),1);
  await page.locator('#save-draft').click();await page.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('Borrador guardado'));
  assert.equal(await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('hooklight_intake_draft')&&k!=='hooklight_intake_draft_reference_v1').length),0);
  await page.close();page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));await page.goto('http://127.0.0.1:8995/intake/');
  await page.waitForSelector('#draft-banner:not([hidden])');await page.locator('#load-draft').click();await page.waitForFunction(()=>document.querySelector('[name=organization_name]').value==='Cooperativa Ejemplo');
  assert.equal(await page.locator('[name=organization_name]').inputValue(),'Cooperativa Ejemplo');
  assert.match(await page.locator('#csv-summary').textContent(),/1 persona/);assert.equal(await page.locator('[name=participant_source][value=xlsx]').isChecked(),true);
  assert.equal(await page.locator('[name=authorization_confirmed]').isChecked(),false);
  assert.equal(await page.locator('#allowed-start-date').inputValue(),minimum);
  assert.match(await page.locator('#selected-systems').textContent(),/Portal Ejemplo/);
  // Block a repeated manual entry, even when the repeated ficha is incomplete.
  page.once('dialog',dialog=>dialog.accept());await page.locator('[name=participant_source][value=manual]').check();
  await fillPerson(page.locator('#participants .participant-card').first());await page.locator('#add-participant').click();await page.locator('#participants .participant-card').last().locator('[data-field=email]').fill('EVA@example.org');
  const popupPromise=page.waitForEvent('popup');await page.locator('#detailed-information-link').click();await(await popupPromise).close();
  await page.locator('[name=participants_informed]').check();await page.locator('[name=authorization_confirmed]').check();await page.locator('button[type=submit]').click();
  assert.equal(await page.locator('#review-screen').isVisible(),false);
  const duplicateError=await page.locator('#participants-error').textContent();
  assert.match(duplicateError,/eva@example.org/);assert.match(duplicateError,/persona 1; persona 2/);
  assert.equal(await page.locator('#participants .participant-card').count(),2);assert.equal(await page.evaluate(()=>pendingPayload),null);
  // A preview from the previous discard policy cannot bypass a duplicate draft.
  await page.evaluate(()=>{localStorage.removeItem(DRAFT_REFERENCE_KEY);sessionStorage.setItem('hooklight_pending_form',JSON.stringify(captureDraft()));sessionStorage.setItem('hooklight_pending_intake',JSON.stringify({participants:[manualParticipants()[0]]}));});
  await page.reload();assert.equal(await page.locator('#review-screen').isVisible(),false);assert.match(await page.locator('#participants-error').textContent(),/persona 1; persona 2/);
  await fillPerson(page.locator('#participants .participant-card').last());await page.locator('#participants .participant-card').last().locator('[data-field=email]').fill('luz@example.org');
  const secondPopup=page.waitForEvent('popup');await page.locator('#detailed-information-link').click();await(await secondPopup).close();
  await page.locator('[name=participants_informed]').check();await page.locator('[name=authorization_confirmed]').check();await page.locator('button[type=submit]').click();await page.waitForSelector('#review-screen:not(.hidden)');
  const payload=await page.evaluate(()=>pendingPayload);assert.equal(payload.participants.length,2);assert.equal(payload.participants[0].age,'26-35');
  assert.match(await page.locator('#authorization-document').textContent(),/Rango de edad/);assert.match(await page.locator('#authorization-document').textContent(),/Esta autorización puede retirarse/);
  assert.equal(await page.locator('#final-submit').isDisabled(),true);assert.equal(submissions.length,0);
  // Reload pending preview then edit: restore form, not a blank form.
  await page.reload();await page.waitForSelector('#review-screen:not(.hidden)'); await page.locator('#edit-authorization').click();
  assert.equal(await page.locator('#participants .participant-card').count(),2);assert.equal(await page.locator('[data-field=age]').first().inputValue(),'26-35');
  assert.equal(await page.locator('[name=authorization_confirmed]').isChecked(),false);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await page.locator('#intake-progress a').nth(3).click();await page.waitForFunction(()=>document.querySelector('#step-status').textContent==='Paso 4 de 7');await page.screenshot({path:path.join(output,`intake-${width}.png`)});await page.locator('#save-draft').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(output,`save-draft-${width}.png`)});
  assert.deepEqual(errors,[]);checks.push({width,server_draft_restored:true,no_new_localstorage_draft:true,origin_help_adjacent_and_dynamic:true,save_at_bottom:true,overlapping_file_rejected:true,duplicates_blocked_with_positions:true,roster_preserved:true,stale_preview_blocked:true,method_cancel_preserves:true,period_inline:true,unsigned:true,overflow:false});
  await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'checks.json'),JSON.stringify(checks,null,2)); console.log(JSON.stringify(checks));
})().catch(error=>{console.error(error);process.exit(1);});
