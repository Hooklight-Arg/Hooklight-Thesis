const {serveTestAsset}=require('./support/offline_assets.cjs');
/* Real frontend assets + isolated API fixtures. Never sends domain commands. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const orgId='11111111-1111-4111-8111-111111111111';
const org={kind:'organization',id:orgId,name:'Empresa de prueba',organization_id:orgId,metadata:{},state:'active'};
const rev={kind:'revision',id:'version-1',name:'Beneficios · Versión 1',organization_name:org.name,organization_id:orgId,campaign_id:'campaign-1',email_id:'email-1',metadata:{number:1,email_name:'Beneficios'},reason:'editorial_review_pending',waiting_since:'2026-10-19T10:00:00Z'};
const intake={kind:'intake',id:'intake-1',name:'Solicitud institucional',state:'correction_requested',organization_id:orgId,waiting_since:'2026-10-19T09:00:00Z'};
const request=i=>({kind:'request',id:'request-'+i,name:'Solicitud de empresa '+i,state:i===22?'approved':'pending',created_at:'2026-10-19T12:00:00Z'});
(async()=>{
 const output=path.resolve(process.argv[2]||'output/operator-consistency-qa');await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390,320]){
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],writes=[],unexpected=[];
  let mode='local_safe',modeFailure=false,empty=false,user={email:'operator@example.test',role:'platform_admin',organization_id:null,organization_name:null};
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const req=route.request(),u=new URL(req.url()),p=u.pathname;
   const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
   if(['fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))return route.fulfill({contentType:'text/css',body:''});
   if(u.port==='3000')return route.fulfill({contentType:'text/html',body:'<h1>Grafana: fixture del dashboard existente</h1>'});
   if(u.origin!=='http://127.0.0.1:8997'){unexpected.push(u.href);return route.abort();}
   if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){
    const name=p==='/operator/'?'operator.html':path.basename(p);return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../app/static',name))});
   }
   if(p==='/favicon.ico')return route.fulfill({status:204});
   if(req.method()!=='GET'&&!p.startsWith('/v1/auth/')){writes.push(p);return json({detail:'No domain commands permitted'},409);}
   if(p==='/health/ready')return modeFailure?route.abort():json({mode});
   if(p==='/v1/auth/capabilities')return json({environment:'local',local_login_enabled:true});
   if(p==='/v1/auth/local-login'||p==='/v1/auth/context/global'){user={...user,organization_id:null};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/organization'){user={...user,organization_id:req.postDataJSON().organization_id,organization_name:org.name};return json({access_token:'synthetic',user});}
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/organizations')return json({organizations:[{organization_id:orgId,organization_name:org.name}],total:1,alerts:[],selected_organization:user.organization_id?{version:1,classification:'unclassified',archived:false}:null});
   if(p==='/v1/operator/notifications')return json({items:[],unread_count:0});
   if(p==='/v1/operator/organization-directory')return json({items:[],total:0,matched_total:0,industries:[],provinces:[],can_manage:true});
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:1,campaign:1},campaign_states:{active:0},updated_at:'2026-10-20T10:00:00Z'});
   if(p==='/v1/operator/resources/organizations')return json({items:empty?[]:[org],total:empty?0:1,next_cursor:null});
   if(p==='/v1/operator/resources/organizations/'+orgId)return json(org);
   if(p==='/v1/operator/resources/pending'){
    const rows=empty?[]:u.searchParams.has('cursor')?[intake]:[rev,...(user.role==='platform_admin'?[{...request(0),waiting_since:'2026-10-19T12:00:00Z'}]:[])];
    return json({items:rows,total:empty?0:3,next_cursor:empty||u.searchParams.has('cursor')?null:'page-2'});
   }
   if(p==='/v1/operator/requests')return json({items:empty?[]:Array.from({length:23},(_,i)=>request(i)),total:empty?0:23,has_more:false});
   if(p==='/v1/operator/resources/activity')return json({items:[],total:0,next_cursor:null});
   if(p==='/v1/operator/local/authorized-tests')return json({items:[{email:'authorized@example.test',active:true,version:1,updated_at:'2026-10-20T10:00:00Z'}],total:1,has_more:false,history:[{email:'authorized@example.test',active:true,notes:'Permiso del titular <script>test</script>',actor_user_id:orgId,created_at:'2026-10-20T10:00:00Z'}]});
   if(p==='/v1/operator/live-tests')return json({items:[]});
   if(p==='/v1/guard/status')return json({available:false,permission_enabled:false,campaign_active:false,blocked_reason:'Guard deshabilitado'});
   if(p==='/v1/partner/overview')return json({clients:[{id:'client-1',legal_name:'Empresa cliente',products:[{product_code:'simulator',status:'active'}]}]});
   unexpected.push(p);return json({detail:'Unexpected fixture route '+p},404);
  });
  const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');
  const go=async hash=>{const expected=({'#/pending':'#/review','#/intakes':'#/review?type=requests','#/local':'#/local/authorized-tests'})[hash]||hash;await page.evaluate(hash=>{location.hash=hash;},hash);await page.waitForFunction(hash=>document.querySelector('#navigation-panel')?.dataset.route===hash,expected);await settled();};
  const shot=async name=>{await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'overflow '+width+' '+name);await page.screenshot({path:path.join(output,width+'-'+name+'.png'),fullPage:true});};
  await page.goto('http://127.0.0.1:8997/operator/#/review');await page.locator('#local-email').fill(user.email);await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();
  await page.locator('[data-review-type]').waitFor();
  assert.equal(await page.locator('#environment-banner').count(),1);
  assert.match(await page.locator('#environment-banner').textContent(),/Modo prueba.*Mailpit/);
  assert.equal(await page.locator('#sidebar a[href="#/intakes"],#sidebar a[href="#/pending"],#sidebar a[href="#/local"]').count(),0);
  assert.equal(await page.locator('#navigation-count').textContent(),'25 resultados'); // 22 pending requests + intake + revision + organization
  assert.equal(await page.locator('#navigation-count').isVisible(),true);
  assert.equal(await page.locator('.review-list .resource-row').count(),20);
  await page.locator('[data-review-next]').click();assert.equal(await page.locator('.review-list .resource-row').count(),5);
  await page.locator('[data-review-type]').selectOption('campaigns');assert.equal(await page.locator('.review-list .resource-row').count(),1);
  await page.locator('[data-review-type]').selectOption('organizations');await page.locator('.review-list .resource-row').click();await page.locator('.organization-admin[open]').waitFor();assert.equal(await page.locator('[name=classification]').inputValue(),'unclassified');assert.equal(await page.locator('#navigation-back').getAttribute('href'),'#/review?type=organizations');await go('#/review');
  await page.locator('[data-review-type]').selectOption('campaigns');
  await page.locator('[data-review-state]').selectOption('approved');assert.equal(await page.locator('.navigation-empty').count(),1);
  await page.locator('[data-review-type]').selectOption('requests');assert.equal(await page.locator('.review-list .resource-row').count(),1);
  await page.locator('[data-review-state]').selectOption('correction_requested');assert.equal(await page.locator('.review-list .resource-row').count(),1);
  await page.locator('[data-review-type]').selectOption('');await page.locator('[data-review-state]').selectOption('actionable');await shot('review-dark');
  await page.locator('#theme-toggle').click();await shot('review-light');await page.locator('#theme-toggle').click();
  await page.evaluate(()=>window.scrollTo(0,700));assert.equal(await page.locator('#environment-banner').evaluate(n=>Math.round(n.getBoundingClientRect().top)),0);
  mode='local_live_test';await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await page.waitForFunction(()=>document.querySelector('#environment-banner').textContent==='ENVÍO REAL — Mailgun');
  assert.equal(await page.locator('#environment-banner button,#environment-banner input').count(),0);
  await shot('real-mode');modeFailure=true;await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await page.waitForFunction(()=>document.querySelector('#environment-banner').dataset.mode==='unknown');modeFailure=false;mode='local_safe';await page.evaluate(()=>window.dispatchEvent(new Event('focus')));await page.waitForFunction(()=>document.querySelector('#environment-banner').dataset.mode==='local_safe');
  await go('#/local/authorized-tests');await page.locator('#local-test-email').waitFor();
  assert.equal(await page.locator('.authorized-tests').textContent().then(t=>t.includes(orgId)),false);
  assert.equal(await page.locator('.authorized-tests script').count(),0);
  assert.equal(await page.locator('.testing-tools').count(),1);
  assert.equal(await page.locator('.authorized-tests>p.notice').count(),0);await shot('authorized');
  await page.locator('.authorized-tests details').evaluate(n=>n.open=true);await shot('authorization-history');
  await go('#/live');assert.equal(await page.locator('.testing-tools').count(),1);assert.equal(await page.locator('.navigation-empty').count(),1);await shot('test-history');
  await go('#/administration');await page.locator('[data-admin-organization]').selectOption(orgId);await page.locator('.admin-product-list').waitFor();assert.equal(await page.locator('.admin-product-list>.resource-row').count(),4);await shot('administration');
  await page.locator('[data-verify-form]').click();await page.locator('.verify-plan-form').waitFor();await shot('verify-plan');
  await go('#/metrics');assert.match(await page.locator('.metrics-frame').getAttribute('src'),/:3000\/d\/dashboard\//);await shot('metrics');
  await go('#/global');assert.match(await page.locator('#navigation-title').textContent(),/Buen día/);assert.equal(await page.locator('.home-shortcut[href="#/review"] .num').textContent(),'4');assert.equal(await page.locator('[data-home-queue] a[href="#/review?type=organizations"]').count(),1);await shot('home');
  empty=true;await go('#/review');assert.equal(await page.locator('.navigation-empty').count(),1);assert.equal(await page.locator('#navigation-count').textContent(),'0 resultados');await shot('review-empty');
  await go('#/pending');await page.waitForURL('**/#/review');assert.equal(await page.locator('.navigation-empty').count(),1);
  await go('#/intakes');await page.waitForURL('**/#/review?type=requests');assert.equal(await page.locator('.navigation-empty').count(),1);
  await go('#/local');await page.waitForURL('**/#/local/authorized-tests');
  empty=false;user={...user,role:'approver',organization_id:orgId};await page.reload();await settled();assert.equal(await page.locator('#sidebar a[href="#/metrics"],#sidebar a[href="#/administration"],#sidebar .testing-nav').count(),0);
  await go('#/review');await page.locator('[data-review-type]').waitFor();assert.equal(await page.locator('#navigation-count').textContent(),'2 resultados');
  assert.equal(await page.locator('.review-list .kind-request,.review-list .kind-organization').count(),0);
  await go('#/metrics');assert.equal(await page.locator('.metrics-frame').count(),0);assert.match(await page.locator('#navigation-title').textContent(),/No se pudo/);
  assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(writes,[]);
  checks.push({width,review_filters_pagination_deduplication:true,single_empty_state:true,mode_read_only_and_failure:true,administration:true,grafana_iframe:true,overflow:false,domain_writes:0});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'evidence.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(error=>{console.error(error);process.exit(1);});
