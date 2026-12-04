const {serveTestAsset,toggleTestTheme}=require('../support/offline_assets.cjs');
/* Actual assets with an isolated API. No request reaches business services. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const staticRoot=path.resolve(__dirname,'../../app/static');
(async()=>{
 const output=path.resolve(process.argv[2]),browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];await fs.mkdir(output,{recursive:true});
 try{for(const width of [1440,1024,390,320]){
  const context=await browser.newContext({viewport:{width,height:1100}}),page=await context.newPage(),errors=[],unexpected=[],writes=[];
  const now=Date.now(),day=86400000,stamp=n=>new Date(now-n*day).toISOString(),future=n=>new Date(now+n*day).toISOString().slice(0,10);
  const orgs=Array.from({length:30},(_,i)=>({kind:'organization',id:`11111111-1111-4111-8111-${String(i).padStart(12,'0')}`,name:`Empresa ${String(i).padStart(2,'0')}`,organization_name:`Empresa ${String(i).padStart(2,'0')}`,state:'pending',industry:'Servicios',employee_count_estimate:42,metadata:{},classification:'unclassified',version:1,archived:false,created_at:stamp(i+1),waiting_since:stamp(i+1)}));orgs.forEach(o=>o.organization_id=o.id);
  const campaigns=['C1','C2','C3'].map((id,i)=>({kind:'campaign',id,campaign_id:id,name:['Accesos y trabajo seguro','Comunicaciones internas','Operaciones seguras'][i],organization_id:orgs[i].id,organization_name:orgs[i].name,state:'draft',metadata:{campaign_goal:'Concientización',difficulty:'media',is_active:false,execution_mode:'local_safe'}}));
  let user={email:'operator@example.test',role:'platform_admin',organization_id:null,organization_name:null},batchApproved=false,exception=true,scheduled=false,pendingFailure=false;
  const configuration={name:campaigns[0].name,difficulty:'media',start_date:new Date(now+day).toISOString(),end_date:new Date(now+20*day).toISOString(),campaign_goal:'Reconocer señales de phishing.',updated_at:stamp(0)};
  const getRows=()=>[...orgs,
   {kind:'request',id:'req-0',organization_id:orgs[0].id,organization_name:orgs[0].name,name:orgs[0].name,state:'correction_requested',waiting_since:stamp(5),review_deadline:new Date(now+day).toISOString(),metadata:{version:1,review_purpose:'authorization_renewal'}},
   {kind:'intake',id:'int-0',organization_id:orgs[0].id,organization_name:orgs[0].name,state:'pending',waiting_since:stamp(6),metadata:{review_purpose:'authorization_renewal'}},
   ...(!batchApproved?[1,2].map(n=>({kind:'revision',id:'rev-'+n,organization_id:orgs[0].id,organization_name:orgs[0].name,campaign_id:'C1',email_id:'email-'+n,waiting_since:stamp(4),metadata:{campaign_name:campaigns[0].name,approval:n===2?{decision:'correction_requested'}:null}})):[]),
   {...campaigns[0],reason:'campaign_schedule_review',waiting_since:stamp(5)},
   ...(!scheduled?[{...campaigns[1],reason:'campaign_schedule_review',waiting_since:stamp(2)}]:[]),
   {...campaigns[2],reason:'live_test_attention',state:'failed_or_uncertain',waiting_since:stamp(0)},
   {...campaigns[2],id:'healthy',campaign_id:'healthy',reason:'live_test_attention',state:'armed',waiting_since:stamp(0)}
  ];
  const emails=[1,2].map(n=>({kind:'email',id:'email-'+n,name:'Correo '+n,campaign_id:'C1',organization_id:orgs[0].id,organization_name:orgs[0].name,metadata:{revision_count:1,version:1,latest_revision_id:'rev-'+n}}));
  const sample={email_id:'email-1',name:'Aviso de acceso',revision_id:'rev-1',expected_version:1,revision_hash:'a'.repeat(64),artifacts:[{recipient:{address:'persona@empresa.example'},content:{subject:'Revisá tu acceso',html_body:'<p>Contenido de ejemplo para revisión.</p>'}}]};
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const req=route.request(),url=new URL(req.url()),p=url.pathname,json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
   if(['fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname))return route.fulfill({contentType:'text/css',body:''});
   if(url.origin!=='http://127.0.0.1:8998'){unexpected.push(url.href);return route.abort();}
   if(p.startsWith('/operator/')){const file=path.resolve(staticRoot,p==='/operator/'?'operator.html':p.slice(10));assert(file.startsWith(staticRoot+path.sep));return route.fulfill({body:await fs.readFile(file),contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html'});}
   if(p==='/favicon.ico')return route.fulfill({status:204});
   if(p==='/health/ready')return json({environment:'local',mode:'local_safe',email_transport:'mailpit'});
   if(p==='/v1/auth/capabilities')return json({environment:'local',local_login_enabled:true});
   if(['/v1/auth/local-login','/v1/auth/context/global'].includes(p)){user={...user,organization_id:null,organization_name:null};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/organization'){const org=orgs.find(o=>o.id===req.postDataJSON().organization_id);user={...user,organization_id:org.id,organization_name:org.name};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/organizations')return json({organizations:orgs.map(o=>({organization_id:o.id,organization_name:o.name,classification:'unclassified'})),total:30,alerts:[],selected_organization:null});
   if(p==='/v1/operator/notifications')return json({items:[],unread_count:0});
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:30,campaign:3},campaign_states:{active:0},updated_at:stamp(0)});
   if(p==='/v1/operator/resources/pending'){
    const rows=getRows(),offset=Number(url.searchParams.get('cursor')||0);if(pendingFailure&&offset)return json({detail:'Página intermedia fallida'},503);
    return json({items:rows.slice(offset,offset+7),total:rows.length,next_cursor:offset+7<rows.length?String(offset+7):null});
   }
   if(p==='/v1/operator/organization-directory')return json({items:orgs,total:30,matched_total:30,locations:[],industries:['Servicios'],provinces:[],can_manage:true,can_view_pending:true,limit:100,offset:0});
   if(p==='/v1/operator/resources/organizations')return json({items:orgs,total:30,next_cursor:null});
   if(p.startsWith('/v1/operator/resources/organizations/'))return json(orgs.find(o=>p.endsWith(o.id)));
   if(p.startsWith('/v1/operator/organizations/')&&p.endsWith('/review'))return json({state:'pending',version:1,history:[],industry:'Servicios',employee_count_estimate:42,sites:[{name:'Principal',country:'Argentina',province:'Mendoza',department:'Capital',locality:'Mendoza'}]});
   if(p.startsWith('/v1/operator/resources/campaigns/'))return json(campaigns.find(c=>p.endsWith(c.id)));
   if(p==='/v1/operator/resources/campaigns')return json({items:campaigns,total:3,next_cursor:null});
   if(p==='/v1/operator/resources/emails')return json({items:emails,total:2,next_cursor:null});
   if(p==='/v1/operator/resources/activity')return json({items:[],total:0,next_cursor:null});
   if(p==='/v1/operator/campaigns')return json({items:campaigns,has_more:false,total:3});
   if(p.endsWith('/settings')){if(req.method()==='PATCH'){writes.push({path:p,body:req.postDataJSON()});Object.assign(configuration,req.postDataJSON());}return json(configuration);}
   if(/\/emails\/email-[12]\/revisions$/.test(p)){const n=p.includes('/email-2/')?2:1;return json({items:[{revision_id:'rev-'+n,number:1,captured_at:stamp(0)}],has_more:false});}
   if(/\/revisions\/rev-[12]\/preview$/.test(p)){const n=p.includes('rev-2')?2:1;return json({email:{email_id:'email-'+n,name:'Correo '+n,campaign_id:'C1',version:1},revision:{revision_id:'rev-'+n,content_hash:'a'.repeat(64),document:{number:1,artifacts:[{artifact_id:'artifact-1',recipient:{address:'persona@empresa.example'},content:{subject:'Contenido para revisar',sender_name:'Soporte',sender_email:'soporte@simulacion.example',html_body:'<p>Revisión individual de ejemplo.</p>',landing_html:'<p>Contenido educativo de ejemplo.</p>'}}]}},latest_revision:{id:'rev-'+n,number:1},effective:{approval:null,usable:false},can_review:true,can_approve:true});}
   if(/\/emails\/email-[12]\/reviews$/.test(p))return json({items:[],has_more:false});
   if(p.endsWith('/batch-review/preview'))return json({eligible:batchApproved?[]:[sample],samples:batchApproved?[]:[sample],exceptions:exception?[{email_id:'email-2',name:'Confirmación de acceso',revision_id:'rev-2',reason:'Corrección pedida'}]:[],approved:batchApproved?[sample]:[],preview_hash:'b'.repeat(64)});
   if(p.endsWith('/batch-review')){assert.equal(req.method(),'POST');writes.push({path:p,body:req.postDataJSON()});batchApproved=true;return json({approved:1,needs_review:0});}
   if(p.endsWith('/execution-selection'))return json({selection:{selection_id:'selection-1',version:2,content_hash:'c'.repeat(64),document:{items:[]}},usable:p.includes('/C2/'),blockers:[],items:[]});
   if(p.endsWith('/schedule'))return json({authorized_window:{allowed_start_date:future(1),allowed_end_date:future(20)},requires_manifest:true,schedule:null,expected_version:1,usable:false,items:[]});
   if(p.endsWith('/schedule/preview'))return json({preview_hash:'d'.repeat(64),schedule:{items:[{email_id:'email-1',scheduled_at:new Date(now+3*day).toISOString()}]},items:[{email_id:'email-1',name:'Aviso de acceso'}]});
   if(p.endsWith('/schedule/confirm')){writes.push({path:p,body:req.postDataJSON()});assert.equal(req.postDataJSON().preview_hash,'d'.repeat(64));scheduled=true;return json({expected_version:2,schedule:{items:[]}});}
   if(p.endsWith('/execution'))return json({activation:null,items:[{state:'uncertain',updated_at:stamp(0)}],transport:'mailpit'});
   unexpected.push(p);return json({detail:'Unexpected fixture '+p},404);
  });
  const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');
  const go=async hash=>{await page.evaluate(hash=>{location.hash=hash;},hash);await page.waitForFunction(hash=>document.querySelector('#navigation-panel')?.dataset.route===hash,hash);await settled();};
  const count=async n=>assert.equal(await page.locator('.pending-results-count').textContent(),n+' resultados');
  const shot=async name=>{await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+width+' '+name);await page.screenshot({path:path.join(output,width+'-'+name+'.png'),fullPage:true});};
  await page.goto('http://127.0.0.1:8998/operator/#/review');await page.locator('#local-email').fill(user.email);await page.locator('#local-password').fill('Synthetic123!');await page.locator('#local-login-form button[type=submit]').click();await settled();await page.locator('[data-pending-search]').waitFor();
  await count(33);assert.equal(await page.locator('[data-pending-page-size]').inputValue(),'15');assert.equal(await page.locator('.pending-card').count(),15);assert.equal(await page.locator('[data-review-type]').count(),2);assert.equal(await page.locator('[data-review-sub]').count(),0);
  assert.equal(await page.locator('#navigation-title').textContent(),'Pendientes');assert.equal(await page.locator('#navigation-description').textContent(),'Todo lo que espera tu revisión. Lo más urgente, primero.');
  const pendingSearch=page.locator('[data-pending-search]');
  assert.equal(await pendingSearch.getAttribute('type'),'search');assert.equal(await pendingSearch.getAttribute('autocomplete'),'off');assert.equal(await pendingSearch.getAttribute('name'),'q');
  await pendingSearch.pressSequentially('Operaciones');await count(1);assert.deepEqual(await page.locator('.pending-card h3').allTextContents(),['Operaciones seguras']);
  await pendingSearch.fill('');await count(33);await pendingSearch.pressSequentially('Empresa 29');await count(1);assert.deepEqual(await page.locator('.pending-card h3').allTextContents(),['Empresa 29']);
  await pendingSearch.evaluate(input=>{input.value='';input.dispatchEvent(new Event('search',{bubbles:true}));});await count(33);
  await pendingSearch.pressSequentially('Empresa 00');await count(2);assert((await page.locator('.pending-card').allTextContents()).every(text=>text.includes('Empresa 00')));
  await page.reload();await settled();await page.locator('[data-pending-search]').waitFor();await count(2);assert.equal(await page.locator('[data-pending-search]').inputValue(),'Empresa 00');await page.locator('[data-pending-search]').fill('');await count(33);
  if(process.argv.includes('--search-only')){for(const theme of ['dark','light']){if(await page.locator('html').getAttribute('data-theme')!==theme)await toggleTestTheme(page);await page.locator('[data-pending-search]').fill('Accesos');await count(1);assert.deepEqual(await page.locator('.pending-card h3').allTextContents(),['Accesos y trabajo seguro']);await shot('search-'+theme);await page.locator('[data-pending-search]').fill('');await count(33);}assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.equal(writes.length,0);checks.push({width,result:'PASS',search_by_company_and_campaign:true,typed_each_character:true,native_search_clear:true,autocomplete:'off',real_business_writes:0});await context.close();continue;}
  await page.locator('[data-review-type=organizations]').click();await count(30);await page.locator('[data-review-sub=renewal]').click();await count(1);assert.equal(await page.locator('.pending-correction').count(),1);
  await page.locator('[data-review-type=campaigns]').click();await count(4);assert.deepEqual(await page.locator('[data-review-sub]').evaluateAll(ns=>ns.map(n=>n.dataset.reviewSub)),['new','renewal','plan','review','problem']);await page.locator('[data-review-sub=problem]').click();await count(2);
  await page.reload();await settled();await page.locator('[data-review-sub=problem][aria-pressed=true]').waitFor();await count(2);
  await go('#/review');await page.locator('[data-pending-correction]').check();await count(2);await page.locator('[data-pending-search]').fill('campana que no existe');await count(0);assert.equal(await page.locator('.navigation-empty').count(),1);await page.locator('[data-pending-search]').fill('');await page.locator('[data-pending-correction]').uncheck();await count(33);
  await page.locator('[data-review-next]').click();assert.equal(await page.locator('.pending-card').count(),15);await page.locator('[data-review-next]').click();assert.equal(await page.locator('.pending-card').count(),3);assert.equal(await page.locator('[data-review-next]').isDisabled(),true);await page.locator('[data-pending-search]').fill('Empresa 00');await count(2);assert.match(page.url(),/q=Empresa/);
  for(const theme of ['dark','light']){
   if(await page.locator('html').getAttribute('data-theme')!==theme)await toggleTestTheme(page);await go('#/review');await page.locator('[data-review-type=organizations]').click();await page.locator('[data-review-type=campaigns]').click();await shot('pending-'+theme);
   await go('#/campaigns/C1?tab=review&stage=config');await page.locator('[data-settings]').waitFor();assert.equal(await page.locator('[data-settings]').isVisible(),true);await shot('config-'+theme);
   await go('#/campaigns/C1?tab=review&stage=emails');await page.locator('.campaign-batch-sample iframe').waitFor();await page.frameLocator('.campaign-batch-sample iframe').getByText('Contenido de ejemplo para revisión.').waitFor();assert.equal(await page.locator('.campaign-batch-sample iframe').getAttribute('sandbox'),'');assert(await page.locator('[data-approve-batch]').isDisabled());await shot('emails-'+theme);
   await page.locator('.campaign-batch-exception a[href="#/emails/email-2"]').click();await page.locator('[data-individual-review] [data-review-decision=approved]').waitFor();assert.match(page.url(),/tab=review&stage=emails/);await page.frameLocator('[data-individual-review] [data-review-preview] iframe').first().getByText('Revisión individual de ejemplo.').waitFor();assert.equal(await page.locator('[data-individual-review] [data-review-decision]').count(),3);
   await go('#/campaigns/C2?tab=review&stage=schedule');await page.locator('[data-agenda-form]').waitFor();await shot('schedule-'+theme);
   await go('#/campaigns/C3?tab=review');assert.match(await page.locator('#navigation-results').innerText(),/Envío con problema/);assert.equal(await page.locator('[data-run]').count(),0);await shot('problem-'+theme);
  }
  exception=false;await go('#/campaigns/C1?tab=review&stage=emails');await page.locator('[data-batch-reviewed]').check();await page.locator('[data-approve-batch]').click();await settled();await page.waitForFunction(()=>document.querySelector('[data-batch-content]')?.textContent.includes('Aprobados: 1'));
  await go('#/review');await count(33); // approved emails still wait for programming
  await go('#/campaigns/C2?tab=review&stage=schedule');await page.locator('[data-agenda-form] button[type=submit]').click();await page.locator('[data-agenda-reviewed]').check();await page.locator('[data-approve-agenda]').click();await settled();await go('#/review');await count(32);
  await go('#/global');assert.equal(await page.locator('.home-shortcut[href="#/review"] .num').textContent(),'32');await page.waitForFunction(()=>document.querySelector('[data-nav-count=pending]')?.textContent==='32');
  pendingFailure=true;await go('#/review');assert.match(await page.locator('#navigation-title').textContent(),/No se pudo/);assert.equal(await page.locator('.pending-results-count').count(),0);assert.equal(await page.locator('.pending-list').count(),0);
  assert.equal(writes.length,2);assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
  checks.push({width,result:'PASS',simulated_writes:writes.length,real_business_writes:0,all_pages_before_counts:true});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'evidence.json'),JSON.stringify({status:'PASS',checks},null,2));console.log(JSON.stringify({status:'PASS',widths:checks.map(c=>c.width)}));
})().catch(error=>{console.error(error);process.exitCode=1;});
