const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Synthetic UI verification: no business commands or external traffic. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
  const output=path.resolve(process.argv[2]||'outputs/requests-directory');await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
  try{for(const width of [1440,390,320]){
    const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],unexpected=[],writes=[];
    page.on('pageerror',e=>errors.push(e.message));
    const make=(state,i)=>({id:'request-'+i,name:'Organización de prueba '+i,state,created_at:'2026-10-19T14:30:00Z',renewal_label:i===2?'Renovación sin cambios':null});
    let rows=['approved','linked','rejected'].map(make),legacy=[];
    const user={email:'qa@example.org',role:'platform_admin',organization_id:null,organization_name:null};
    await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
      const req=route.request(),u=new URL(req.url()),p=u.pathname,q=u.searchParams;
      const json=value=>route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
      if(['fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))return route.fulfill({contentType:'text/css',body:''});
      if(u.origin!=='http://127.0.0.1:8997'){unexpected.push(u.origin);return route.abort();}
      if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){
        const name=p==='/operator/'?'operator.html':path.basename(p);
        return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',name))});
      }
      if(req.method()!=='GET'&&!p.startsWith('/v1/auth/'))writes.push(p);
      if(p==='/health/ready')return json({mode:'local_safe'});
      if(p==='/v1/auth/capabilities')return json({environment:'local',local_login_enabled:true});
      if(p==='/v1/auth/local-login'||p==='/v1/auth/context/global')return json({access_token:'synthetic',user});
      if(p==='/v1/auth/me')return json(user);
      if(p==='/v1/auth/organizations')return json({organizations:[],total:0,limit:50,offset:0,alerts:[]});
      if(p==='/v1/operator/notifications')return json({items:[],unread_count:0});
      if(p==='/v1/operator/organization-directory')return json({items:[],total:0,matched_total:0,industries:[],provinces:[],can_manage:true});
      if(p==='/v1/operator/resources/summary')return json({counts:{campaign:0}});
      if(p==='/v1/operator/resources/pending')return json({items:q.get('kind')==='intake'?legacy:[],total:q.get('kind')==='intake'?legacy.length:q.has('kind')?0:legacy.length+rows.filter(r=>['pending','correction_requested'].includes(r.state)).length,next_cursor:null});
      if(p==='/v1/operator/requests'){
        const items=rows.filter(r=>q.get('state')?r.state===q.get('state'):q.get('include_resolved')==='true'||['pending','correction_requested'].includes(r.state));
        const offset=Number(q.get('offset')||0);return json({items:items.slice(offset,offset+20),total:items.length,has_more:offset+20<items.length});
      }
      unexpected.push(p);return json({detail:'Unexpected fixture route '+p});
    });
    const settled=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel').getAttribute('aria-busy')==='false'&&document.querySelector('.request-page-count'));
    const refresh=async()=>{await page.evaluate(()=>window.dispatchEvent(new HashChangeEvent('hashchange')));await settled();};
    const assertCount=async n=>{await page.waitForFunction(n=>document.querySelector('.request-page-count')?.textContent===n+' solicitudes en esta página',n);assert.equal(await page.locator('#navigation-results .resource-row').count(),n);};
    const shot=async name=>{assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await page.screenshot({path:path.join(output,width+'-'+name+'.png'),fullPage:true});};
    await page.goto('http://127.0.0.1:8997/operator/#/intakes');await page.locator('#local-email').fill(user.email);await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();
    await assertCount(3);assert.equal(await page.locator('.navigation-empty').count(),0);assert.equal(await page.locator('#navigation-results h2').count(),0);assert.equal(await page.locator('#navigation-title').textContent(),'Solicitudes');
    await page.waitForFunction(()=>document.querySelector('[data-nav-count=intake]').textContent==='0');assert.equal(await page.locator('.nav-count-caption').textContent(),'Pendientes');await shot('three-resolved');
    rows=['pending','approved','linked','correction_requested','rejected'].map(make);
    legacy=[{kind:'intake',id:'legacy-1',name:'Solicitud histórica',state:'correction_requested',waiting_since:'2026-10-18T12:00:00Z'}];await refresh();await assertCount(6);
    assert.deepEqual(await page.locator('.kind-request .state-chip').allTextContents(),['Pendiente','Aprobada','Vinculada','Requiere corrección','Rechazada']);
    assert.equal(await page.locator('.kind-intake .state-chip').textContent(),'Requiere corrección');assert.match(await page.locator('.kind-intake p').innerText(),/18\/10\/2026/);
    assert.equal(await page.locator('.kind-request time').count(),5);assert.equal(await page.locator('.kind-request').first().getAttribute('href'),'#/requests/request-0');
    for(const theme of ['dark','light']){
      await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);await page.locator('.kind-request').first().hover();await page.waitForTimeout(200);
      const hover=await page.locator('.kind-request').first().evaluate(el=>({actual:getComputedStyle(el).backgroundColor,token:getComputedStyle(document.documentElement).getPropertyValue('--campaign-hover').trim()}));
      const expected=await page.evaluate(color=>{const el=document.createElement('span');el.style.color=color;document.body.append(el);const result=getComputedStyle(el).color;el.remove();return result;},hover.token);assert.equal(hover.actual,expected);
      await shot(theme+'-states');await page.keyboard.press('Tab');await page.locator('.kind-request').first().focus();assert.equal(await page.locator('.kind-request').first().evaluate(el=>getComputedStyle(el).outlineStyle),'solid');
    }
    await page.locator('[data-request-filter]').selectOption('rejected');await assertCount(2);assert.equal(await page.locator('.navigation-empty').count(),0);
    await page.locator('[data-request-filter]').selectOption('linked');await assertCount(2);assert.equal(await page.locator('.kind-request .state-chip').textContent(),'Vinculada');
    legacy=[];rows=Array.from({length:21},(_,i)=>make('approved',i));await refresh();await assertCount(20);await page.locator('[data-next]').click();await assertCount(1);await page.locator('[data-previous]').click();await assertCount(20);
    await page.locator('[data-request-filter]').selectOption('pending');await assertCount(0);assert.equal(await page.locator('.navigation-empty').count(),1);assert.match(await page.locator('.navigation-empty h2').textContent(),/No hay solicitudes pendientes/);assert.equal(await page.getByText('No hay asuntos pendientes para estos filtros.',{exact:true}).count(),0);await shot('empty-filter');
    rows=[];await refresh();await assertCount(0);assert.equal(await page.locator('.navigation-empty').count(),1);
    assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.deepEqual(writes,[]);checks.push({width,passed:'combined counts and empty state; five chips; legacy rows; filters; pagination; sidebar pending label; dark/light hover; keyboard focus; no overflow or business writes'});await context.close();
  }}finally{await browser.close();}
  const result={status:'PASS',synthetic:true,checks};await fs.writeFile(path.join(output,'results.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
})().catch(e=>{console.error(e);process.exitCode=1;});
