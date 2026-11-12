/* Read-only regression against the existing isolated campaign preview.
 * Only problem outcomes and the unavailable-module case are intercepted.
 * No business command is allowed to reach the API. */
const {chromium}=require('C:/Users/marti/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const base='http://127.0.0.1:8884',output=path.resolve(process.argv[2]||'tmp/pending-campaign-routing');
(async()=>{
 await fs.mkdir(output,{recursive:true});
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const proof=JSON.parse(await fs.readFile(path.resolve(__dirname,'../../../../prototypes/campana-detalle-20261029/qa-2027-api.json'),'utf8'));
 const report={checks:[],errors:[],blocked_business_writes:[],screenshots:[],synthetic_cases:['pending entry for existing QA campaign','problem outcomes','campaign module unavailable']};
 try{
  for(const width of [1440,390,320])for(const theme of ['dark','light']){
   const context=await browser.newContext({viewport:{width,height:1000},reducedMotion:'reduce'});
   const login=await context.request.post(base+'/v1/auth/local-login',{data:{email:'campaign-preview@example.com',password:'RevisionLocal2026!',context:'global'}});
   assert.equal(login.status(),200,'isolated preview login');const {access_token:token}=await login.json();
   const source=await context.request.get(base+'/v1/operator/resources/campaigns/'+encodeURIComponent(proof.campaign_id)+'?scope=global',{headers:{Authorization:'Bearer '+token}});
   assert.equal(source.status(),200);const campaign=await source.json();
   await context.addInitScript(({token,theme})=>{if(location.protocol==='http:'){sessionStorage.setItem('hooklight_operator_token',token);localStorage.setItem('hooklight_operator_theme',theme);}}, {token,theme});
   const page=await context.newPage();let problem=null,unavailable=false;
   page.on('pageerror',e=>report.errors.push(e.message));
   await page.route('**/*',route=>{
    const req=route.request(),u=new URL(req.url());
    if(u.origin!==base)return route.abort();
    if(['POST','PUT','PATCH','DELETE'].includes(req.method())&&!u.pathname.startsWith('/v1/auth/')){report.blocked_business_writes.push(u.pathname);return route.abort();}
    if(u.pathname==='/v1/operator/resources/pending')return route.fulfill({contentType:'application/json',body:JSON.stringify({items:[{...campaign,campaign_id:campaign.id,...(problem&&problem!=='empty'?{reason:'live_test_attention',state:problem==='accepted_unconfirmed'?problem:'failed_or_uncertain'}:{reason:'campaign_schedule_review'}),waiting_since:'2026-10-29T12:00:00Z'}],total:1,next_cursor:null})});
    if(problem&&u.pathname.endsWith('/execution'))return route.fulfill({contentType:'application/json',body:JSON.stringify({items:problem==='empty'?[]:[{state:problem,updated_at:'2026-10-30T12:00:00Z'}]})});
    if(unavailable&&u.pathname.endsWith('/detail'))return route.fulfill({status:404,contentType:'application/json',body:JSON.stringify({detail:'El panel todavía no está instalado'})});
    return route.continue();
   });
   const ready=()=>page.waitForFunction(()=>document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');
   async function go(hash){const expected=hash.replace('?tab=review&stage=config','').replace('?tab=review&stage=emails','?tab=content').replace('?tab=review&stage=schedule','?tab=schedule');await page.evaluate(hash=>location.hash=hash,hash);await page.waitForFunction(hash=>location.hash===hash&&document.querySelector('#navigation-panel')?.dataset.route===hash&&document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false',expected);}
   async function shot(name){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'horizontal overflow '+name+' '+width);await page.evaluate(()=>{document.activeElement?.blur();scrollTo(0,0);});const file=`${width}-${theme}-${name}.png`;await page.screenshot({path:path.join(output,file),fullPage:true});report.screenshots.push(file);}
   await page.goto(base+'/operator/#/review?type=campaigns');await ready();
   const card=page.locator('.pending-card[href^="#/campaigns/"]:not([href*="problem"])').first();await card.waitFor();
   const campaignHash=await card.getAttribute('href'),cid=decodeURIComponent(campaignHash.split('/campaigns/')[1].split('?')[0]);
   assert(!campaignHash.includes('tab=review'));await card.click();await page.locator('#campaign-tab-summary[aria-selected=true]').waitFor();
   assert.equal(await page.locator('.pending-review-tabs').count(),0);await shot('resumen');
   for(const [stage,tab] of [['config','summary'],['emails','content'],['schedule','schedule']]){
    await go(`#/campaigns/${encodeURIComponent(cid)}?tab=review&stage=${stage}`);
    await page.locator(`#campaign-tab-${tab}[aria-selected=true]`).waitFor();
    assert(!page.url().includes('stage='));assert.equal(await page.locator('.pending-review-tabs').count(),0);
    await page.reload();await page.locator(`#campaign-tab-${tab}[aria-selected=true]`).waitFor();await ready();
    if(tab==='content')assert.equal(await page.locator('.campaign-detail .batch').count(),1);
    if(tab==='schedule')assert.equal(await page.locator('[data-action=approve-schedule]').count(),1);
    await shot(stage);
   }
   await go(`#/campaigns/${encodeURIComponent(cid)}?tab=review`);await page.locator('#campaign-tab-review[aria-selected=true]').waitFor();
   await go(`#/campaigns/${encodeURIComponent(cid)}?tab=content`);
   const email=page.locator('.campaign-detail .row').filter({hasText:'✓ Aprobado'}).locator('[data-action^="email:"]').first();await email.waitFor();await email.click();
   await page.waitForURL(/#\/emails\//);await ready();
   try{await page.locator('.is-email-detail .email-content').waitFor({timeout:8000});}catch(error){await page.screenshot({path:path.join(output,'failure.png'),fullPage:true});console.error((await page.locator('#navigation-panel').innerText()).slice(-2500));throw error;}
   assert.match(page.url(),/#\/emails\//);
   await page.locator('[data-review-artifact]').first().waitFor();await shot('correo-individual');
   await page.getByRole('link',{name:'← Volver a Contenido',exact:true}).click();await page.locator('#campaign-tab-content[aria-selected=true]').waitFor();
   for(const state of ['uncertain','failed','accepted_unconfirmed','empty']){
    problem=state;
    if(state!=='empty'){await go('#/review?type=campaigns');await page.locator('.pending-card[href*="tab=problem"]').click();await ready();}
    else await go(`#/campaigns/${encodeURIComponent(cid)}?tab=problem`);
    await page.locator('.send-problem-detail').waitFor();assert.equal(await page.locator('#navigation-title').innerText(),'Envío con problema');
    assert.match(await page.locator('.send-problem-detail').innerText(),/No se reintenta desde esta ficha/);
    assert.equal(await page.locator('.send-problem-detail button').count(),0);
    assert.equal(await page.getByRole('link',{name:'Ver campaña',exact:true}).count(),1);
    const evidence=page.getByRole('link',{name:'Ver evidencia',exact:true});assert((await evidence.getAttribute('href')).includes('campaign='+encodeURIComponent(cid)));
    if(state==='uncertain'){
     await shot('envio-con-problema');await evidence.click();await page.locator('.activity-filters').waitFor();await ready();
     assert.equal(await page.locator('.activity-filters [name=campaign]').inputValue(),cid);
    }
    if(state!=='uncertain'){await page.getByRole('link',{name:'Ver campaña',exact:true}).click();await page.locator('#campaign-tab-summary[aria-selected=true]').waitFor();}
    await go(`#/campaigns/${encodeURIComponent(cid)}?tab=content`);await page.locator('#campaign-tab-content[aria-selected=true]').waitFor();
   }
   problem=null;unavailable=true;await go(`#/campaigns/${encodeURIComponent(cid)}`);
   await page.getByRole('heading',{name:'Panel de campaña no disponible'}).waitFor();assert.equal(await page.locator('.pending-review-tabs').count(),0);
   report.checks.push({width,theme,status:'PASS',real_api_reads:true,legacy_destinations:3,individual_editor:true,problem_states:4,no_old_wizard:true});
   await context.close();
  }
  assert.deepEqual(report.errors,[]);assert.deepEqual(report.blocked_business_writes,[]);report.status='PASS';
 }finally{await browser.close();await fs.writeFile(path.join(output,'evidence.json'),JSON.stringify(report,null,2));}
 console.log(JSON.stringify({status:report.status,cases:report.checks.length,screenshots:report.screenshots.length,business_writes:report.blocked_business_writes.length}));
})().catch(e=>{console.error(e);process.exitCode=1;});
