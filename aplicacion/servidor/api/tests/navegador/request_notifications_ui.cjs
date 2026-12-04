const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Full Operator assets, mocked isolated commands; no real requests or emails. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'});const checks=[];
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:width===390?844:1000}}),page=await context.newPage();
  const rid='11111111-1111-4111-8111-111111111111',nid='22222222-2222-4222-8222-222222222222',oid='33333333-3333-4333-8333-333333333333';
  const request={id:rid,state:'pending',version:1,created_at:new Date().toISOString(),organization_id:null,decisions:[],payload:{organization_name:'Organización elegida',organization_sector:'Educación',organization_department:'Capital',organization_province:'Mendoza',contact_name:'Ana Ejemplo',contact_role:'Responsable',contact_email:'ana@example.org',allowed_start_date:'2026-10-08',allowed_end_date:'2026-10-30',campaign_difficulty:'media',participants:[],shared_mailboxes:[],systems:[]}};
  let orgs=[],news=[{id:nid,title:'Nueva solicitud recibida',resource_name:'Organización elegida',request_id:rid,href:'#/requests/'+rid,read_at:null,created_at:new Date().toISOString()}];
  const mutations=[],errors=[],external=[];let user={email:'fixture@example.com',role:'platform_admin',organization_id:null};
  page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const u=new URL(route.request().url()),p=u.pathname,method=route.request().method();const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
   if(u.origin!=='http://127.0.0.1:8994'){external.push(u.origin);return route.abort();}
   if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){const f=p==='/operator/'?'operator.html':path.basename(p);return route.fulfill({contentType:f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',f))});}
   if(p==='/health/ready')return json({mode:'local_live_test'});
   if(p==='/v1/auth/capabilities')return json({local_login_enabled:true});
   if(p==='/v1/auth/local-login')return json({access_token:'fixture',user});if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/organizations')return json({organizations:orgs.map(o=>({organization_id:o.id,organization_name:o.name,classification:'unclassified',version:1,archived:false})),total:orgs.length,selected_organization:null,alerts:[]});
   if(p==='/v1/operator/notifications')return json({items:news,unread_count:news.filter(n=>!n.read_at).length,has_more:false});
   if(p.endsWith('/read')&&p.startsWith('/v1/operator/notifications/')){const id=p.split('/').at(-2);news.find(n=>n.id===id).read_at=new Date().toISOString();return json({unread_count:news.filter(n=>!n.read_at).length});}
   if(p==='/v1/operator/requests'){const allowed=u.searchParams.get('include_resolved')==='true'||['pending','correction_requested'].includes(request.state);return json({items:allowed?[{...request,name:request.payload.organization_name}]:[],total:allowed?1:0,has_more:false});}
   if(p==='/v1/operator/requests/'+rid)return json(request);
   if(p==='/v1/operator/requests/'+rid+'/review'){mutations.push('approve');assert.equal(request.state,'pending');request.state='approved';request.version++;request.decisions.push({decision:'approved',notes:'Revisada',created_at:new Date().toISOString()});return json({id:rid,state:request.state,version:request.version});}
   if(p==='/v1/operator/requests/'+rid+'/resolve'){const b=route.request().postDataJSON();mutations.push('resolve');assert.equal(b.confirmation,'CREAR ORGANIZACIÓN');assert.equal(request.state,'approved');request.state='linked';request.finalized=true;request.version++;request.organization_id=oid;request.organization_name=request.payload.organization_name;orgs=[{kind:'organization',id:oid,name:request.organization_name,organization_id:oid,organization_name:request.organization_name,state:null,metadata:{}}];return json({organization_id:oid});}
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:orgs.length,campaign:0},campaign_states:{active:0,preparation:0,closed:0}});
   if(p==='/v1/operator/resources/organizations')return json({items:orgs,total:orgs.length,next_cursor:null});
   if(p.startsWith('/v1/operator/resources/'))return json({items:[],total:0,next_cursor:null});
   if(p==='/favicon.ico')return route.fulfill({status:204});return json({items:[],total:0});
  });
  await page.goto('http://127.0.0.1:8994/operator/');await page.locator('#local-email').fill(user.email);await page.locator('#local-password').fill('synthetic-only');await page.locator('#local-login-form button[type=submit]').click();
  await page.waitForFunction(()=>document.querySelector('#notifications-badge')?.textContent==='1');assert.equal(await page.locator('#notifications-badge').isVisible(),true);
  await page.locator('#notifications-button').click();await page.getByText('Nueva solicitud recibida',{exact:true}).waitFor();
  await page.locator('[data-notification-id]').click();await page.getByRole('heading',{name:'Solicitud pendiente',exact:true}).waitFor();assert.equal(await page.locator('#notifications-badge').isVisible(),false);
  await page.locator('[data-action=approved]').click();await page.locator('#action-input').fill('Aprobación sintética');await page.locator('#confirm-action').click();await page.getByRole('heading',{name:'Solicitud aprobada',exact:true}).waitFor();assert.equal(await page.locator('[data-action=approved]').count(),0);
  await page.evaluate(()=>location.hash='#/pending');await page.waitForFunction(()=>document.querySelector('#navigation-panel')?.dataset.route==='#/pending');assert.equal(await page.locator('.incoming-request-inbox a[href="#/requests/'+rid+'"]').count(),0);
  await page.evaluate(id=>location.hash='#/requests/'+id,rid);await page.getByRole('heading',{name:'Solicitud aprobada',exact:true}).waitFor();
  await page.getByRole('button',{name:'Crear organización con estos datos',exact:true}).click();await page.locator('#confirm-action').click();await page.getByRole('heading',{name:'Solicitud finalizada · Organización vinculada',exact:true}).waitFor();
  assert.equal(await page.locator('#navigation-results [data-create-org],#navigation-results [data-link-org],#navigation-results [data-action]').count(),0);assert.ok((await page.locator('#navigation-results').textContent()).includes('Organización vinculada: Organización elegida'));
  await page.evaluate(()=>location.hash='#/organizations');await page.waitForFunction(()=>document.querySelector('#navigation-panel')?.dataset.route==='#/organizations');await page.locator('.resource-row[href="#/organizations/'+oid+'"]').waitFor();assert.equal(await page.locator('#organization-show-tests').isChecked(),false);
  assert.deepEqual(mutations,['approve','resolve']);assert.equal(orgs.length,1);
  news.unshift({id:'44444444-4444-4444-8444-444444444444',title:'Nueva solicitud recibida',resource_name:'Otra solicitud',href:'#/requests/another',read_at:null,created_at:new Date().toISOString()});
  await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));await page.waitForFunction(()=>document.querySelector('#notifications-badge')?.textContent==='1'&&!document.querySelector('#notifications-badge').hidden);
  await page.locator('#notifications-button').click();await page.getByText('Otra solicitud',{exact:true}).waitFor();assert.equal(await page.locator('.notification-item.unread').count(),1);
  await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});await page.screenshot({path:path.join(output,'request-news-'+width+'.png'),fullPage:true});
  await page.getByRole('button',{name:'Marcar como leída',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#notifications-badge')?.hidden);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  checks.push({width,approval_pending_linked_finalized:'PASS',one_org:1,news_badge_read_and_background_refresh:'PASS',console_errors:0});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'notifications-ui.json'),JSON.stringify({result:'PASS',checks,real_writes:0,email_sends:0},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(e=>{console.error(e);process.exit(1);});
