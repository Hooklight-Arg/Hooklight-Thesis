const {serveTestAsset}=require('./support/offline_assets.cjs');
/* Complete Operator assets; isolated fixture API; no real domain writes. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'});
 const checks=[];
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:width===390?844:1000}}),page=await context.newPage();
  const errors=[],external=[],commands=[];let items=[],history=[],role='platform_admin';
  page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const u=new URL(route.request().url()),p=u.pathname,method=route.request().method();
   const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
   if(u.origin!=='http://127.0.0.1:8994'){external.push(u.origin);return route.abort();}
   if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){const name=p==='/operator/'?'operator.html':path.basename(p);return route.fulfill({contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../app/static',name))});}
   if(p==='/health/ready')return json({mode:'local_safe'});
   if(p==='/v1/auth/capabilities')return json({local_login_enabled:true});
   const user={email:'fixture@example.com',role,organization_id:null};
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/local-login')return json({access_token:'fixture',user});
   if(p==='/v1/auth/organizations')return json({organizations:[],total:0,selected_organization:null,alerts:[]});
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:0,campaign:0},campaign_states:{active:0,preparation:0,closed:0}});
   if(p==='/v1/operator/requests')return json({items:[{id:'synthetic-request',name:'Solicitud de prueba autorizada',state:'pending'}],total:1});
   if(p==='/v1/operator/notifications')return json({items:[{id:'synthetic-news',title:'Nueva solicitud recibida',resource_name:'Solicitud de prueba autorizada',href:'#/requests/synthetic-request',read_at:null,created_at:new Date().toISOString()}],unread_count:1});
   if(p==='/v1/operator/local/authorized-tests'){
    if(method==='PUT'){const b=route.request().postDataJSON();commands.push(b);const previous=items.find(i=>i.email===b.email);if(previous)Object.assign(previous,{active:b.active,version:previous.version+1});else items.push({email:b.email,active:b.active,version:1,updated_at:new Date().toISOString()});history.unshift({...b,actor_user_id:'synthetic-admin',created_at:new Date().toISOString()});return json({email:b.email,active:b.active,version:items.find(i=>i.email===b.email).version});}
    return json({items,history,total:items.length,has_more:false,runtime_mode:'local_safe',real_send_enabled:false});
   }
   if(p.startsWith('/v1/operator/resources/'))return json({items:[],total:0,next_cursor:null});
   if(p==='/favicon.ico')return route.fulfill({status:204});
   return json({items:[],total:0,has_more:false});
  });
  await page.goto('http://127.0.0.1:8994/operator/#/local/authorized-tests');await page.locator('#local-email').fill('fixture@example.com');await page.locator('#local-password').fill('synthetic-only');await page.locator('#local-login-form button[type=submit]').click();
  await page.waitForFunction(()=>document.querySelector('#navigation-title')?.textContent==='Inicio');
  await page.evaluate(()=>location.hash='#/local');await page.getByRole('heading',{name:'Pruebas autorizadas',exact:true}).waitFor();
  await page.locator('.resource-card[href="#/local/authorized-tests"]').click();
  await page.locator('#local-test-email').waitFor();
  await page.locator('#notifications-button').click();await page.locator('#request-notifications a').waitFor();
  assert.equal(await page.locator('#request-notifications a').getAttribute('href'),'#/requests/synthetic-request');
  await page.locator('#notifications-button').click();
  assert.ok((await page.locator('#breadcrumbs').textContent()).includes('Local'));
  await page.locator('#local-test-email').fill('any.authorized@gmail.com');await page.locator('#local-test-notes').fill('Autorización sintética para QA <script>unsafe</script>');await page.locator('[data-authorize] input[type=checkbox]').check();
  await page.getByRole('button',{name:'Autorizar correo',exact:true}).click();await page.locator('[data-email]').waitFor();assert.equal(commands.length,1);assert.equal(commands[0].active,true);
  await page.locator('[data-email]').click();await page.locator('#action-input').fill('Desactivación sintética');await page.locator('#confirm-action').click();await page.waitForFunction(()=>document.querySelector('[data-email]')?.textContent==='Reactivar');assert.equal(commands[1].active,false);
  await page.locator('[data-email]').click();await page.locator('#action-input').fill('Reactivación sintética');await page.locator('#confirm-action').click();await page.waitForFunction(()=>document.querySelector('[data-email]')?.textContent==='Desactivar');assert.equal(commands[2].active,true);
  assert.equal(await page.locator('.audit-record').count(),3);
  assert.equal(await page.locator('.audit-record script').count(),0);
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);assert.equal(overflow,false);
  await page.evaluate(()=>{document.activeElement?.blur();window.scrollTo(0,0);});
  await page.screenshot({path:path.join(output,'authorized-tests-'+width+'.png'),fullPage:true});
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);checks.push({width,add_deactivate_reactivate_history:'PASS',console_errors:0,external_calls:0,overflow:false});await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'ui-evidence.json'),JSON.stringify({result:'PASS',checks,real_domain_writes:0},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(e=>{console.error(e);process.exit(1);});
