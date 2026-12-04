const {serveTestAsset}=require('../support/offline_assets.cjs');
/* B13.2 full assets with synthetic, isolated HTTP data. No real domain writes. */
const {chromium}=require('playwright');const assert=require('node:assert/strict');const fs=require('node:fs/promises');const path=require('node:path');
const output=process.argv[2],A='11111111-1111-4111-8111-111111111111',B='22222222-2222-4222-8222-222222222222',EA='33333333-3333-4333-8333-333333333333',EB='33333333-3333-4333-8333-444444444444',R1='44444444-4444-4444-8444-444444444441',R2='44444444-4444-4444-8444-444444444442';
(async()=>{
 await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'});const checks=[];
 try{for(const width of (process.argv.includes('--home-only')?[1920,1440,390]:[1440,390])){
  const context=await browser.newContext({viewport:{width,height:width===390?844:1000}}),page=await context.newPage();
  let failOrganizationOnce=true;const organizationReceipts=new Map();let role='platform_admin',user={email:'fixture@example.test',role,organization_id:null},slowQuery=null,releaseSearch=null,corruptPreview=false;
  let homeQueue=null,homeActive=0,homeMore=false,delayPreview=false,releasePreview=null,activityMode='normal',releaseActivity=null;
  const homeOnly=process.argv.includes('--home-only');
  const requests=[],errors=[],external=[],decisions=[];let sequence=0;
  const orgs=[{kind:'organization',id:A,name:'AXION energy',created_at:'2026-01-01T12:00:00Z'},{kind:'organization',id:B,name:'Empresa B',created_at:'2026-01-02T12:00:00Z'}];
  const campaigns=[{kind:'campaign',id:'campaign-A',name:'Concientización Octubre',organization_id:A,state:'draft',metadata:{is_active:false,execution_mode:'local_safe'}},{kind:'campaign',id:'campaign-B',name:'Campaña B',organization_id:B,state:'draft',metadata:{is_active:false,execution_mode:'local_safe'}}];
  const emails=[{kind:'email',id:EA,name:'Recibo de sueldo',organization_id:A,campaign_id:'campaign-A',metadata:{version:1,revision_count:2,latest_revision_id:R2}},{kind:'email',id:EB,name:'Documento compartido',organization_id:A,campaign_id:'campaign-A',metadata:{version:1,revision_count:0,latest_revision_id:null}}];
  const revisions=[{kind:'revision',id:R1,name:'Versión 1',organization_id:A,campaign_id:'campaign-A',email_id:EA,metadata:{number:1}},{kind:'revision',id:R2,name:'Versión 2',organization_id:A,campaign_id:'campaign-A',email_id:EA,metadata:{number:2,email_name:'Recibo de sueldo'}}];
  const all=()=>[...orgs,...campaigns,...emails,...revisions].map(r=>({...r,organization_id:r.organization_id||r.id,organization_name:orgs.find(o=>o.id===(r.organization_id||r.id)).name,metadata:{...r.metadata,...(r.kind==='email'?{campaign_name:campaigns.find(c=>c.id===r.campaign_id).name}:{})}}));
  const email=()=>({...emails[0],email_id:EA}),revision=id=>({revision_id:id,content_hash:id===R1?'1'.repeat(64):'2'.repeat(64),generation_info:id===R2?{artifacts:{'fixture-artifact':{context_trace:{policy_version:'hooklight.contextual-generation.v2',local_context:{organization:'Empresa Demo',sector:'Educación',recipient_area:'Administración',recipient_role:'Analista',scenario_used:'Recibo disponible',declared_systems:[{name:'Portal autorizado'}]},simulated_identity:{basis:'Sistema autorizado del escenario'},provider_payload:{organization:{industry:'Educación'}},provider_payload_hash:'a'.repeat(64)}}}}:{},document:{number:id===R1?1:2,origin:'ai_provider',artifacts:[{artifact_id:'fixture-artifact',recipient:{address:'fixture@example.test'},content:{subject:'Asunto '+(id===R1?'anterior':'actual'),sender_name:'Hooklight',sender_email:'fixture@example.test',html_body:'<h1>Contenido '+(id===R1?'anterior':'actual')+'</h1><script>alert(1)</script><img src="https://external.invalid/pixel"><a href="https://external.invalid">Enlace</a>',landing_html:'<p>Página educativa</p>'}}]}});
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',message=>{if(message.type()==='error'&&!message.text().includes('net::ERR_FAILED'))errors.push(message.text());});
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const u=new URL(route.request().url()),p=u.pathname,method=route.request().method();const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
   // Keep visual fixtures offline; Google Fonts is explicitly requested by the UI.
   if(u.origin==='https://fonts.googleapis.com')return route.fulfill({contentType:'text/css',body:''});
   if(u.origin!=='http://127.0.0.1:8994'){external.push(u.origin);return route.abort();}
   if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){const f=p==='/operator/'?'operator.html':path.basename(p);return route.fulfill({contentType:f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',f))});}
   requests.push({p,method,q:Object.fromEntries(u.searchParams),authorization:route.request().headers().authorization,body:method==='POST'||method==='PATCH'?route.request().postDataJSON():null});
   if(p==='/health/ready')return json({mode:'local_safe'});if(p==='/v1/auth/capabilities')return json({local_login_enabled:true,environment:'local'});
   if(p==='/v1/auth/local-login'){user={...user,role,organization_id:role==='platform_admin'?null:A,organization_name:role==='platform_admin'?null:orgs[0].name};return json({access_token:'fixture-'+role,user});}
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/context/global'){if(role!=='platform_admin')return json({},403);user={...user,organization_id:null,organization_name:null};return json({access_token:'global-'+(++sequence),user});}
   if(p==='/v1/auth/organization'){const id=route.request().postDataJSON().organization_id;if(role!=='platform_admin'&&id!==A)return json({},403);user={...user,organization_id:id,organization_name:orgs.find(o=>o.id===id).name};return json({access_token:'org-'+(++sequence),user});}
   if(p==='/v1/auth/organizations')return json({organizations:orgs.map(o=>({organization_id:o.id,organization_name:o.name,classification:'unclassified',version:1,archived:false})),selected_organization:user.organization_id?{organization_id:user.organization_id,organization_name:user.organization_name,classification:'unclassified',version:1,archived:false}:null,total:orgs.length,limit:50,offset:0,alerts:[]});
   if(p==='/v1/operator/organization-directory/form-options')return json(JSON.parse(await fs.readFile(path.join(__dirname,'../../app/organization_form_options.json'),'utf8')));
   const quickCampaigns=p.match(/^\/v1\/operator\/organization-directory\/([^/]+)\/campaigns$/);if(quickCampaigns){const found=campaigns.filter(c=>c.organization_id===quickCampaigns[1]&&({preparation:['draft','approved','scheduled'],running:['running'],completed:['completed'],cancelled:['cancelled']}[u.searchParams.get('stage')]).includes(c.state));return json({items:found,total:found.length,has_more:false});}
   if(p==='/v1/operator/organization-directory'){const items=orgs.filter(o=>role==='platform_admin'||o.id===A).map(o=>({...o,industry:'Educación',province:'Mendoza',classification:'operational',campaigns:campaigns.filter(c=>c.organization_id===o.id).length,active_campaigns:0,running_campaigns:0,preparation_campaigns:campaigns.filter(c=>c.organization_id===o.id&&['draft','approved','scheduled'].includes(c.state)).length,completed_campaigns:0,cancelled_campaigns:0,campaign_status_counts:{draft:1}}));return json({items,total:items.length,matched_total:items.length,industries:['Educación'],provinces:['Mendoza'],can_manage:role==='platform_admin'});}
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:orgs.length,campaign:campaigns.length},campaign_states:{active:homeActive,preparation:campaigns.length,closed:0},updated_at:'2026-10-06T12:00:00Z'});
   if(homeOnly&&/^\/v1\/operator\/(requests|intakes)\/[^/]+(?:\/review)?$/.test(p)){
    const id=p.split('/')[4],item=homeQueue.find(r=>r.id===id);
    if(p.endsWith('/review')){assert.equal(method,'POST');const b=route.request().postDataJSON();if(p.includes('/requests/')){assert.equal(b.expected_version,2);assert.ok(b.idempotency_key);}else assert.match(route.request().headers().authorization,/Bearer org-/);homeQueue=homeQueue.filter(r=>r.id!==id);return json({state:b.action});}
    if(p.includes('/requests/'))return json({id,state:item.state,version:2,payload:{organization_name:'Solicitud sin organización',contact_name:'Persona sintética',contact_role:'Responsable',contact_email:'synthetic@example.org',organization_sector:'Educación',organization_department:'Capital',organization_province:'Mendoza',allowed_start_date:'2026-01-01',allowed_end_date:'2026-12-31',campaign_difficulty:'media',systems:[{name:'Portal',declared_usage:'Uso sintético'}],participants:[],shared_mailboxes:[]}});
    return json({intake:{id,operator_review_status:item.state,contact_name:'Persona sintética',contact_role:'Responsable',contact_email:'synthetic@example.org',authorized_scope:'Educación',allowed_start_date:'2026-01-01',allowed_end_date:'2026-12-31'},systems:[],recipient_counts:[]});
   }
   if(homeOnly&&p==='/v1/operator/live-tests/campaign-B/preview')return json({state:'failed_or_uncertain',blocking_reasons:['Resultado incierto: comprobar evidencia']});
   if(p==='/v1/operator/requests')return json({items:[],total:0,has_more:false});
   if(p==='/v1/operator/notifications')return json({items:[],unread_count:0,has_more:false});
   if(p.endsWith('/research')&&method==='GET')return json({brands:[],research:null});
   if(p.endsWith('/execution-selection'))return json({selection:null,items:[],usable:false});
   if(p==='/v1/operator/intakes')return json({items:[{id:'55555555-5555-4555-8555-555555555555',created_at:'2026-10-01T12:00:00Z',individual_count:1,shared_mailbox_count:0}]});
   if(p==='/v1/operator/intakes/55555555-5555-4555-8555-555555555555/recipients'){assert.equal(u.searchParams.get('include_individual_detail'),'false');return json({recipients:[{name:'Persona autorizada 1',recipient_type:'individual',email:null}]});}
   if(p==='/v1/operator/resources/pending'){
    if(homeOnly){assert.equal(u.searchParams.get('include_requests'),'true');const queue=(homeQueue||[{...all().find(r=>r.id===R2),waiting_since:'2026-10-01T12:00:00Z',reason:'editorial_review_pending'}]).filter(item=>!u.searchParams.has('kind')||item.kind===u.searchParams.get('kind'));return json({items:u.searchParams.has('cursor')?[]:queue,total:queue.length,next_cursor:homeMore&&!u.searchParams.has('cursor')?'next-age-page':null});}
    return json({items:u.searchParams.get('kind')==='intake'||u.searchParams.get('reason')==='live_test_attention'?[]:[{...all().find(r=>r.id===R2),waiting_since:'2026-10-01T12:00:00Z',reason:'editorial_review_pending'}],total:u.searchParams.get('kind')==='intake'||u.searchParams.get('reason')==='live_test_attention'?0:1,next_cursor:null});
   }
   if(p==='/v1/operator/resources/activity'){
    if(activityMode==='delayed')await new Promise(resolve=>releaseActivity=resolve);
    if(activityMode==='empty')return json({items:[]});
    if(activityMode==='invalid')return json({items:null});
    if(activityMode==='complete')return json({items:[
      {action:'replace_recipients',resource_type:'campaign_email',resource:all().find(r=>r.id===EA),event_context:{recipient_count:12}},
      {action:'approve_revision',resource_type:'campaign_email_revision',resource:all().find(r=>r.id===R2)},
      {action:'campaign_drafts_approved',resource_type:'campaign',resource:all().find(r=>r.id==='campaign-A'),event_context:{draft_count:3}},
      {action:'guard_disabled',resource_type:'guard_authorization',resource:null},
      {action:'system_approved',resource_type:'company_system',resource:null}
    ].map(item=>({kind:'activity',organization_name:'AXION energy',occurred_at:'2026-10-16T12:00:00Z',...item}))});
    if(activityMode==='lifecycle')return json({items:['organization_restore','organization_archive'].filter(action=>action!=='organization_archive'||u.searchParams.get('include_archived')==='true').map(action=>({kind:'activity',action,organization_name:'AXION energy',occurred_at:'2026-10-16T12:00:00Z',resource:all().find(r=>r.id===A)}))});
    if(activityMode==='real-actions')return json({items:['generate_revision','approve_revision','replace_recipients','confirm_schedule','request_correction'].map(action=>({kind:'activity',action,occurred_at:'2026-10-06T12:00:00Z',resource:all().find(r=>r.id===(['generate_revision','approve_revision','request_correction'].includes(action)?R2:action==='replace_recipients'?EA:'campaign-A'))}))});
    return json({items:(activityMode==='colors'?['create_email','rename_campaign','revision_reviewed']:['create_email']).map(action=>({kind:'activity',action,occurred_at:'2026-10-06T12:00:00Z',resource:all().find(r=>r.id===EA)}))});
   }
   if(p.startsWith('/v1/operator/resources/')){
    const [plural,id]=p.slice('/v1/operator/resources/'.length).split('/');const kind={organizations:'organization',campaigns:'campaign',emails:'email',revisions:'revision'}[plural];
    if(id){const r=all().find(r=>r.id===decodeURIComponent(id)&&r.kind===kind);return json(r||{detail:'No disponible'},r?200:404);}
    let items=all().filter(r=>!kind||r.kind===kind);for(const [param,field]of [['organization_id','organization_id'],['campaign_id','campaign_id'],['email_id','email_id']])if(u.searchParams.has(param))items=items.filter(r=>r[field]===u.searchParams.get(param));
    if(role!=='platform_admin')items=items.filter(r=>r.organization_id===A&&(!(role==='analyst')||['organization','campaign'].includes(r.kind)));
    const q=u.searchParams.get('search');if(q){if(q===slowQuery)await new Promise(resolve=>releaseSearch=resolve);items=items.filter(r=>(r.name+' '+r.organization_name+' '+(r.metadata?.campaign_name||'')).toLowerCase().includes(q.toLowerCase()));}
    return json({items,total:items.length,next_cursor:null});
   }
   if(/\/campaign-options$/.test(p))return json({authorizations:[{id:'55555555-5555-4555-8555-555555555555',authority_first_name:'Ana',authority_last_name:'Pérez',allowed_start_date:'2026-10-01',allowed_end_date:'2026-11-01',authorized_brand_names:'Portal'}]});
   if(method==='PATCH'){
    const b=route.request().postDataJSON(),kind=p.includes('/emails/')?'email':p.includes('/organizations/')?'organization':'campaign';const r=[...orgs,...campaigns,...emails].find(r=>r.kind===kind&&r.id===p.split('/').at(-1));assert.ok(r);r.name=b.name;if(kind==='email')r.metadata.version++;return json(kind==='email'?{email:{email_id:r.id},replayed:false}:{id:r.id,name:r.name});
   }
   if(p==='/v1/operator/organizations'&&method==='POST'){const b=route.request().postDataJSON();if(organizationReceipts.has(b.idempotency_key))return json({...organizationReceipts.get(b.idempotency_key),replayed:true},201);const r={kind:'organization',id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',name:b.name};orgs.push(r);const response={organization:r};organizationReceipts.set(b.idempotency_key,response);if(failOrganizationOnce){failOrganizationOnce=false;return route.abort('failed');}return json(response,201);}
   if(/\/organizations\/[^/]+\/campaigns$/.test(p)&&method==='POST'){const b=route.request().postDataJSON(),r={kind:'campaign',id:'new-campaign',name:b.name,organization_id:user.organization_id,state:'draft',metadata:{is_active:false,execution_mode:'local_safe'}};campaigns.push(r);return json({campaign:r},201);}
   if(/\/campaigns\/[^/]+\/emails$/.test(p)&&method==='POST'){const b=route.request().postDataJSON(),r={kind:'email',id:'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',name:b.name,organization_id:user.organization_id,campaign_id:p.split('/')[4],metadata:{version:1,revision_count:0}};emails.push(r);return json({email:{email_id:r.id}},201);}
   if(p.includes('/emails/'+EA+'/revisions')){
    const id=p.split('/')[8];if(p.endsWith('/generate'))throw Error('No implicit generation');
    if(p.endsWith('/review')){const b=route.request().postDataJSON();decisions.push({id,body:b});assert.equal(b.revision_hash,revision(id).content_hash);if(homeOnly){assert.match(route.request().headers().authorization,/Bearer org-/);homeQueue=homeQueue.filter(r=>r.id!==id);}emails[0].metadata.version++;emails[0].metadata.approval={decision:b.decision};return json({approval:{decision:b.decision},email_version:emails[0].metadata.version});}
    if(p.endsWith('/preview')){if(delayPreview)await new Promise(resolve=>releasePreview=resolve);return json({email:{...email(),...(corruptPreview?{email_id:EB}:{})},revision:revision(id),latest_revision:{id:R2,number:2},effective:{approval:null},decision:null,can_approve:true,can_review:true});}
    if(id)return json(revision(id));return json({items:revisions.map(r=>({revision_id:r.id,number:r.metadata.number,captured_at:'2026-10-01T12:00:00Z'})),has_more:false});
   }
   if(p.endsWith('/reviews'))return json({items:[],effective:{approval:null},email:email(),has_more:false});
   if(p.endsWith('/recipients'))return json({recipient_set:{document:{recipients:[{address:'fixture@example.test'}]}},counts:{}});
   if(p.endsWith('/drafts'))return json({items:[{model_kind:'domain_v1',email_id:EA}]});
   if(p.endsWith('/live-tests'))return json({items:[]});if(p.endsWith('/workbook-sync'))return json({items:[],total:0});
   throw Error('Unhandled fixture '+method+' '+p);
  });
  const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel').dataset.route===location.hash&&document.querySelector('#navigation-panel').getAttribute('aria-busy')==='false');
  const go=async hash=>{await page.evaluate(h=>location.hash=h,hash);await settled();};
  const clean=async()=>{assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow '+page.url());};
  const shot=async name=>{await clean();await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:path.join(output,width+'-'+name+'.png'),fullPage:true});};
  const login=async()=>{await page.locator('#local-email').fill('fixture@example.test');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();};
  await page.goto('http://127.0.0.1:8994/operator/');await login();assert.equal(await page.locator('#navigation-title').innerText(),'Buen día');assert.equal(await page.locator('.home-metrics a').count(),0);assert.equal(await page.locator('#home-search-host').count(),0);assert.equal(await page.locator('.home-task-first').count(),1);await shot('inicio');
  if(homeOnly){
   assert.equal(await page.locator('.home-summary.warning').isVisible(),true);
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   assert.equal(await page.locator('#theme-toggle [data-theme-sun]').isVisible(),true);
   const themePosts=requests.filter(r=>r.method==='POST').length;
   await page.getByRole('button',{name:'Activar tema claro',exact:true}).click();
   assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
   assert.equal(await page.locator('#theme-toggle [data-theme-moon]').isVisible(),true);
   assert.equal(requests.filter(r=>r.method==='POST').length,themePosts,'theme has no domain effects');
   await shot('tema-claro');await page.reload();await settled();
   assert.equal(await page.locator('html').getAttribute('data-theme'),'light');
   await page.getByRole('button',{name:'Activar tema oscuro',exact:true}).click();await page.reload();await settled();
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   assert.equal(await page.evaluate(()=>localStorage.getItem('hooklight_operator_theme')),'dark');
   const intake='55555555-5555-4555-8555-555555555551',incoming='55555555-5555-4555-8555-555555555552';
   const revisionTask={...all().find(r=>r.id===R2),waiting_since:'2026-01-04T12:00:00Z',reason:'editorial_review_pending'};
   homeQueue=[{kind:'intake',id:intake,name:'Solicitud de organización',organization_id:A,organization_name:'AXION energy',state:'pending',reason:'intake_review',waiting_since:'2026-01-01T12:00:00Z'},
    {kind:'request',id:incoming,name:'Solicitud sin organización',organization_id:null,state:'pending',reason:'institutional_request_review',waiting_since:'2026-01-02T12:00:00Z'},
    {...all().find(r=>r.id==='campaign-B'),state:'failed_or_uncertain',metadata:{is_active:true},reason:'live_test_attention',waiting_since:'2026-01-03T12:00:00Z'},revisionTask];
   homeActive=2;homeMore=true;await go('#/campaigns');await go('#/global');
   assert.equal(await page.locator('.home-shortcut').count(),5);
   assert.equal(await page.locator('.home-shortcut[href="#/organizations"] .num').innerText(),'2');
   assert.equal(await page.locator('.home-shortcut[href="#/campaigns"] .num').innerText(),'2');
   assert.equal(await page.locator('.home-shortcut[href="#/campaigns"] small').innerText(),'En curso');
   assert.equal(await page.locator('.home-shortcut .num').count(),3,'no fabricated global totals');
   assert.equal(await page.locator('.home-shortcut').first().evaluate(n=>n.firstElementChild.classList.contains('num')),true);
   assert.equal(await page.locator('.num').first().evaluate(n=>getComputedStyle(n).fontSize),'34px');
   assert.equal(await page.locator('body').evaluate(n=>getComputedStyle(n).fontSize),'16px');
   assert.match(await page.locator('.home-summary.error').innerText(),/envío con resultado incierto/);
   assert.equal(await page.locator('[data-nav-count="pending"]').innerText(),'4');
   assert.equal(await page.locator('.home-activity .activity-icon.success').count(),1);
   assert.deepEqual(await page.locator('.shortcut-heading>span').allTextContents(),['Organizaciones','Campañas activas','Solicitudes','Métricas','Destinatarios']);
   assert.equal(await page.locator('.shortcut-heading>svg').count(),5);
   assert.equal(await page.locator('.home-task').count(),4);assert.equal(await page.locator('.home-task-first time').getAttribute('datetime'),'2026-01-01T12:00:00Z');
   assert.match(await page.locator('#home-new summary').innerText(),/\+ Nuevo/);assert.equal(await page.locator('#navigation-actions .primary').count(),1);
   assert.equal(await page.locator('#home-queue-title').innerText(),'Pendientes');assert.equal(await page.getByText('El pendiente que lleva más tiempo esperando aparece primero.',{exact:true}).count(),0);
   assert.match(await page.locator('#sidebar-updated').innerText(),/^Actualizado/);
   assert.equal(await page.locator('#sidebar-updated time').getAttribute('datetime'),'2026-10-06T12:00:00Z');
   assert.equal(await page.locator('#navigation-results .summary-scope').count(),0);
   assert.equal(await page.locator('#sidebar .sidebar-links>:first-child').getAttribute('href'),'#/global');
   assert.equal(await page.locator('#sidebar-search-button,#sidebar-search-host').count(),0);
   assert.equal(await page.locator('#home-new summary').innerText(),'+ Nuevo');
   assert.equal(await page.locator('#home-new summary span,#home-new summary svg').count(),0);
   assert.equal(await page.locator('#visual-filters').isVisible(),false);
   assert.equal(await page.locator('#breadcrumbs').isVisible(),false);
   assert.equal(await page.locator('#navigation-icon').isVisible(),false);
   assert.equal(await page.locator('#navigation-title').evaluate(n=>getComputedStyle(n).outlineStyle),'none');
   assert.equal(await page.locator('#menu-button,#header-navigation,#header-search,.home-shortcuts').count(),0);
   assert.equal(await page.locator('#header-search-host input').isVisible(),true);
   assert.equal(await page.getByRole('searchbox',{name:'Buscar en Hooklight',exact:true}).count(),1);
   assert.equal(await page.locator('#sidebar .nav-item').count(),await page.locator('#sidebar .nav-item>svg').count());
   assert.equal(await page.locator('#sidebar a[href="#/local"]').innerText(),'Pruebas de envío');
   assert.equal(await page.locator('#sidebar a[href="#/local/authorized-tests"]').innerText(),'Destinatarios autorizados');
   assert.equal(await page.locator('#sidebar a[href="#/live"]').innerText(),'Historial de pruebas');
   await page.locator('#home-new summary').click();assert.equal(await page.locator('#home-new [data-create-organization]').innerText(),'Organización');assert.equal(await page.locator('#home-new [data-create-campaign]').innerText(),'Campaña');await page.keyboard.press('Escape');assert.equal(await page.locator('#home-new').getAttribute('open'),null);assert.equal(await page.locator('#home-new summary').evaluate(n=>n===document.activeElement),true);
   const bounds=await page.evaluate(()=>{const rect=s=>{const r=document.querySelector(s).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom};};return {title:rect('#navigation-title'),search:rect('#header-search-host'),header:rect('.topbar'),cards:rect('.home-shortcut-grid'),footer:rect('#sidebar-updated'),actions:rect('#navigation-actions'),queue:rect('.home-queue'),results:rect('#navigation-results'),main:rect('#main-content'),workspace:rect('.workspace'),sidebar:rect('#sidebar')};});
   assert.ok(bounds.cards.bottom<bounds.queue.y,'shortcuts precede pending work');assert.ok(Math.abs(bounds.queue.width-bounds.results.width)<2,'queue spans content width');
   const reference=await page.evaluate(()=>{const cards=[...document.querySelectorAll('.home-shortcut')].map(n=>n.getBoundingClientRect());return {columns:cards[0].y===cards[1].y&&cards[1].y===cards[2].y&&cards[3].y===cards[4].y&&cards[3].y>cards[2].y&&Math.abs(cards[2].right-cards[4].right)<2,summary:document.querySelector('.home-summary').getBoundingClientRect().y>cards.at(-1).bottom};});
   assert.equal(reference.columns,true);assert.equal(reference.summary,true);
   if(width>=1440){assert.ok(bounds.header.height<=60,'compact header');assert.ok(bounds.search.width>width*.5,'wide central search');assert.ok(Math.abs(bounds.search.x+bounds.search.width/2-width/2)<50,'search centered');assert.ok(bounds.sidebar.bottom-bounds.footer.bottom<50,'timestamp at sidebar bottom');assert.ok(Math.abs(bounds.actions.y-bounds.title.y)<30,'actions aligned with title');assert.ok(bounds.main.width<=1200,'home maximum width');assert.ok(Math.abs(bounds.main.x-(bounds.sidebar.right+(width-bounds.sidebar.width-bounds.main.width)/2))<2,'home centered in available workspace');}
   await page.locator('.home-shortcut').first().hover();await page.waitForTimeout(180);assert.notEqual(await page.locator('.home-shortcut').first().evaluate(n=>getComputedStyle(n).transform),'none');await page.mouse.move(0,0);
   await page.locator('.home-shortcut[href="#/metrics"]').click();await settled();assert.equal(await page.locator('#navigation-title').innerText(),'Métricas');assert.match(await page.locator('#navigation-results a').first().getAttribute('href'),/tab=monitoring$/);await go('#/global');
   await page.locator('.home-shortcut[href="#/recipients"]').click();await settled();assert.equal(await page.locator('#navigation-title').innerText(),'Destinatarios');assert.match(await page.locator('#navigation-results a').first().getAttribute('href'),/tab=recipients$/);await go('#/global');
   await page.locator('#home-new summary').click();await page.locator('#navigation-title').click();assert.equal(await page.locator('#home-new').getAttribute('open'),null);
   await page.locator('#home-new summary').click();await shot('menu-nuevo');await page.keyboard.press('Escape');
   await page.locator('[data-home-more]').click();await page.locator('[data-home-more]').waitFor({state:'detached'});assert.equal(await page.locator('.home-task').count(),4);homeMore=false;
   await shot('cola-unificada');
   for(const [kind,decision] of [['intake','approved'],['request','correction_requested'],['revision','rejected']]){
    const row=page.locator('.home-task').filter({has:page.locator('.kind-'+kind)}),writes=requests.filter(r=>r.p.endsWith('/review')).length;
    await row.locator('[data-task-action='+decision+']').click();await row.locator('[data-task-review]').waitFor({state:'visible'});
    const confirm=row.locator(kind==='revision'?'[data-review-decision='+decision+']':'[data-inline-decision='+decision+']');await confirm.waitFor();
    assert.equal(requests.filter(r=>r.p.endsWith('/review')).length,writes,'preview never decides automatically');
    await confirm.click();await page.locator('#action-input').fill('Revisión sintética');await page.locator('#confirm-action').click();
    await page.waitForFunction(k=>!document.querySelector('.home-task .kind-'+k),kind);await settled();
    assert.equal(await page.evaluate(()=>location.hash),'#/global');assert.match(await page.evaluate(()=>sessionStorage.getItem('hooklight_operator_token')),/fixture-platform_admin/);
   }
   const attention=page.locator('.home-task');assert.equal(await attention.locator('.state-chip').innerText(),'Requiere revisión');assert.equal(await attention.locator('[data-task-action=approved]').count(),0);await attention.locator('[data-task-action=inspect]').click();await attention.locator('[data-task-review]').filter({hasText:'Resultado incierto'}).waitFor();await shot('atencion-sin-reenvio');
   homeQueue=[];homeActive=0;await go('#/campaigns');await go('#/global');assert.match(await page.locator('.home-empty').innerText(),/No hay pendientes por revisar/);assert.equal(await page.locator('.num.is-zero').count(),2);assert.equal(await page.locator('.home-summary').isVisible(),false);assert.ok(!(await page.locator('#navigation-results').innerText()).includes('Cuando llegue una solicitud'));assert.equal(await page.locator('.home-empty').evaluate(n=>getComputedStyle(n).borderTopStyle),'dashed');assert.equal(await page.locator('#home-status-host').isVisible(),false);assert.equal(await page.locator('.home-all-clear,.home-status-calm,.home-shortcuts').count(),0);assert.equal(await page.locator('.home-queue .button').count(),0);await shot('sin-pendientes');
   activityMode='real-actions';await go('#/campaigns');await go('#/global');
   const activityText=await page.locator('.home-activity-panel').innerText();
   for(const label of ['Versión 2 del correo «Recibo de sueldo» generada','Versión 2 del correo «Recibo de sueldo» aprobada','Destinatarios del correo «Recibo de sueldo» actualizados','Programación de la campaña «Concientización Octubre» confirmada','Cambios solicitados para la versión 2 del correo «Recibo de sueldo»'])assert.ok(activityText.includes(label),label);
   assert.deepEqual(await page.locator('.home-activity .activity-copy small').allTextContents(),Array(5).fill('AXION energy'));
   assert.ok(!activityText.includes('Operación registrada'));
   for(const icon of ['document','check','people','calendar','edit'])assert.equal(await page.locator('.home-activity [data-activity-icon="'+icon+'"]').count(),1);
   await shot('actividad-explicada');
   activityMode='lifecycle';await go('#/campaigns');await go('#/global');
   assert.deepEqual(await page.locator('.home-activity .activity-copy>span').allTextContents(),['Organización restaurada','Organización archivada']);
   assert.deepEqual(await page.locator('.home-activity .activity-action').allTextContents(),['restaurada','archivada']);
   assert.deepEqual(await page.locator('.home-activity .activity-copy>small').allTextContents(),['AXION energy','AXION energy']);
   for(const icon of ['archive','restore'])assert.equal(await page.locator('.home-activity [data-activity-icon="'+icon+'"]').count(),1);
   await shot('actividad-archivar-restaurar');
   await go('#/activity');assert.match(await page.locator('#navigation-results').innerText(),/Organización restaurada/);assert.equal(await page.locator('[data-activity-icon=restore]').count(),1);
   activityMode='complete';await go('#/global');
   assert.deepEqual(await page.locator('.home-activity .activity-copy>span').allTextContents(),[
    'Destinatarios del correo «Recibo de sueldo» actualizados · 12 destinatarios',
    'Versión 2 del correo «Recibo de sueldo» aprobada',
    'Borradores de la campaña «Concientización Octubre» aprobados · 3 borradores',
    'Guard deshabilitado para analizar correos','Sistema aprobado']);
   assert.equal(await page.locator('.home-activity [data-activity-icon=shield] path').count(),2);
   assert.deepEqual(await page.locator('.home-activity .activity-copy>small').allTextContents(),Array(5).fill('AXION energy'));
   assert.deepEqual(await page.locator('.home-activity .activity-action').allTextContents(),['actualizados','aprobada','aprobados','deshabilitado','aprobado']);
   assert.equal(await page.locator('.home-activity .activity-action').first().evaluate(n=>getComputedStyle(n).fontWeight),'800');
   assert.notEqual(await page.locator('.home-activity .activity-action.success').first().evaluate(n=>getComputedStyle(n).color),await page.locator('.home-activity .activity-subject').first().evaluate(n=>getComputedStyle(n).color));
   await shot('actividad-humana-completa');
   await go('#/activity');assert.equal(await page.locator('#navigation-results [data-activity-icon=people]').count(),1);assert.match(await page.locator('#navigation-results').innerText(),/12 destinatarios/);
   activityMode='colors';await go('#/campaigns');await go('#/global');
   for(const tone of ['success','info','warning'])assert.equal(await page.locator('.home-activity .activity-icon.'+tone).count(),1);
   await shot('actividad-colores');
   await page.locator('.home-activity a.home-activity-row').first().click();await settled();assert.match(await page.locator('#navigation-title').innerText(),/Recibo de sueldo/);
   activityMode='empty';await go('#/global');assert.match(await page.locator('[data-home-activity]').innerText(),/Todavía no hay/);
   activityMode='invalid';await go('#/campaigns');await go('#/global');assert.match(await page.locator('[data-home-activity]').innerText(),/No se pudo cargar/);assert.equal(await page.locator('.home-shortcut').count(),5);await shot('actividad-error');
   activityMode='normal';await page.locator('[data-activity-retry]').click();await page.locator('.home-activity .home-activity-row').waitFor();
   await go('#/campaigns');activityMode='delayed';await page.evaluate(()=>location.hash='#/global');await page.waitForFunction(()=>document.querySelector('[data-home-activity]')?.getAttribute('aria-busy')==='true');while(!releaseActivity)await new Promise(resolve=>setTimeout(resolve,10));await go('#/campaigns');releaseActivity();await page.waitForTimeout(100);assert.equal(await page.locator('.home-activity').count(),0);activityMode='normal';
   for(const environment of ['production',null]){await page.evaluate(env=>state.auth.environment=env,environment);await go('#/campaigns');await go('#/global');assert.equal(await page.locator('#navigation-actions button').count(),0);}
   await page.evaluate(()=>state.auth.environment='local');
   homeQueue=[revisionTask];await go('#/campaigns');await go('#/global');delayPreview=true;await page.locator('[data-task-action=approved]').click();
   await page.waitForFunction(()=>document.querySelector('[data-task-review]').hidden===false);while(!releasePreview)await new Promise(r=>setTimeout(r,10));await go('#/campaigns');releasePreview();delayPreview=false;await page.waitForTimeout(100);assert.equal(await page.locator('[data-task-review]').count(),0);
   homeQueue=[{...revisionTask,waiting_since:null}];await go('#/global');assert.equal(await page.locator('.home-status').count(),0);assert.match(await page.locator('#navigation-description').innerText(),/antigüedad/);
   assert.equal(requests.filter(r=>/\/activate$|\/send$|\/generate$|\/run$/.test(r.p)).length,0);await clean();
   checks.push(`${width}: sidebar home above groups, wide central search, compact header, footer timestamp, five hovered shortcut cards, actual counts and functional metrics/recipient selectors; mixed queue, pagination, scoped reviews, uncertain state and stale-response protection`);
   await context.close();continue;
  }
  assert.equal(await page.locator('#header-navigation,#header-search,#menu-button').count(),0);
  await page.locator('#header-search-host input').fill('AXION');await page.locator('#header-search-host .instant-results a').first().waitFor();assert.equal(await page.evaluate(()=>location.hash),'#/global');await shot('buscar-sidebar');
  await page.locator('#header-search-host a[href="#/campaigns/campaign-A"]').click();await settled();assert.equal(await page.evaluate(()=>location.hash),'#/campaigns/campaign-A');
  checks.push(`${width}: one wide header search with debounced autocomplete and canonical results`);
  await go('#/search?q=AXION');assert.equal(await page.getByRole('searchbox',{name:'Buscar en Hooklight',exact:true}).count(),1);assert.equal(await page.locator('#header-search-host input').inputValue(),'AXION');assert.equal(await page.locator('#navigation-search').isVisible(),false);assert.match(await page.locator('#navigation-results').innerText(),/AXION/);await go('#/campaigns/campaign-A');
  assert.equal(await page.locator('#sidebar-hierarchy,.tree-toggle').count(),0);
  assert.equal(await page.locator('#sidebar a[href="#/organizations"]').count(),1);
  assert.equal(await page.locator('#sidebar .nav-item').count(),await page.locator('#sidebar .nav-item>svg').count());
  checks.push(`${width}: flat sidebar, uniform icons and one organization entry`);
  await go('#/organizations');assert.equal(await page.locator('#navigation-description').innerText(),'');assert.equal(await page.locator('#navigation-results .organization-row').count(),2);await shot('organizaciones');
  for(const org of orgs)assert.equal(await page.locator('.organization-row .org-table-link[href="#/organizations/'+org.id+'"]').count(),1);
  await page.locator('[data-campaign-stage=preparation]').first().click();await page.locator('.org-campaign-list a').first().waitFor();await page.locator('.org-campaign-list a').first().click();await settled();assert.equal(await page.evaluate(()=>location.hash),'#/campaigns/campaign-A');assert.equal(await page.locator('.org-campaign-dialog').isVisible(),false);await go('#/organizations');
  await page.locator('[data-column-filter=industries]').click();await page.locator('.org-column-popover .org-stage-collapse summary').click();await page.locator('.org-column-popover [name=industries][value="Educación"]').check();await page.locator('.org-column-popover button[type=submit]').click();await settled();await page.locator('[data-sort-menu=organization]').click();await page.locator('.org-column-popover [name=sort][value=name_desc]').check();await settled();await page.locator('[data-page-size]').selectOption('10');await settled();await go('#/campaigns');await go('#/organizations');assert.match(await page.locator('[data-remove-filter=industries]').innerText(),/Educación/);assert.match(await page.locator('[data-sort-menu=organization]').getAttribute('aria-label'),/Nombre Z–A/);assert.equal(await page.locator('[data-page-size]').inputValue(),'10');await page.locator('[data-clear-filters]').click();await settled();await page.locator('[data-page-size]').selectOption('15');await settled();

  await go('#/campaigns');assert.ok((await page.locator('#navigation-results').innerText()).includes('AXION energy'));await go('#/organizations');await page.locator('.org-open-link[href="#/organizations/'+A+'"]').click();await settled();assert.equal(await page.evaluate(()=>location.hash),'#/organizations/'+A);assert.ok(!(await page.locator('#navigation-results .resource-row').first().innerText()).includes('AXION energy'));
  assert.equal(await page.locator('.organization-info time').count(),0);await page.locator('.organization-info summary').click();await page.locator('.organization-info time').waitFor();assert.equal(await page.locator('.organization-info time').getAttribute('datetime'),'2026-01-01T12:00:00Z');await shot('informacion-organizacion');await page.locator('.organization-info summary').click();await shot('organizacion');
  await go('#/organizations/'+A+'?tab=recipients');await page.locator('#recipient-intake').selectOption('55555555-5555-4555-8555-555555555555');await page.locator('[data-organization-recipients]').filter({hasText:'Persona autorizada 1'}).waitFor();assert.ok(!(await page.locator('[data-organization-recipients]').innerText()).includes('@'));await shot('destinatarios-organizacion');await go('#/organizations/'+A);
  await page.locator('[data-edit-resource]').click();await page.locator('#resource-name').fill('Empresa Demo');await page.locator('#resource-dialog button[type=submit]').click();await page.locator('#resource-dialog').waitFor({state:'hidden'});await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Empresa Demo');await settled();assert.ok((await page.locator('#breadcrumbs').innerText()).includes('Empresa Demo'));
  await go('#/campaigns/campaign-A');assert.equal(await page.locator('#navigation-back').innerText(),'← Volver');assert.ok((await page.locator('#navigation-results .resource-row').first().innerText()).includes('2 versiones'));assert.ok(!(await page.locator('#navigation-results .resource-row').first().innerText()).includes('Empresa Demo'));await shot('campana');
  await page.locator('[data-edit-resource]').click();await page.locator('#resource-name').fill('Campaña de Concientización');await page.locator('#resource-dialog button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Campaña de Concientización');await settled();
  await go('#/emails/'+EA);await page.locator('#email-workspace iframe').first().waitFor();await page.frameLocator('#email-workspace iframe').first().locator('h1').waitFor();assert.ok((await page.locator('#email-workspace').innerText()).includes('Versión actual · Versión 2'));assert.equal(await page.locator('#email-workspace iframe').first().getAttribute('sandbox'),'');assert.equal(await page.locator('#email-workspace iframe').first().evaluate(e=>e.srcdoc.includes('https://external.invalid')),false);await shot('correo');
  await page.locator('[data-edit-resource]').click();await page.locator('#resource-name').fill('Revisión de acceso');await page.locator('#resource-dialog button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Revisión de acceso');await settled();assert.ok((await page.locator('#breadcrumbs').textContent()).includes('Campaña de Concientización'));assert.equal(orgs[0].id,A);assert.equal(campaigns[0].id,'campaign-A');assert.equal(emails[0].id,EA);assert.equal(emails[0].metadata.revision_count,2);
  await page.locator('#header-search-host input').fill('Revisión de acceso');await page.locator('#header-search-host a[href="#/emails/'+EA+'"]').waitFor();await page.keyboard.press('Escape');
  assert.equal(await page.locator('#sidebar a[href="#/organizations"]').count(),1);await go('#/organizations');assert.match(await page.locator('#navigation-results').innerText(),/Empresa Demo/);await go('#/campaigns/campaign-A');assert.equal(await page.locator('#navigation-title').innerText(),'Campaña de Concientización');await shot('sidebar-consistente');await go('#/emails/'+EA);await page.locator('#email-workspace iframe').first().waitFor();
  const identities=await page.locator('[data-artifact-sender]').innerText();for(const label of ['Identidad simulada:','Remitente técnico:','Destinatario:'])assert.ok(identities.includes(label));await page.getByText('Contexto utilizado en esta versión',{exact:true}).click();assert.ok((await page.locator('[data-artifact-sender]').innerText()).includes('Portal autorizado'));await shot('identidad-contexto');await page.locator('.version-history summary').click();await page.locator('[data-version-list] a').first().waitFor();await page.locator('[data-version-list] a[data-revision="'+R1+'"]').click();await page.waitForFunction(()=>document.querySelector('[data-artifact-sender]')?.textContent.includes('Asunto anterior'));await shot('historial');
  await go('#/revisions/'+R1);assert.equal(await page.locator('#navigation-back').getAttribute('href'),'#/emails/'+EA);assert.ok((await page.locator('#email-workspace').innerText()).includes('Versión histórica · Versión 1'));await page.locator('[data-review-decision=approved]').click();await page.locator('#confirm-action').click();await page.locator('[data-review-message]').filter({hasText:'Decisión registrada'}).waitFor();assert.equal(decisions.at(-1).id,R1);await shot('revision-directa');
  corruptPreview=true;const decisionsBefore=decisions.length;await go('#/revisions/'+R2);assert.equal(await page.locator('#email-workspace iframe').count(),0);assert.equal(await page.locator('#email-workspace [data-review-decision]').count(),0);assert.equal(decisions.length,decisionsBefore);corruptPreview=false;
  checks.push(`${width}: real fixture revision counts, direct current content, safe preview, paged history, exact revision/hash decisions and identity-preserving UI renames`);
  await go('#/campaigns/campaign-A?tab=drafts');assert.equal(await page.locator('.auxiliary-catalog details').getAttribute('open'),null);assert.equal(await page.locator('.support-route').first().getAttribute('open'),null);assert.equal(await page.locator('#revision-review-list .resource-row').count(),2);await shot('revision-colectiva');
  await go('#/administration');assert.equal(await page.locator('#administration-tools').isVisible(),true);await page.locator('.auxiliary-catalog summary').click();assert.equal(await page.locator('#brand-catalog-file').isVisible(),true);await shot('administracion');
  await go('#/global');await page.locator('#home-new summary').click();await page.locator('[data-create-organization]').click();await page.locator('#resource-name').fill('Organización elegida');const intakeSource=await fs.readFile(path.join(__dirname,'../../app/static/intake.js'),'utf8');const expectedSectors=JSON.parse(intakeSource.match(/const sectors = (\[[^\n]+\]);/)[1]);await page.locator('#resource-industry').waitFor({state:'visible'});await page.waitForFunction(()=>!document.querySelector('#resource-industry').disabled);assert.deepEqual(await page.locator('#resource-industry option').allTextContents(),['Seleccioná un sector',...expectedSectors]);assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),true);assert.match(await page.locator('[data-org-completion]').innerText(),/sector.*país.*provincia.*localidad/);await page.locator('#resource-industry').selectOption('Otro');await page.locator('#resource-other-industry').fill('Sector sintético');assert.equal(await page.locator('#resource-other-industry').isVisible(),true);await page.locator('#resource-industry').selectOption('Educación');assert.equal(await page.locator('#resource-other-industry').isVisible(),false);await page.locator('#resource-country').selectOption('Argentina');await page.locator('#resource-province').selectOption('Mendoza');await page.locator('#resource-department').selectOption('Godoy Cruz');await page.locator('#resource-locality').fill('Ciudad de Godoy Cruz');assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),false);await page.locator('#resource-country').selectOption('Chile');assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),true);assert.equal(await page.locator('#resource-department').inputValue(),'');await page.locator('#resource-country').selectOption('Argentina');await page.locator('#resource-province').selectOption('Mendoza');await page.locator('#resource-department').selectOption('Godoy Cruz');await page.locator('#resource-locality').fill('Ciudad de Godoy Cruz');await page.locator('#resource-logo').setInputFiles({name:'invalid.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg/>')});assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),true);assert.match(await page.locator('[data-org-completion]').innerText(),/PNG, JPG o WebP/);await page.locator('[data-clear-logo]').click();assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),false);const profileLogo=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=16;c.height=16;c.getContext('2d').fillRect(0,0,16,16);return c.toDataURL('image/png').split(',')[1];});await page.locator('#resource-logo').setInputFiles({name:'synthetic.png',mimeType:'image/png',buffer:Buffer.from(profileLogo,'base64')});await page.waitForFunction(()=>!document.querySelector('[data-org-logo-preview]').hidden&&!document.querySelector('#resource-dialog button[type=submit]').disabled);await shot('nueva-organizacion-completa');await page.locator('#resource-dialog button[type=submit]').click();await page.locator('[data-editor-message]').filter({hasText:'No se confirmó'}).waitFor();assert.equal(await page.locator('#resource-country').isDisabled(),true);assert.equal(await page.locator('#resource-dialog button[type=submit]').isDisabled(),false);await page.locator('#resource-dialog button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Organización elegida');await settled();
  await go('#/global');await page.locator('#home-new summary').click();await page.locator('[data-create-campaign]').click();await page.locator('[data-choose-organization="'+A+'"]').waitFor();await page.locator('[data-choose-organization="'+A+'"]').click();await settled();await page.locator('#campaign-create-form').waitFor();await page.locator('#campaign-create-name').fill('Nombre elegido');await page.locator('#campaign-create-submit').click();await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Nombre elegido');await settled();
  await page.locator('[data-create-email]').first().click();await page.locator('#resource-name').fill('Correo elegido');await page.locator('#resource-scenario').fill('Portal institucional');await page.locator('#resource-dialog button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent==='Correo elegido');await settled();assert.ok((await page.locator('#email-workspace').innerText()).includes('todavía no tiene contenido'));await shot('correo-sin-contenido');
  assert.equal(requests.filter(r=>r.p==='/v1/operator/organizations'&&r.method==='POST').length,2);const profileRequests=requests.filter(r=>r.p==='/v1/operator/organizations'&&r.method==='POST');assert.deepEqual(profileRequests[0].body,profileRequests[1].body);assert.match(profileRequests[0].body.logo_data_url,/^data:image\/png;base64,/);assert.equal(requests.find(r=>r.p==='/v1/operator/organizations'&&r.method==='POST').body.industry,'Educación');assert.deepEqual(Object.fromEntries(['country','province','department'].map(key=>[key,requests.find(r=>r.p==='/v1/operator/organizations'&&r.method==='POST').body[key]])),{country:'Argentina',province:'Mendoza',department:'Godoy Cruz'});assert.equal(requests.filter(r=>r.p.endsWith('/generate')).length,0);assert.ok(requests.some(r=>r.method==='POST'&&r.p==='/v1/operator/organizations/'+A+'/campaigns'));assert.ok(requests.some(r=>r.method==='POST'&&r.p==='/v1/operator/campaigns/new-campaign/emails'));
  checks.push(`${width}: explicit human names, B03 contextual creation, B04 identity creation and no implicit Organization/provider/send effects`);
  await go('#/global');slowQuery='AXION';await page.locator('#header-search-host input').fill(slowQuery);await page.waitForFunction(()=>document.querySelector('#header-search-host .instant-results').textContent==='Buscando…');await new Promise(r=>setTimeout(r,300));assert.ok(releaseSearch);await go('#/campaigns');releaseSearch();await clean();assert.ok(!(await page.locator('#navigation-results').innerText()).includes('AXION energy'));
  for(role of ['campaign_manager','approver','analyst']){await page.locator('#logout-button').click();await login();assert.equal(await page.locator('#sidebar a[href="#/local"]').count(),0);assert.equal(await page.locator('[data-create-organization]').count(),0);await page.locator('#header-search-host input').fill('Empresa B');await page.locator('#header-search-host .instant-results').filter({hasText:'No encontramos'}).waitFor();await page.keyboard.press('Escape');await clean();}
  checks.push(`${width}: stale autocomplete discarded, scoped role search and LOCAL hidden outside platform_admin`);
  await context.close();
 }}finally{await browser.close();}await fs.writeFile(path.join(output,'results.json'),JSON.stringify({status:'PASS',checks,synthetic:true,real_domain_writes:0},null,2));console.log(JSON.stringify({status:'PASS',checks}));
})().catch(e=>{console.error(e);process.exit(1);});
