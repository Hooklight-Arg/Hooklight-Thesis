const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Real Operator shell with an isolated API; all identities/data are synthetic. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:1000}}),page=await context.newPage(),errors=[],requests=[];let role='platform_admin',activeOrg=null,release=null,delay=false;
  const orgs=[{id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',name:'Grupo Andes'},{id:'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',name:'Delta S.A.'}];
  const statuses=['running','scheduled','draft','approved','completed','completed','cancelled'];
  const rows=Array.from({length:38},(_,i)=>({id:'campaign-'+i,name:['Phishing RRHH','Simulación soporte IT','Concientización','Aviso de seguridad'][i%4]+' '+i,organization_id:orgs[i%2].id,organization_name:orgs[i%2].name,industry:i%2?'Finanzas':'Salud',state:statuses[i%7],participants:60+i*5,click_rate:[0,4,6].includes(i%7)?[9,18,24][i%3]:null,open_rate:[0,4,6].includes(i%7)?54:null,date:'2026-10-'+String(i%15+1).padStart(2,'0')+'T12:00:00Z',date_label:i%7===0?'enviada':i%7===1?'programada':i%7===4||i%7===5?'finalizó':'creada',created_at:'2026-10-'+String(i%15+1).padStart(2,'0')+'T12:00:00Z'}));
  // Cancelled always has no results; a sent campaign with no clicks is a real 0%.
  rows.forEach(r=>{if(r.state==='cancelled')r.click_rate=r.open_rate=null;});rows[0].click_rate=0;
  orgs.push({id:'cccccccc-cccc-4ccc-8ccc-cccccccccccc',name:'Organización solo preparación'});Object.assign(rows[2],{organization_id:orgs[2].id,organization_name:orgs[2].name});
  const stage=s=>s==='running'?0:['draft','approved','scheduled'].includes(s)?1:2;
  const filtered=q=>rows.filter(r=>(!q.search||(r.name+' '+r.organization_name).toLowerCase().includes(q.search.toLowerCase()))&&(!q.organization_id||q.organization_id===r.organization_id)&&(!q.states.length||q.states.includes(r.state))).sort((a,b)=>{
    const key=q.sort.startsWith('participants')?'participants':q.sort.startsWith('clicks')?'click_rate':q.sort.startsWith('opens')?'open_rate':'created_at',asc=q.sort.endsWith('_asc')||q.sort==='oldest';
    return stage(a.state)-stage(b.state)||(a[key]===null)-(b[key]===null)||(typeof a[key]==='number'?(asc?1:-1)*(a[key]-b[key]):(asc?1:-1)*String(a[key]).localeCompare(String(b[key])))||a.id.localeCompare(b.id);
  });
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
   const u=new URL(route.request().url()),p=u.pathname,q=Object.fromEntries(u.searchParams);q.states=u.searchParams.getAll('states');const json=value=>route.fulfill({contentType:'application/json',body:JSON.stringify(value)});
   if(['fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))return route.fulfill({contentType:'text/css',body:''});
   if(u.origin!=='http://127.0.0.1:8997')throw Error('External request '+u.origin);
   if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)){const name=p==='/operator/'?'operator.html':path.basename(p);return route.fulfill({contentType:name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',name))});}
   requests.push(p);
   if(p==='/health/ready')return json({mode:'local_safe'});
   if(p==='/v1/auth/capabilities')return json({environment:'local',local_login_enabled:true});
   const user={email:'qa@example.org',role,organization_id:role==='platform_admin'?activeOrg:orgs[0].id};
   if(p==='/v1/auth/organization'||p==='/v1/auth/context/global'){activeOrg=p.endsWith('/global')?null:route.request().postDataJSON().organization_id;return json({access_token:'synthetic-token',user:{...user,organization_id:activeOrg}});}
   if(p==='/v1/auth/local-login')return json({access_token:'synthetic-token',user});
   if(p==='/v1/auth/me')return json(user);
   if(p==='/v1/auth/organizations')return json({organizations:[],selected_organization_id:null,total:0,alerts:[]});
   if(p==='/v1/operator/notifications')return json({items:[],unread_count:0});
   if(p==='/v1/operator/resources/context')return json({scope:q.scope,role,organization_id:null,content_available:true});
   if(p==='/v1/operator/resources/summary')return json({counts:{organization:2,campaign:38},campaign_states:{}});
   if(p==='/v1/operator/resources/pending')return json({items:[],total:0});
   if(p==='/v1/operator/campaign-directory'){const all=filtered(q);if(delay)await new Promise(resolve=>release=resolve);return json({items:all.slice(Number(q.offset),Number(q.offset)+Number(q.limit)),matched_total:all.length,total:38,organizations:orgs,stage_counts:{running:all.filter(r=>stage(r.state)===0).length,preparation:all.filter(r=>stage(r.state)===1).length,closed:all.filter(r=>stage(r.state)===2).length}});}
   if(p.startsWith('/v1/operator/resources/campaigns/')){const row=rows.find(r=>r.id===p.split('/').at(-1));return json({kind:'campaign',...row,metadata:{},capabilities:{},report:{available:false}});}
   if(p.startsWith('/v1/operator/resources/organizations/'))return json({kind:'organization',id:orgs[0].id,name:orgs[0].name,metadata:{},capabilities:{}});
   return json({items:[],total:0,counts:{},alerts:[]});
  });
  await page.goto('http://127.0.0.1:8997/operator/#/campaigns');await page.locator('#local-email').fill('qa@example.org');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();
  const ready=()=>page.waitForFunction(()=>document.querySelector('.campaign-table')&&document.querySelector('#navigation-results').getAttribute('aria-busy')==='false');await ready();
  const group=key=>page.locator(`[data-campaign-group="${key}"]`),wrap=key=>page.locator(`[data-campaign-scroll="${key}"]`);
  const expansion=()=>page.locator('[data-campaign-group]').evaluateAll(ns=>ns.map(n=>n.open));
  const open=async key=>{if(await group(key).getAttribute('open')===null){await group(key).locator('summary').click();await page.waitForFunction(k=>document.querySelector(`[data-campaign-group="${k}"] .campaign-row`),key);await ready();}};
  assert.deepEqual(await page.locator('[data-campaign-group]').evaluateAll(ns=>ns.map(n=>[n.dataset.campaignGroup,n.open])),[['running',true],['preparation',false],['closed',false]]);
  assert.equal(await page.locator('.campaign-row').count(),6);assert.equal(await page.locator('[data-campaign-bulk]').isVisible(),false);
  assert.ok((await page.locator('.campaign-footnote').boundingBox()).y>(await group('closed').locator('summary').boundingBox()).y);
  await page.locator('[name=organization_id]').selectOption(orgs[2].id);await ready();assert.deepEqual(await expansion(),[false,true,false]);assert.equal(await group('preparation').locator('.campaign-row').count(),1);assert.equal(await group('preparation').locator('.campaign-name').innerText(),rows[2].name);
  await page.evaluate(()=>{document.activeElement?.blur();scrollTo(0,0);});await page.screenshot({path:path.join(output,`${width}-single-preparation.png`),fullPage:true});
  await page.locator('[data-remove-campaign-filter=organization_id]').click();await ready();assert.deepEqual(await expansion(),[true,false,false]);
  await group('running').locator('[data-campaign-state-filter]').click();await page.locator('#campaign-state-filter [value=completed]').check();await page.locator('#campaign-state-filter button[type=submit]').click();await ready();assert.deepEqual(await expansion(),[false,false,true]);assert.ok((await group('closed').locator('.campaign-status').allTextContents()).every(s=>s==='Terminada'));
  await page.locator('[data-remove-campaign-filter="state:completed"]').click();await ready();assert.deepEqual(await expansion(),[true,false,false]);
  await page.locator('[name=search]').fill(rows[37].name);await page.waitForTimeout(400);await ready();assert.deepEqual(await expansion(),[false,true,false]);assert.equal(await group('preparation').locator('.campaign-row').count(),1);assert.equal(await page.locator('[name=search]').evaluate(n=>n===document.activeElement),true);
  await page.reload();await ready();assert.deepEqual(await expansion(),[false,true,false]);await group('preparation').locator('summary').click();await page.locator('[name=sort]').selectOption('participants_desc');await ready();assert.deepEqual(await expansion(),[false,false,false]);
  await page.locator('[data-clear-campaign-filters]').click();await ready();assert.deepEqual(await expansion(),[true,false,false]);
  await open('preparation');await open('closed');assert.equal(await group('preparation').locator('.campaign-row').count(),15);assert.equal(await group('closed').locator('.campaign-row').count(),15);
  await page.locator('[data-campaign-page-size]').selectOption('50');await ready();assert.equal(await page.locator('.campaign-row').count(),38);
  assert.equal(await page.locator('.campaign-row[data-campaign-row="campaign-0"] .campaign-clicks strong').innerText(),'0%');
  for(const i of [1,2,3,6])assert.equal(await page.locator(`.campaign-row[data-campaign-row="campaign-${i}"] .campaign-no-results`).innerText(),'—');
  assert.equal(await page.locator('.campaign-status.approved').first().innerText(),'Aprobada');assert.match(await page.locator('.campaign-organization').first().innerText(),/Grupo Andes · Salud/);
  const firstHead=group('running').locator('thead th').first(),top=await firstHead.boundingBox();await wrap('running').evaluate(n=>n.scrollTop=450);assert.equal(Math.round((await firstHead.boundingBox()).y),Math.round(top.y));
  const runningScroll=await wrap('running').evaluate(n=>n.scrollTop);assert.ok(runningScroll>0);await wrap('preparation').evaluate(n=>n.scrollTop=450);assert.equal(await wrap('running').evaluate(n=>n.scrollTop),runningScroll);assert.ok(await wrap('preparation').evaluate(n=>n.scrollTop)>300);
  const check=group('preparation').locator('[data-campaign-check]').nth(10);await check.check();const prepScroll=await wrap('preparation').evaluate(n=>n.scrollTop);assert.ok(prepScroll>0);assert.equal(await page.locator('[data-campaign-bulk]').isVisible(),true);
  await group('preparation').locator('summary').focus();await page.keyboard.press('Enter');assert.equal(await group('preparation').getAttribute('open'),null);await page.keyboard.press('Enter');await page.waitForTimeout(40);assert.equal(await wrap('preparation').evaluate(n=>n.scrollTop),prepScroll);assert.equal(await check.isChecked(),true);
  await page.locator('[data-clear-campaign-selection]').click();assert.equal(await page.locator('[data-campaign-bulk]').isVisible(),false);
  const filter=()=>group('running').locator('[data-campaign-state-filter]');await wrap('running').evaluate(n=>n.scrollTop=0);await filter().click();await filter().click();assert.equal(await page.locator('#campaign-state-filter').isVisible(),false);await filter().click();await page.locator('#campaign-state-filter [value=running]').check();await page.locator('#campaign-state-filter [value=completed]').check();await page.locator('#campaign-state-filter button[type=submit]').click();await ready();assert.equal(await page.locator('.org-filter-chips button').count(),3);assert.match(await filter().getAttribute('class'),/is-filtered/);
  await page.locator('[name=sort]').selectOption('clicks_desc');await ready();const rates=await group('running').locator('.campaign-clicks strong').allTextContents();assert.ok(parseFloat(rates[0])>=parseFloat(rates.at(-1)));
  await group('running').locator('[data-campaign-sort=clicks]').click();await ready();assert.equal(await page.locator('[name=sort]').inputValue(),'clicks_asc');
  await page.locator('[data-clear-campaign-filters]').click();await ready();await page.locator('[name=organization_id]').selectOption(orgs[1].id);await ready();assert.ok((await page.locator('.campaign-organization').allTextContents()).every(t=>t.includes('Delta S.A.')));
  await page.locator('[name=search]').fill('soporte');await page.waitForTimeout(400);await ready();assert.ok((await page.locator('.campaign-name').allTextContents()).every(t=>t.includes('soporte')));
  await page.locator('[data-clear-campaign-filters]').click();await ready();await page.locator('[name=search]').fill('NO MATCH');await page.waitForTimeout(400);await ready();assert.equal(await page.locator('.campaign-row').count(),0);assert.deepEqual(await expansion(),[false,false,false]);assert.equal(await page.locator('.empty-state[role=status]').isVisible(),true);assert.equal(await page.locator('[data-campaign-group]').count(),3);await page.locator('[data-clear-campaign-filters]').click();await ready();
  await page.locator('[data-campaign-page-size]').selectOption('10');await ready();await open('preparation');await page.locator('[data-select-campaign-page=preparation]').check();await page.locator('[data-campaign-next=preparation]').click();await ready();assert.match(await page.locator('[data-campaign-selected-count]').innerText(),/10 seleccionadas/);assert.equal(await group('running').locator('.campaign-row').count(),6);assert.equal(await group('preparation').locator('.campaign-row').count(),7);await group('preparation').locator('[data-campaign-check]').first().check();assert.match(await page.locator('[data-campaign-selected-count]').innerText(),/11 seleccionadas/);
  const downloadPromise=page.waitForEvent('download');await page.locator('[data-export-campaigns]').click();const download=await downloadPromise;assert.equal(download.suggestedFilename(),'hooklight-campanas.csv');
  await page.reload();await ready();assert.equal(await page.locator('[data-campaign-bulk]').isVisible(),false);assert.equal(await page.locator('[data-campaign-page-size]').inputValue(),'10');assert.equal(await group('preparation').getAttribute('open'),null);assert.equal(await group('closed').getAttribute('open'),null);
  await page.locator('[data-campaign-page-size]').selectOption('50');await ready();
  if(width===1440){await group('running').locator('.campaign-row').first().hover();await page.waitForFunction(()=>getComputedStyle(document.querySelector('.campaign-arrow a')).color==='rgb(230, 91, 8)');}
  for(const theme of ['dark','light']){
    await page.evaluate(value=>{document.documentElement.dataset.theme=value;document.documentElement.style.colorScheme=value;},theme);await wrap('running').evaluate(n=>{n.scrollTop=0;n.scrollLeft=0;});await page.waitForTimeout(250);
    const backgrounds=await page.locator('.campaign-stage').evaluateAll(ns=>ns.map(n=>getComputedStyle(n).backgroundColor));assert.equal(new Set(backgrounds).size,3);
    await page.evaluate(()=>{document.activeElement?.blur();scrollTo(0,0);});await page.screenshot({path:path.join(output,`${width}-${theme}-default.png`),fullPage:true});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await open('preparation');await open('closed');await page.evaluate(()=>{document.documentElement.dataset.theme='dark';document.documentElement.style.colorScheme='dark';});await page.waitForTimeout(250);await page.evaluate(()=>{document.activeElement?.blur();scrollTo(0,0);});await page.screenshot({path:path.join(output,`${width}-dark-expanded.png`),fullPage:true});
  await wrap('running').evaluate(n=>n.scrollLeft=n.scrollWidth);const destination=await group('running').locator('.campaign-name').first().getAttribute('href');await group('running').locator('.campaign-people').first().click();await page.waitForFunction(hash=>location.hash===hash,destination);await page.waitForFunction(()=>document.querySelector('#navigation-title').textContent!=='Cargando…');assert.ok(!(await page.locator('#navigation-title').innerText()).includes('No se pudo'));await page.evaluate(()=>location.hash='#/campaigns');await ready();
  delay=true;await page.locator('[name=organization_id]').selectOption(orgs[0].id);await page.waitForFunction(()=>document.querySelector('#navigation-results').getAttribute('aria-busy')==='true');await page.evaluate(()=>location.hash='#/search');await page.waitForTimeout(100);delay=false;release();await page.waitForTimeout(100);assert.equal(await page.locator('.campaign-table').count(),0);
  assert.deepEqual(errors,[]);checks.push(`${width}: automatic filter/search expansion and empty-group collapse, restored filters, manual override, defaults, keyboard collapse, independent group loading/pagination/scroll, sticky, selection preserved, filters/sort/CSV, tinted themes, explanatory footer, late response`);await context.close();
 }
 await fs.writeFile(path.join(output,'result.json'),JSON.stringify({status:'PASS',checks},null,2));console.log(JSON.stringify({status:'PASS',checks}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
