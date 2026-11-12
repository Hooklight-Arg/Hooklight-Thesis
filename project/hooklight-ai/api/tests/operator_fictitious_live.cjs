/* Real installed API + Groq + Mailpit. Every business command is clicked in UI.
   JWT arrives over stdin, is never printed/saved, and does not change credentials. */
const {chromium}=require('playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const output=process.argv[2],origin='http://127.0.0.1:8010';
(async()=>{
 const token=require('node:fs').readFileSync(0,'utf8').trim();assert.ok(token);await fs.mkdir(output,{recursive:true});
 let state={cases:[]};try{state=JSON.parse(await fs.readFile(path.join(output,'state.json'),'utf8'));}catch(_){}
 const save=()=>fs.writeFile(path.join(output,'state.json'),JSON.stringify(state,null,2));
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{for(const width of [1440,390]){
  const index=width===1440?0:1,entry=state.cases[index]||{width};state.cases[index]=entry;
  if(entry.complete)continue;
  const context=await browser.newContext({viewport:{width,height:width===390?844:1000},timezoneId:'America/Argentina/Buenos_Aires',acceptDownloads:true});
  await context.addInitScript(t=>{if(location.origin==='http://127.0.0.1:8010')sessionStorage.setItem('hooklight_operator_token',t);},token);
  const external=[],errors=[];await context.route('**/*',route=>{const u=new URL(route.request().url());if(!['127.0.0.1','localhost'].includes(u.hostname)||!['8010','8025'].includes(u.port)){external.push(u.origin);return route.abort();}return route.continue();});
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  const shot=async label=>{assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'overflow '+label);await page.screenshot({path:path.join(output,width+'-'+label+'.png'),fullPage:true});};
  const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel')?.dataset.route===location.hash&&document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false',{},{timeout:60000});
  const go=async hash=>{await page.goto(origin+'/operator/'+hash);await settled();assert.equal(await page.locator('#app-view').isVisible(),true);};
  const json=async url=>{const t=await page.evaluate(()=>sessionStorage.getItem('hooklight_operator_token'));const r=await fetch(origin+url,{headers:{Authorization:'Bearer '+t}});assert.equal(r.status,200,await r.clone().text());return r.json();};
  const confirm=async value=>{await page.locator('#action-dialog').waitFor();await page.locator('#action-input').fill(value||'');await page.locator('#confirm-action').click();await page.locator('#action-dialog').waitFor({state:'hidden'});};
  if(index===0&&!state.failed_trial_stopped){
   let failed;try{failed=JSON.parse(await fs.readFile(path.join(output,'uncertain-trial.json'),'utf8'));}catch(_){}
   if(failed?.cases[0]?.campaign){await go('#/campaigns/'+failed.cases[0].campaign+'?tab=schedule');await page.locator('#deactivate-campaign').click();const response=page.waitForResponse(r=>r.url().endsWith('/deactivate'));await confirm('Buzón no disponible en primera validación. Conservar evidencia incierta sin reintento.');const r=await response;assert.equal(r.status(),200,await r.text());state.failed_trial_stopped=true;await save();}
  }
  if(index===0&&!state.request){
   await page.goto(origin+'/intake/');await page.locator('#intake-form').waitFor();assert.equal(await page.locator('#fictional-intake-notice').count(),0);
   const terms=context.waitForEvent('page');await page.locator('#detailed-information-link').click();const termsPage=await terms;await termsPage.close();
   await page.locator('[name=organization_name]').fill('Laboratorio ficticio Faro');await page.locator('#sector').selectOption({label:'Educación'});await page.locator('#country').selectOption({label:'Argentina'});await page.locator('#province').selectOption({label:'Mendoza'});await page.locator('#department').selectOption({label:'Capital'});
   await page.locator('[name=email_setup_type][value=corporate_domain]').check();await page.locator('#organization-domains [data-field=domain]').fill('faro.example.org');
   for(const [k,v]of Object.entries({contact_name:'Marina Ejemplo',contact_role:'Coordinación ficticia',contact_email:'marina@faro.example.org'}))await page.locator('[name='+k+']').fill(v);
   await page.locator('#custom-system-name').fill('Portal Faro ficticio');await page.locator('#add-system').click();await page.locator('[name=recipient_mode][value=mixed]').check();
   for(const [k,v]of Object.entries({first_name:'Eva',last_name:'Ejemplo',email:'eva@faro.example.org',area:'Administración',role:'Analista',age:'32',location:'Capital'}))await page.locator('#participants [data-field='+k+']').first().fill(v);
   for(const [k,v]of Object.entries({label:'Mesa ficticia',email:'mesa@faro.example.org',area:'Soporte',estimated_users:'8',location:'Capital'}))await page.locator('#shared-mailboxes [data-field='+k+']').first().fill(v);
   await page.locator('#shared-mailboxes [data-field=usage_scope]').selectOption('multiple_areas');
   const today=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'}),end=new Date(Date.now()+7*86400000).toLocaleDateString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'});
   await page.locator('#allowed-start-date').fill(today);await page.locator('#allowed-end-date').fill(end);await page.locator('[name=campaign_goal]').fill('Reconocer comunicaciones sospechosas de acceso al portal ficticio Faro.');await page.locator('[name=authorization_confirmed]').check();
   await shot('formulario');await page.locator('#intake-form button[type=submit]').click();await page.locator('#review-screen').waitFor();await shot('firma-ficticia');await page.locator('#final-signature-confirmation').check();
   const response=page.waitForResponse(r=>r.url().endsWith('/intake/submissions')&&r.request().method()==='POST');await page.locator('#final-submit').click();const r=await response;assert.equal(r.status(),200,await r.text());state.request=(await r.json()).submission_id;await save();
  }
  if(!state.organization){
   await go('#/intakes');await page.locator('a[href="#/requests/'+state.request+'"]').waitFor();await shot('solicitudes');await go('#/requests/'+state.request);await shot('revision-solicitud');
   if(await page.locator('[data-create-org]').count()===0){await page.locator('[data-action=approved]').click();await confirm('Ensayo ficticio revisado junto a sus sistemas.');await page.locator('[data-create-org]').waitFor();}
   await page.locator('[data-create-org]').click();await confirm('CREAR ORGANIZACIÓN FICTICIA');await page.locator('a[href*="?create=campaign"]').waitFor();state.organization=(await json('/v1/operator/requests/'+state.request)).organization_id;await save();await shot('solicitud-admitida');
  }
  if(!entry.campaign){
   await go('#/organizations/'+state.organization+'?create=campaign');await page.locator('#campaign-create-form').waitFor();await page.locator('#campaign-create-name').fill(index?'Segunda prueba ficticia Mailpit':'Ensayo validado ficticio Mailpit');
   const response=page.waitForResponse(r=>r.url().endsWith('/campaigns')&&r.request().method()==='POST');await page.locator('#campaign-create-submit').click();const r=await response;assert.equal(r.status(),201,await r.text());entry.campaign=(await r.json()).campaign.id;await save();
  }
  if(!entry.email){await go('#/campaigns/'+entry.campaign);await shot('campana');await page.locator('[data-create-email]').first().click();await page.locator('#resource-name').fill(index?'Documento ficticio para revisar':'Acceso al portal ficticio');assert.ok((await page.locator('#resource-scenario').inputValue()).includes('Faro'));
   const response=page.waitForResponse(r=>r.url().endsWith('/emails')&&r.request().method()==='POST');await page.locator('#resource-dialog button[type=submit]').click();const r=await response;assert.equal(r.status(),201,await r.text());entry.email=(await r.json()).email.email_id;await save();}
  const base=`/v1/operator/campaigns/${entry.campaign}/emails/${entry.email}`;
  if(!entry.revision){
   await go('#/emails/'+entry.email+'?tab=recipients');const current=await json(base+'/recipients');
   if(!current.recipient_set){assert.equal(await page.locator('#email-workspace input[name=participant]').count(),2);for(const c of await page.locator('#email-workspace input[name=participant]').all())await c.check();await shot('destinatarios');const response=page.waitForResponse(r=>r.url().endsWith('/recipients')&&r.request().method()==='PUT');await page.locator('#email-workspace button[type=submit]').click();assert.equal((await response).status(),200);}
   await go('#/emails/'+entry.email);const detail=await json('/v1/operator/resources/emails/'+entry.email+'?scope=global');
   if(!detail.metadata.latest_revision_id){const response=page.waitForResponse(r=>r.url().endsWith('/revisions/generate')&&r.request().method()==='POST',{timeout:120000});await page.locator('.flow-tools button').click();await confirm('Contexto ficticio aprobado; sin envíos externos.');const r=await response;assert.equal(r.status(),201,await r.text());entry.revision=(await r.json()).revision_id;await save();}else entry.revision=detail.metadata.latest_revision_id;
  }
  if(!entry.approved){await go('#/emails/'+entry.email);await page.locator('#email-workspace iframe').first().waitFor();await shot('contenido-groq');const data=await json(base+'/revisions/'+entry.revision);assert.equal(data.document.origin,'ai_provider');assert.equal(data.document.provider,'groq');entry.model=data.document.model;
   const detail=await json('/v1/operator/resources/emails/'+entry.email+'?scope=global');if(detail.metadata.approval?.decision!=='approved'){const response=page.waitForResponse(r=>r.url().endsWith('/review')&&r.request().method()==='POST');await page.locator('[data-review-decision=approved]').click();await confirm('Contenido ficticio inspeccionado.');assert.equal((await response).status(),200);}entry.approved=true;await save();}
  if(!entry.selected){await go('#/campaigns/'+entry.campaign);await page.locator('.flow-selection summary').click();await page.locator('.flow-selection input[type=checkbox]').check();await page.locator('[data-preview]').click();await page.locator('[data-confirm]').waitFor();await shot('seleccion');const response=page.waitForResponse(r=>r.url().endsWith('/execution-selection/select'));await page.locator('[data-confirm]').click();assert.equal((await response).status(),200);entry.selected=true;await save();}
  await go('#/campaigns/'+entry.campaign+'?tab=schedule');
  if(!entry.scheduled){assert.ok(await page.locator('#schedule-start').inputValue());assert.ok(await page.locator('#schedule-end').inputValue());assert.ok(await page.locator('#schedule-first-at').inputValue());await page.locator('[data-schedule-action=preview]').click();await page.locator('#schedule-summary table').waitFor();await shot('agenda-preview');const response=page.waitForResponse(r=>r.url().endsWith('/schedule/confirm'));await page.locator('[data-schedule-action=confirm]').click();const r=await response;assert.equal(r.status(),200,await r.text());entry.scheduled=true;await save();}
  if(!entry.activated){await page.locator('#activate-campaign').click();const response=page.waitForResponse(r=>r.url().endsWith('/activate'));await confirm('Ejecución ficticia completa autorizada sólo en Mailpit.');const r=await response;assert.equal(r.status(),200,await r.text());entry.activated=true;await save();}
  if(!entry.sent){const agenda=await json('/v1/operator/campaigns/'+entry.campaign+'/schedule');const due=Math.max(...agenda.schedule.items.map(i=>Date.parse(i.scheduled_at)))+1200;await shot('ejecucion-autorizada');console.log(JSON.stringify({width,stage:'waiting_for_real_due_time',seconds:Math.max(0,Math.ceil((due-Date.now())/1000))}));while(Date.now()<due)await page.waitForTimeout(Math.min(15000,due-Date.now()));
   const response=page.waitForResponse(r=>r.url().endsWith('/execution/run-mailpit'));await page.locator('[data-run]').click();await confirm('ENVIAR A MAILPIT');const r=await response;assert.equal(r.status(),200,await r.text());const result=await r.json();assert.equal(result.execution.items.filter(i=>i.state==='sent').length,2);entry.deliveries=result.execution.items.map(i=>i.delivery_id);entry.sent=true;await save();await shot('capturado-mailpit');}
  if(!entry.tracked){const messages=await (await fetch('http://127.0.0.1:8025/api/v1/messages')).json();let found=0;
   for(const m of messages.messages||[]){if(!(m.To||[]).some(a=>a.Address.endsWith('@faro.example.org')))continue;const full=await (await fetch('http://127.0.0.1:8025/api/v1/message/'+m.ID)).json();if(!entry.deliveries.some(id=>JSON.stringify(full).includes(id)))continue;const html=full.HTML||full.Text||'';const urls=[...html.matchAll(/http:\/\/127\.0\.0\.1:8010\/track\/local\/[0-9a-f-]+\/(?:open\.gif|click)\?[^\s"'<>]+/g)].map(x=>x[0].replaceAll('&amp;','&'));assert.ok(urls.some(u=>u.includes('/open.gif?'))&&urls.some(u=>u.includes('/click?')),'tracking links');
    for(const url of new Set(urls)){const r=await context.request.get(url);assert.equal(r.status(),200);}found++;}
   assert.equal(found,2);entry.tracked=true;await save();
  }
  await go('#/campaigns/'+entry.campaign+'?tab=monitoring');await shot('metricas');
  if(!entry.closed){const response=page.waitForResponse(r=>r.url().endsWith('/close-results'));await page.locator('#close-results').click();await confirm('Ensayo ficticio completado y conciliado en Mailpit.');const r=await response;assert.equal(r.status(),200,await r.text());entry.closed=true;await save();}
  const download=page.waitForEvent('download');await page.locator('#download-report').click();await(await download).saveAs(path.join(output,width+'-informe.pdf'));await shot('cierre');
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);entry.complete=true;await save();console.log(JSON.stringify({width,result:'PASS',real_groq:true,transport:'mailpit',external_emails:0}));await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'result.json'),JSON.stringify({result:'PASS',...state,real_backend:true,real_groq:true,real_mailpit:true,external_emails:0},null,2));
})().catch(e=>{console.error(e);process.exit(1);});
