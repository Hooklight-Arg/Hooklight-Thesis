/* Synthetic UI failures/recovery. Real database and SMTP live in validate_intake_drafts.py. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 const code='a'.repeat(32)+'.'+'b'.repeat(43),prefix='hooklight_intake_draft_v1:',referenceKey='hooklight_intake_draft_reference_v1';
 const snapshot={version:1,fields:{organization_name:'Cooperativa Recuperada',contact_name:'Ana Ejemplo',contact_email:'ana@example.org',
   organization_country:'Argentina',organization_province:'Mendoza',organization_department:'Capital',organization_sector:'Educación',
   email_setup_type:'external_service',recipient_mode:'individual',participant_source:'xlsx'},sector:'Educación',
   participants:[{first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',age:'26-35',area:'Soporte',role:'Analista',location:null}],
   importedParticipants:[{first_name:'Eva',last_name:'Ejemplo',email:'eva@example.org',age:'26-35',area:'Soporte',role:'Analista',location:null,source_row:6,source_file:'personas.xlsx'}],
   domains:[],mailboxes:[],customSystems:['Portal de ejemplo'],selectedBrands:[]};
 try {for(const width of [1440,390,320]){
  let saved={...snapshot},version=1,saveFails=false,resumeUnavailable=false,loads=0,deletions=0;const errors=[];
  const meta=()=>({exists:true,updated_at:'2026-10-19T02:00:00Z',expires_at:'2026-11-02T02:00:00Z',version});
  async function makeContext(){
   const context=await browser.newContext({viewport:{width,height:950}});
   await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());assert.equal(url.origin,'http://127.0.0.1:8997');
    if(url.pathname==='/intake/catalog')return route.fulfill({json:{items:[]}});
    if(url.pathname.endsWith('/brand-logos/manifest.json'))return route.fulfill({json:{}});
    if(url.pathname.startsWith('/intake/drafts')){
     const body=request.method()==='POST'?request.postDataJSON():null;
     if(url.pathname.endsWith('/resume')&&resumeUnavailable)return route.fulfill({status:503,json:{detail:'Servidor temporalmente no disponible.'}});
     if(url.pathname.endsWith('/resume'))return body.code===code&&saved
      ?route.fulfill({headers:{'set-cookie':`hooklight_intake_draft=${code}; Path=/intake; HttpOnly; SameSite=Strict`},json:meta()})
      :route.fulfill({status:404,json:{detail:'El borrador no está disponible: venció o el código es incorrecto.'}});
     if(url.pathname.endsWith('/recover'))return route.fulfill({json:{message:'Si hay un borrador vigente, enviaremos su enlace y código privados al correo del responsable.'}});
     if(request.method()==='POST'){
      if(saveFails)return route.fulfill({status:503,json:{detail:'No se confirmó el guardado. La copia anterior se conserva.'}});
      saved=body.snapshot;version++;
      return route.fulfill({headers:{'set-cookie':`hooklight_intake_draft=${code}; Path=/intake; HttpOnly; SameSite=Strict`},json:{...meta(),resume_code:code,email_state:'sent'}});
     }
     const authorized=(await request.headerValue('cookie')||'').includes('hooklight_intake_draft='+code);
     if(request.method()==='DELETE'){assert(authorized);deletions++;saved=null;return route.fulfill({json:{deleted:true},headers:{'set-cookie':'hooklight_intake_draft=; Path=/intake; Max-Age=0'}});}
     if(url.searchParams.has('load')){loads++;assert.equal(await request.headerValue('x-hooklight-draft-code'),code);}
     return route.fulfill({json:authorized&&saved?{...meta(),...(url.searchParams.has('load')?{snapshot:saved}:{})}:{exists:false}});
    }
    const name=url.pathname==='/intake/resume'?'intake-resume.html':url.pathname.endsWith('/')?'intake.html':path.basename(url.pathname);
    return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',name))});
   });
   return context;
  }
  const context=await makeContext(),page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8997/intake/');
  assert.equal(await page.locator('#draft-banner').isVisible(),false);assert.equal(await page.locator('#draft-list').count(),0);
  assert.equal(await page.locator('#draft-introduction').textContent(),'¿No tenés todos los datos a mano? Podés guardar y seguir después en cualquier momento.');
  assert.equal(await page.locator('.draft-recovery-link').getAttribute('href'),'/intake/resume');
  assert.equal(await page.locator('.draft-recovery-link').isVisible(),true);
  assert.equal(await page.locator('#draft-feedback').isVisible(),false);
  assert.equal(await page.locator('#draft-recovery-code').isVisible(),false);
  async function checkDock(target){
   await target.waitForFunction(()=>parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--draft-dock-height'))>0);
   const dock=await target.locator('#draft-controls').boundingBox(),button=await target.locator('#save-draft').boundingBox();
   const viewport=target.viewportSize();assert(dock.x>=-1&&dock.x+dock.width<=viewport.width+1);
   assert(Math.abs(dock.y+dock.height-viewport.height)<=1);assert(button.y>=0&&button.y+button.height<=viewport.height);
   for(const selector of ['.draft-recovery-link','.draft-dock-prompt']){
    const bounds=await target.locator(selector).boundingBox();assert(bounds.y>=0&&bounds.y+bounds.height<=viewport.height+1,selector+' outside viewport');
   }
   assert.equal(await target.locator('.draft-recovery-link').isVisible(),true);
   assert.equal(await target.locator('#draft-controls .draft-policy').count(),0);
   const prompt=await target.locator('.draft-dock-prompt').boundingBox(),link=await target.locator('.draft-recovery-link').boundingBox();
   assert(Math.abs(prompt.y+prompt.height/2-button.y-button.height/2)<2,'Prompt must share the button row');
   assert(Math.abs(link.y+link.height/2-button.y-button.height/2)<2,'Recovery link must share the button row');
   assert(dock.height<=60,'Save bar is too tall, including after saving');
  }
  await checkDock(page);await page.screenshot({path:path.join(output,`draft-bar-top-${width}.png`)});
  await page.evaluate(()=>scrollTo(0,document.documentElement.scrollHeight/2));await checkDock(page);
  await page.evaluate(()=>scrollTo(0,document.documentElement.scrollHeight));await checkDock(page);
  const reviewButton=await page.locator('#intake-form > button.primary').boundingBox(),dock=await page.locator('#draft-controls').boundingBox();
  assert(reviewButton.y+reviewButton.height<dock.y,'Dock covers the final review action');
  const policy=await page.locator('#intake-form > .draft-policy').boundingBox();assert(policy.y+policy.height<reviewButton.y);
  assert.equal((await page.locator('#save-draft').textContent()).trim(),'Guardar borrador');
  assert.equal(await page.locator('#save-draft svg[aria-hidden=true]').count(),1);
  assert.match(await page.locator('.consent-section .consent-withdrawal').textContent(),/Esta autorización puede retirarse antes de la fecha de inicio a través del canal de contacto informado/);
  assert.doesNotMatch(await page.locator('.consent-section').textContent(),/estadística|etaria/);
  assert.match(await page.locator('#participant-template').innerHTML(),/Rango de edad/);
  assert.doesNotMatch(await page.locator('#participant-template').innerHTML(),/Seleccione una banda|Se usa para análisis/);
  await page.screenshot({path:path.join(output,`draft-bar-bottom-${width}.png`)});
  await page.setViewportSize({width,height:640});await checkDock(page);
  await page.setViewportSize({width,height:950});await page.evaluate(()=>scrollTo(0,0));
  // Render a synthetic instrument without signing or submitting an authorization.
  await page.evaluate(s=>{
   renderAuthorizationDocument({...s.fields,contact_role:'Directora',organization_domains:[],participants:s.participants,shared_mailboxes:[],systems:[{name:'Portal de ejemplo'}],allowed_start_date:'2026-11-01',allowed_end_date:'2026-11-08'});
   document.querySelector('#review-screen').classList.remove('hidden');
  },snapshot);
  await page.evaluate(()=>document.querySelector('#intake-form').classList.add('hidden'));
  assert.equal(await page.locator('#draft-controls').isVisible(),false);
  await page.waitForFunction(()=>parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--draft-dock-height'))===0);
  assert.match(await page.locator('#authorization-document').textContent(),/Rango de edad/);
  assert.doesNotMatch(await page.locator('#authorization-document').textContent(),/estadística y agregada|etaria/);
  assert.equal(await page.locator('#authorization-document .consent-withdrawal').isVisible(),true);
  await page.locator('#final-submit').scrollIntoViewIfNeeded();
  const finalPolicy=await page.locator('.final-confirmation .draft-policy').boundingBox(),finalButton=await page.locator('#final-submit').boundingBox();
  assert(finalPolicy.y+finalPolicy.height<=finalButton.y);assert.equal(await page.locator('#final-submit').isDisabled(),true);
  await page.screenshot({path:path.join(output,`review-consent-${width}.png`)});
  await page.evaluate(()=>document.querySelector('#review-screen').classList.add('hidden'));
  await page.evaluate(()=>document.querySelector('#intake-form').classList.remove('hidden'));await checkDock(page);
  await page.evaluate(s=>{sessionStorage.setItem('hooklight_pending_form',JSON.stringify({...s,fields:{...s.fields,organization_name:'OTRA ORGANIZACIÓN'}}));sessionStorage.setItem('hooklight_pending_intake',JSON.stringify({participants:s.participants}));},snapshot);
  await page.goto('http://127.0.0.1:8997/intake/#draft='+code);
  await page.waitForSelector('#draft-banner:not([hidden])');assert.equal(new URL(page.url()).hash,'');
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('hooklight_pending_intake')),null);
  assert.equal(await page.locator('#review-screen').isVisible(),false);
  assert.equal(await page.locator('[name=organization_name]').inputValue(),'');
  await page.locator('#load-draft').click();
  await page.waitForFunction(()=>document.querySelector('[name=organization_name]').value==='Cooperativa Recuperada');
  assert.match(await page.locator('#csv-summary').textContent(),/1 persona/);
  assert.equal(await page.locator('[name=authorization_confirmed]').isChecked(),false);
  assert.equal(await page.locator('#final-signature-confirmation').isChecked(),false);
  const reference=await page.evaluate(key=>JSON.parse(localStorage.getItem(key)),referenceKey);
  assert.deepEqual(Object.keys(reference).sort(),['draft_id','saved_at','token']);assert.equal(reference.token,code);
  assert.doesNotMatch(JSON.stringify(reference),/eva@|ana@|Cooperativa|Ejemplo/);
  await page.locator('#draft-banner').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(output,`resume-banner-${width}.png`)});
  // A new browser can enter the emailed code, with no stored data or cookie.
  const second=await makeContext(),entry=await second.newPage();entry.on('pageerror',e=>errors.push(e.message));
  await entry.goto('http://127.0.0.1:8997/intake/resume');
  await entry.locator('#resume-code').fill('c'+code.slice(1));await entry.locator('#resume-form button').click();
  await entry.waitForFunction(()=>document.querySelector('#recovery-status').textContent.includes('no está disponible'));
  assert.match(await entry.locator('#recovery-status').textContent(),/no está disponible/);
  await entry.locator('#resume-code').fill(code);await entry.locator('#resume-form button').click();
  await entry.waitForURL('http://127.0.0.1:8997/intake/');await entry.waitForSelector('#draft-banner:not([hidden])');
  page.once('dialog',d=>d.accept());await page.locator('#delete-draft').click();await page.waitForSelector('#draft-banner[hidden]',{state:'attached'});
  assert.equal(await page.locator('[name=organization_name]').inputValue(),'Cooperativa Recuperada');
  // Expired/invalid emailed links have an inline error at the top, no empty resume selector.
  await entry.goto('http://127.0.0.1:8997/intake/#draft='+code);await entry.waitForSelector('#draft-link-error:not([hidden])');
  assert.equal(await entry.locator('#draft-banner').isVisible(),false);assert.equal(new URL(entry.url()).hash,'');
  await entry.screenshot({path:path.join(output,`expired-link-${width}.png`)});
  // Migrate an actual old browser snapshot; failure preserves it, success removes only that copy.
  const legacy=await makeContext(),old=await legacy.newPage();old.on('pageerror',e=>errors.push(e.message));
  await old.goto('http://127.0.0.1:8997/intake/');
  await old.evaluate(({key,s})=>localStorage.setItem(key,JSON.stringify(s)),{key:prefix+'example',s:snapshot});
  await old.reload();await old.waitForSelector('#legacy-draft-banner:not([hidden])');saveFails=true;
  old.once('dialog',d=>d.accept());await old.locator('#migrate-draft').click();
  await old.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('No se confirmó'));
  assert.equal(await old.evaluate(key=>Boolean(localStorage.getItem(key)),prefix+'example'),true);
  assert.equal(await old.locator('[name=organization_name]').inputValue(),'Cooperativa Recuperada');
  saveFails=false;old.once('dialog',d=>d.accept());await old.locator('#migrate-draft').click();
  await old.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('Borrador guardado'));
  assert.equal(await old.evaluate(key=>localStorage.getItem(key),prefix+'example'),null);
  assert.equal(await old.locator('#legacy-draft-banner').isVisible(),false);
  assert.equal(await old.locator('#draft-banner').isVisible(),true);
  // Same browser, even without cookies: verify metadata first, load on a click.
  const beforeLoads=loads,beforeDeletes=deletions;await legacy.clearCookies();await old.reload();
  await old.waitForSelector('#draft-banner:not([hidden])');
  assert.match(await old.locator('#draft-banner-text').textContent(),/Detectamos un borrador guardado el .*¿Retomar o empezar de nuevo\?/);
  assert.equal(await old.locator('[name=organization_name]').inputValue(),'');assert.equal(loads,beforeLoads);
  await old.locator('#draft-banner').scrollIntoViewIfNeeded();await old.screenshot({path:path.join(output,`browser-detection-${width}.png`)});
  await old.locator('#load-draft').click();
  await old.waitForFunction(()=>document.querySelector('[name=organization_name]').value==='Cooperativa Recuperada');
  assert.equal(loads,beforeLoads+1);
  await old.locator('#new-draft').click();
  assert.equal(await old.locator('[name=organization_name]').inputValue(),'');assert.equal(deletions,beforeDeletes);assert(saved);
  assert.equal(await old.evaluate(key=>localStorage.getItem(key),referenceKey),null);
  await old.reload();assert.equal(await old.locator('#draft-banner').isVisible(),false);
  // The backup link still restores the draft that starting over did not delete.
  await old.goto('http://127.0.0.1:8997/intake/#draft='+code);await old.waitForSelector('#draft-banner:not([hidden])');
  saved=null;await old.reload();await old.waitForFunction(key=>localStorage.getItem(key)===null,referenceKey);
  assert.equal(await old.locator('#draft-banner').isVisible(),false);assert.equal(await old.locator('[name=organization_name]').inputValue(),'');
  // Transient outages preserve the reference; malformed and forged references cannot load people.
  saved={...snapshot};const validReference={draft_id:code.slice(0,32),token:code,saved_at:meta().updated_at};
  await old.evaluate(({key,value})=>localStorage.setItem(key,JSON.stringify(value)),{key:referenceKey,value:validReference});
  resumeUnavailable=true;await old.reload();await old.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('temporalmente'));
  assert.equal(await old.evaluate(key=>Boolean(localStorage.getItem(key)),referenceKey),true);assert.equal(await old.locator('#draft-banner').isVisible(),false);
  resumeUnavailable=false;await old.reload();await old.waitForSelector('#draft-banner:not([hidden])');
  await old.evaluate(key=>localStorage.setItem(key,'{broken-json'),referenceKey);await old.reload();
  assert.equal(await old.locator('#draft-banner').isVisible(),false);assert.equal(await old.evaluate(key=>localStorage.getItem(key),referenceKey),null);
  const forged={...validReference,token:code.slice(0,33)+'z'.repeat(43)};
  await old.evaluate(({key,value})=>localStorage.setItem(key,JSON.stringify(value)),{key:referenceKey,value:forged});
  const forgedLoads=loads;await old.reload();await old.waitForFunction(key=>localStorage.getItem(key)===null,referenceKey);assert.equal(loads,forgedLoads);
  // Storage may throw on reads/writes; an explicit private link still works.
  const blocked=await makeContext();await blocked.addInitScript(()=>Object.defineProperty(window,'localStorage',{get(){throw new DOMException('Blocked','SecurityError');}}));
  const fallback=await blocked.newPage();fallback.on('pageerror',e=>errors.push(e.message));
  await fallback.goto('http://127.0.0.1:8997/intake/');assert.equal(await fallback.locator('#draft-banner').isVisible(),false);
  await fallback.goto('http://127.0.0.1:8997/intake/#draft='+code);await fallback.waitForSelector('#draft-banner:not([hidden])');
  await fallback.locator('#load-draft').click();await fallback.waitForFunction(()=>document.querySelector('[name=organization_name]').value==='Cooperativa Recuperada');
  await fallback.locator('#save-draft').click();await fallback.waitForFunction(()=>document.querySelector('#draft-status').textContent.includes('Borrador guardado'));
  assert.equal(await fallback.locator('#draft-recovery-code').isVisible(),true);await checkDock(fallback);
  assert.doesNotMatch(await fallback.locator('body').innerText(),/\b(?:Mailpit|LOCAL)\b/);
  await fallback.screenshot({path:path.join(output,`draft-bar-saved-${width}.png`)});
  await fallback.locator('#close-draft-feedback').click();assert.equal(await fallback.locator('#draft-feedback').isVisible(),false);
  assert.equal(await fallback.locator('#save-draft').isVisible(),true);await blocked.close();
  assert.equal(await old.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await old.locator('#save-draft').scrollIntoViewIfNeeded();await old.screenshot({path:path.join(output,`saved-code-${width}.png`)});
  assert.deepEqual(errors,[]);checks.push({width,emailed_link_private_cookie:true,stale_preview_cleared:true,code_entry_other_browser:true,invalid_link_inline:true,unsigned_restore:true,discard_preserves_form:true,legacy_failure_preserves_copy:true,legacy_success_migrates:true,browser_detection_metadata_only:true,reference_without_pii:true,start_over_preserves_backend:true,expired_reference_removed:true,outage_preserves_reference:true,forged_reference_rejected:true,blocked_storage_backup_works:true,dock_visible_top_middle_bottom:true,recovery_link_without_draft:true,final_action_not_obscured:true,confirmation_only_after_save:true,public_copy_without_environment_jargon:true,feedback_dismissible:true,short_viewport_supported:true,overflow:false});
  await context.close();await second.close();await legacy.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'checks.json'),JSON.stringify(checks,null,2));console.log(JSON.stringify(checks));
})().catch(e=>{console.error(e);process.exitCode=1;});
