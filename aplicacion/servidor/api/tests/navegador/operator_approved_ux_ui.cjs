const {serveTestAsset,toggleTestTheme}=require('../support/offline_assets.cjs');
/* Actual product assets, isolated API responses. All domain writes are simulated. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const staticRoot=path.resolve(__dirname,'../../app/static');
(async()=>{
 const output=path.resolve(process.argv[2]||'output/operator-approved-ux');await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try {for(const width of [1440,1024,390,320]){
  const context=await browser.newContext({viewport:{width,height:1100}}),page=await context.newPage(),errors=[],unexpected=[],commands=[];
  const now=Date.now(),day=86400000,stamp=days=>new Date(now-days*day).toISOString();
  let transport={environment:'production',mode:'production',email_transport:'mailgun'},healthFailure=false,pendingFailure=false;
  let user={email:'operator@example.test',role:'platform_admin',organization_id:null,organization_name:null};
  const orgs=Array.from({length:4},(_,i)=>({id:`11111111-1111-4111-8111-11111111111${i}`,kind:'organization',name:['Cooperativa Horizonte','Instituto del Valle','Servicios Andinos','Fundación Encuentro'][i],industry:['Servicios','Educación','Servicios','Organización social'][i],employee_count_estimate:[180,65,320,null][i],state:'pending',created_at:stamp(i+1),metadata:{},campaigns:0,active_campaigns:0,running_campaigns:0,preparation_campaigns:0,completed_campaigns:0,cancelled_campaigns:0,classification:'unclassified',version:1,archived:false,deleted_at:null}));
  orgs.forEach(org=>org.organization_id=org.id);
  const sites=[{organization_id:orgs[0].id,country:'Argentina',province:'Mendoza',department:'Capital',locality:'Ciudad de Mendoza'}, {organization_id:orgs[0].id,country:'Argentina',province:'Mendoza',department:'Godoy Cruz',locality:'Godoy Cruz'}, {organization_id:orgs[1].id,country:'Argentina',province:'Mendoza',department:'Maipú',locality:'Coquimbito'}, {organization_id:orgs[2].id,country:'Argentina',province:'Mendoza',department:'Luján de Cuyo',locality:'Chacras de Coria'}, {organization_id:orgs[2].id,country:'Chile',province:'Región Metropolitana',department:'Santiago',locality:'Santiago'}, {organization_id:orgs[3].id,country:'Argentina',province:'Córdoba',department:'Capital',locality:'Córdoba'}];
  const reviews=new Map(orgs.map(org=>[org.id,{state:'pending',version:1,reviewed_by:null,reviewed_at:null,reason:null,history:[]}]));
  const pending=[{kind:'request',id:'request-1',name:'Solicitud de la cooperativa',organization_id:null,state:'pending',waiting_since:stamp(2),review_deadline:new Date(now+4*3600000).toISOString()},{kind:'revision',id:'revision-1',name:'Beneficios',organization_id:orgs[1].id,organization_name:orgs[1].name,campaign_id:'campaign-1',email_id:'email-1',metadata:{number:2,email_name:'Beneficios para el equipo'},waiting_since:stamp(1),review_deadline:new Date(now+2*day).toISOString()},...orgs.slice(0,3).map((org,i)=>({...org,waiting_since:stamp([8,5,1][i]),reason:'organization_review'})),{kind:'request',id:'request-2',name:'Solicitud del instituto',state:'correction_requested',waiting_since:stamp(6)},{kind:'revision',id:'revision-2',name:'Actualización de accesos',organization_id:orgs[2].id,campaign_id:'campaign-2',email_id:'email-2',metadata:{number:1},waiting_since:stamp(4)},{kind:'revision',id:'revision-3',name:'Comunicaciones internas',organization_id:orgs[3].id,campaign_id:'campaign-3',email_id:'email-3',metadata:{number:1},waiting_since:stamp(1)},{kind:'request',id:'request-3',name:'Solicitud de la fundación',state:'pending',waiting_since:stamp(0)}];
  const activity=[{id:'a1',action:'organization_approved',organization_id:orgs[0].id,organization_name:orgs[0].name,resource:orgs[0],occurred_at:stamp(0)},{id:'a2',action:'generate_revision',organization_id:orgs[1].id,organization_name:orgs[1].name,resource:orgs[1],occurred_at:stamp(0)},{id:'a3',action:'future_action',organization_id:orgs[0].id,organization_name:orgs[0].name,resource:orgs[0],occurred_at:stamp(0)}];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const request=route.request(),url=new URL(request.url()),p=url.pathname;
   const json=(value,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(value)});
   if(['fonts.googleapis.com','fonts.gstatic.com'].includes(url.hostname))return route.fulfill({contentType:'text/css',body:''});
   if(url.origin!=='http://127.0.0.1:8997'){unexpected.push(url.href);return route.abort();}
   if(p.startsWith('/operator/')){const relative=p==='/operator/'?'operator.html':p.slice('/operator/'.length),file=path.resolve(staticRoot,relative);assert(file.startsWith(staticRoot+path.sep));return route.fulfill({contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(file)});}
   if(p==='/favicon.ico')return route.fulfill({status:204});
   if(p==='/health/ready')return healthFailure?route.abort():json(transport,transport.status==='not_ready'?503:200);
   if(p==='/v1/auth/capabilities')return json({environment:'local',local_login_enabled:true});
   if(['/v1/auth/local-login','/v1/auth/context/global'].includes(p)){user={...user,organization_id:null,organization_name:null};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/organization'){const org=orgs.find(org=>org.id===request.postDataJSON().organization_id);user={...user,organization_id:org.id,organization_name:org.name};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/organizations')return json({organizations:orgs.map(org=>({organization_id:org.id,organization_name:org.name,classification:'unclassified'})),total:4,alerts:[],selected_organization:user.organization_id?{version:1,classification:'unclassified',archived:false}:null});
   if(p==='/v1/operator/notifications')return json({items:[],unread_count:0});
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:4,campaign:3},campaign_states:{active:0},updated_at:stamp(0)});
   if(p==='/v1/operator/resources/pending'){
    if(pendingFailure&&url.searchParams.has('cursor'))return json({detail:'No se pudo completar la cola.'},503);
    const rows=pending.filter(item=>item.kind!=='organization'||reviews.get(item.id).state!=='approved').map(item=>item.kind==='organization'?{...item,state:reviews.get(item.id).state}:item);
    const cursor=Number(url.searchParams.get('cursor')||0),limit=5;
    return json({items:rows.slice(cursor,cursor+limit),total:rows.length,next_cursor:cursor+limit<rows.length?String(cursor+limit):null});
   }
   if(p==='/v1/operator/organization-directory'){
    const query=url.searchParams,locationKeys=['country','province','department','locality'];
    let items=orgs.filter(org=>org.name.toLowerCase().includes((query.get('search')||'').toLowerCase())&&sites.some(site=>site.organization_id===org.id&&locationKeys.every(key=>!query.get(key)||site[key]===query.get(key))));
    const sort=query.get('sort')||'name';items.sort((a,b)=>{if(sort.startsWith('employees')){if(a.employee_count_estimate==null||b.employee_count_estimate==null)return (a.employee_count_estimate==null)-(b.employee_count_estimate==null);return (a.employee_count_estimate-b.employee_count_estimate)*(sort==='employees_desc'?-1:1);}return a.name.localeCompare(b.name,'es');});
    const limit=Number(query.get('limit')||25),offset=Number(query.get('offset')||0);
    return json({items:items.slice(offset,offset+limit),total:4,matched_total:items.length,locations:sites,industries:['Servicios','Educación'],provinces:['Mendoza','Córdoba'],can_manage:true,can_view_pending:true,limit,offset});
   }
   if(p.startsWith('/v1/operator/resources/organizations/')){const org=orgs.find(org=>p.endsWith(org.id));return json({...org,state:reviews.get(org.id).state});}
   if(p==='/v1/operator/resources/organizations')return json({items:orgs,total:4,next_cursor:null});
   if(p==='/v1/operator/resources/campaigns')return json({items:[],total:0,next_cursor:null});
   const reviewMatch=p.match(/^\/v1\/operator\/organizations\/([^/]+)\/review$/);
   if(reviewMatch){const id=reviewMatch[1],record=reviews.get(id);if(request.method()==='GET'){const org=orgs.find(org=>org.id===id);return json({...record,industry:org.industry,employee_count_estimate:org.employee_count_estimate,sites:sites.filter(site=>site.organization_id===id).map((site,i)=>({...site,name:i?'Sucursal':'Sede principal'}))});}const payload=request.postDataJSON();commands.push({path:p,payload});if(payload.expected_version!==record.version)return json({detail:'La revisión cambió. Actualizá la organización.'},409);Object.assign(record,{state:payload.decision,version:record.version+1,reviewed_by:'synthetic-operator',reviewed_by_name:'Operador de ejemplo',reviewed_at:stamp(0),reason:payload.reason});record.history.unshift({version:record.version,decision:payload.decision,actor_name:record.reviewed_by_name,reviewed_at:record.reviewed_at,reason:record.reason});return json(record);}
   if(p==='/v1/operator/resources/activity')return json({items:url.searchParams.has('cursor')?activity.slice(2):activity.slice(0,2),total:3,next_cursor:url.searchParams.has('cursor')?null:'second'});
   unexpected.push(p);return json({detail:'Unexpected fixture '+p},404);
  });
  const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');
  const go=async hash=>{await page.evaluate(hash=>{location.hash=hash;},hash);try{await page.waitForFunction(hash=>document.querySelector('#navigation-panel')?.dataset.route===hash,hash);await settled();}catch(error){console.error({hash,errors,unexpected,heading:await page.locator('#navigation-title').textContent()});throw error;}};
  const shot=async name=>{await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+width+' '+name);await page.screenshot({path:path.join(output,`${width}-${name}.png`),fullPage:true});};
  await page.goto('http://127.0.0.1:8997/operator/#/review');await page.locator('#local-email').fill(user.email);await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();await page.locator('[data-review-type]').first().waitFor();
  assert.equal(await page.locator('[data-scenario],select[data-review-state],select[data-review-type],select[name=classification]').count(),0);
  assert.equal(await page.locator('.review-list .resource-row').count(),9);
  assert.match(await page.locator('.review-list .resource-row').first().textContent(),/Solicitud de la cooperativa/);
  // Organization work includes both company reviews and enrollment requests.
  await page.locator('[data-review-type=organizations]').click();assert.equal(await page.locator('.review-list .resource-row').count(),6);
  await page.locator('[data-review-type=campaigns]').click();assert.equal(await page.locator('.review-list .resource-row').count(),9);
  await page.reload();await page.locator('[data-review-type]').first().waitFor();await settled();assert.equal(await page.locator('[data-review-type][aria-pressed=true]').count(),2);assert.equal(await page.locator('.review-list .resource-row').count(),9);
  await page.locator('[data-review-type=organizations]').click();assert.equal(await page.locator('.review-list .resource-row').count(),3);await page.locator('[data-review-type=campaigns]').click();assert.equal(await page.locator('.review-list .resource-row').count(),9);
  for(const theme of ['dark','light']){
   if(theme==='light')await toggleTestTheme(page);
   for(const screen of ['review','global','activity','organizations']){await go('#/'+screen);await shot(screen+'-'+theme);}
  }
  const palette=await page.evaluate(()=>{const read=(selector,property)=>getComputedStyle(document.querySelector(selector)).getPropertyValue(property);return {content:read('.content','background-color'),sidebar:read('.sidebar','background-color'),header:read('.topbar','background-color'),paper:getComputedStyle(document.documentElement).getPropertyValue('--paper').trim(),text:getComputedStyle(document.documentElement).getPropertyValue('--text').trim()};});
  assert.deepEqual(palette,{content:'rgba(0, 0, 0, 0)',sidebar:'color(srgb 0.717647 0.74902 0.835294 / 0.42)',header:'color(srgb 0.972549 0.980392 0.996078 / 0.82)',paper:'#f8fafe',text:'#1a2234'});
  await go('#/global');assert.equal(await page.locator('.home-shortcut[href="#/review"] .num').textContent(),'9');await page.waitForFunction(()=>document.querySelector('[data-nav-count=pending]')?.textContent==='9');assert.equal(await page.locator('[data-home-queue] .kind-organization').count(),2);
  if(width>720){const bounds=await page.locator('.sidebar').boundingBox(),workspace=await page.locator('.workspace').boundingBox();assert(Math.abs(bounds.height-workspace.height)<2,'sidebar full content height');}
  await go('#/organizations');assert.equal(await page.locator('[name=classifications]').count(),0);await page.locator('[name=country]').selectOption('Chile');await page.waitForFunction(()=>document.querySelector('.org-directory-summary')?.textContent.includes('1 resultado'));assert.match(await page.locator('tbody').innerText(),/Servicios Andinos/);
  await page.locator('[data-clear-filters]').click();await page.locator('[name=province]').selectOption('Mendoza');await page.locator('[name=department]').selectOption('Godoy Cruz');await page.locator('[name=locality]').selectOption('Godoy Cruz');assert.match(await page.locator('tbody').innerText(),/Cooperativa Horizonte/);
  await page.locator('[data-clear-filters]').click();await page.locator('[name=sort]').selectOption('employees_desc');await page.waitForFunction(()=>document.querySelector('.org-employee-count')?.textContent==='320');assert.deepEqual(await page.locator('.org-employee-count').allTextContents(),['320','180','65','Sin informar']);
  await page.locator('[name=sort]').selectOption('employees_asc');await page.waitForFunction(()=>document.querySelector('.org-employee-count')?.textContent==='65');assert.deepEqual(await page.locator('.org-employee-count').allTextContents(),['65','180','320','Sin informar']);
  await page.locator('[data-selection-mode]').click();await page.locator('[data-select-page]').check();assert.match(await page.locator('[data-selection-count]').textContent(),/4 seleccionadas/);await page.locator('[data-selection-mode]').click();
  await go('#/activity');assert.equal(await page.locator('#visual-filters').isVisible(),false);assert.equal(await page.locator('[name=group] option').count(),7);assert.match(await page.locator('[data-activity-count]').textContent(),/^3 resultados$/);await page.locator('[name=group]').selectOption('reviews');await page.getByRole('button',{name:'Aplicar filtros',exact:true}).click();assert.match(await page.locator('[data-activity-count]').textContent(),/^1 resultado$/);
  await go('#/review');await page.locator('.review-list .kind-organization').first().click();await page.locator('.organization-admin[open]').waitFor();assert.equal(await page.locator('[name=classification]').count(),0);assert.equal(await page.locator('.loading-skeleton').count(),0);assert.match(await page.locator('.organization-review-data').innerText(),/Cantidad de empleados[\s\S]*180/);assert.equal(await page.locator('.organization-admin').evaluate(n=>getComputedStyle(n).backgroundColor),'rgb(230, 234, 241)');await shot('organization-review');
  for(const decision of ['correction_requested','rejected','approved']){await page.locator('.organization-admin [name=reason]').fill('Motivo sintético para validar esta revisión.');await page.locator('.organization-admin [name=decision][value='+decision+']').click();await settled();await page.waitForFunction(decision=>document.querySelector('.organization-review-status')?.textContent.includes(({approved:'Aprobada',rejected:'Rechazada',correction_requested:'Requiere corrección'})[decision]),decision);assert.match(await page.locator('.organization-review-status').innerText(),/Operador de ejemplo/);await go('#/review');assert.equal(await page.locator('.review-list .resource-row').count(),decision==='approved'?8:9);if(decision!=='approved'){await page.locator('.review-list .kind-organization').first().click();await page.locator('.organization-admin[open]').waitFor();}}
  await go('#/global');assert.equal(await page.locator('.home-shortcut[href="#/review"] .num').textContent(),'8');
  for(const scenario of [{environment:'production',mode:'production',email_transport:'mailgun'},{environment:'local',mode:'local_safe',email_transport:'mailpit'},{environment:'local',mode:'local_live_test',email_transport:'mailgun',status:'not_ready'}]){transport=scenario;await page.evaluate(()=>window.dispatchEvent(new Event('focus')));const mode=scenario.email_transport==='mailpit'?'local_safe':scenario.environment==='local'?'local_live_test':'production';await page.waitForFunction(mode=>document.querySelector('#environment-banner')?.dataset.mode===mode,mode);if(mode==='production')assert.equal(await page.locator('#environment-banner').textContent(),'Envío real · Mailgun');await shot('transport-'+mode);}
  healthFailure=true;await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await page.waitForFunction(()=>document.querySelector('#environment-banner')?.dataset.mode==='unknown');healthFailure=false;
  pendingFailure=true;await go('#/review');assert.match(await page.locator('#navigation-title').textContent(),/No se pudo/);assert.equal(await page.locator('.review-list').count(),0);assert.equal(await page.locator('[data-nav-count=pending]').isVisible(),false);
  assert.equal(commands.length,3);assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
  checks.push({width,result:'PASS',palette,simulated_review_decisions:commands.length,real_domain_writes:0,partial_queue_failure_hidden:true});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'evidence.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',widths:checks.map(c=>c.width)}));
})().catch(error=>{console.error(error);process.exit(1);});
