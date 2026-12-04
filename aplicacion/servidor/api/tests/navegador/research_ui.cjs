/* Actual controllers, isolated synthetic API; no real generation or send. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390]){
  const ctx=await browser.newContext({viewport:{width,height:width===390?844:1000}}),page=await ctx.newPage(),external=[];
  await page.route('**/*',r=>{if(r.request().url()==='http://127.0.0.1:8997/')return r.fulfill({contentType:'text/html',body:'<main><div id="flow"></div><div id="review"></div></main>'});external.push(r.request().url());return r.abort();});
  await page.goto('http://127.0.0.1:8997/');await page.addStyleTag({path:path.join(__dirname,'../../app/static/operator.css')});
  await page.addScriptTag({path:path.join(__dirname,'../../app/static/operator-flow.js')});await page.addScriptTag({path:path.join(__dirname,'../../app/static/revision-review.js')});
  await page.evaluate(async()=>{
   const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
   window.calls=[];window.errors=[];window.saved=0;window.HooklightNavigation={href:r=>'#/revisions/'+r.id};
   const reference={reference_id:'case',documented_brand:'AFIP',country:'Argentina',title:'Aviso tributario documentado',summary:'Caso histórico con aviso tributario.',verification:'documented',visual_evidence:'unavailable',
    sources:[{url:'https://www.welivesecurity.com/research/',final_url:'https://www.welivesecurity.com/research/',title:'Reporte ESET',publisher:'ESET',published_on:null,retrieved_at:'2026-10-09T12:00:00Z',content_sha256:'a'.repeat(64),excerpt:'Aviso tributario.'}],
    features:[{key:'scenario',kind:'scenario',description:'Aviso tributario'}]};
   const research={brand_id:'brand',reference,reference_hash:'a'.repeat(64),reason:'Caso documentado',basis:'documented_case'};
   const docs=[1,2,3].map(n=>({revision_id:'r'+n,number:n,document:{number:n,artifacts:[{artifact_id:'a'+n,recipient:{address:'fixture@example.org'},content:{subject:'Asunto '+n,sender_name:'ARCA · Notificaciones',sender_email:'no-reply@mg.hooklight.org',html_body:'<html><body>Aviso tributario<a href="{{TRACKING_LINK}}">Consultar</a><img src="{{OPEN_PIXEL}}"></body></html>',landing_html:'<html><body>Educación</body></html>'}}]},content_hash:String(n).repeat(64),captured_at:'2026-10-09T12:00:00Z'}));
   docs[1].generation_info={artifacts:{a2:{research_evidence:{basis:'generic_educational',generation_mode:'offline',reason:'Generación local',template_id:'local_fallback',template_version:1,revision_id:'r2'}}}};
   docs[2].generation_info={artifacts:{a3:{research_evidence:{basis:'documented_case',generation_mode:'online',brand_name:'ARCA',reason:'Características recreadas',template_id:'administrative',template_version:1,revision_id:'r3',reference_snapshot:reference,reference_hash:'a'.repeat(64),adaptations:[{feature_key:'scenario',component:'body',action:'recreated',explanation:'Aviso contextualizado',rendered_excerpt:'Aviso tributario'}]}}}};
   const api=async(p,o={})=>{calls.push({path:p,method:o.method||'GET',body:o.body?JSON.parse(o.body):null});
    if(o.method==='POST'){if(p.endsWith('/research'))return research;return {review:'unreviewed'};}
    if(p.endsWith('/research'))return {brands:[{brand_id:'brand',name:'ARCA'}],research:null};
    if(p.endsWith('/recipients'))return {email:{version:2},counts:{assigned_recipients:1},recipient_set:{document:{recipient_set_id:'set',version:1},content_hash:'b'.repeat(64)}};
    if(p.includes('/revisions?')){const start=Number(new URL(p,'http://fixture').searchParams.get('offset'));return {items:docs.slice(start,start+2),has_more:start+2<3};}
    if(p.includes('/reviews?'))return {items:[],has_more:false};
    if(p.endsWith('/preview')){const id=p.split('/').at(-2),doc=docs.find(d=>d.revision_id===id);return {email:{email_id:'e',campaign_id:'c'},revision:doc,latest_revision:{id:'r3',number:3},effective:{approval:null},can_review:false};}
    return docs.find(d=>d.revision_id===p.split('/').at(-1));};
   const context=()=>({token:'fixture',user:{email:'fixture@example.org',organization_id:'o',role:'campaign_manager'}});
   window.flow=createOperatorFlow({api,context,escapeHtml:E,ask:async()=>'',onSaved:async()=>saved++});
   await flow.generation(document.getElementById('flow'),{id:'e',campaign_id:'c',metadata:{revision_count:3,latest_revision_id:'r3'}},true);
   window.review=createRevisionReviewController({api,context,ask:async()=>'',escapeHtml:E,statusLabel:s=>s,onError:e=>errors.push(e.message),host:document.getElementById('review')});
   await review.loadSingle('c','e',null,'r3',3);
  });
  const select=page.locator('[data-review-revision]');assert.equal(await select.locator('option').count(),3);
  assert.ok((await page.locator('.research-evidence').innerText()).includes('Basado en caso documentado'));
  await page.getByText('Fuentes del caso (1)',{exact:true}).click();assert.ok((await page.locator('.research-evidence').innerText()).includes('Fecha no verificada'));
  await select.selectOption('r1');await page.getByText('Sin referencia documentada registrada en esta versión.',{exact:true}).waitFor();
  await select.selectOption('r2');await page.getByText('Escenario educativo genérico',{exact:true}).waitFor();
  await select.selectOption('r3');await page.getByText('Características utilizadas en esta versión',{exact:true}).click();assert.ok((await page.locator('.research-evidence').innerText()).includes('Aviso contextualizado'));
  await page.locator('[data-research-brand]').selectOption('brand');await page.locator('[data-research]').click();await page.getByText('Caso encontrado:',{exact:false}).waitFor();
  await page.locator('[data-generate]').click();await page.waitForFunction(()=>saved===1);
  let commands=await page.evaluate(()=>calls.filter(c=>c.method==='POST'));assert.equal(commands.length,2);assert.equal(commands[1].body.reference_id,null);assert.equal(commands[1].body.generation_strategy,'online');
  await page.locator('[data-generation-mode]').selectOption('offline');assert.equal(await page.locator('[data-research]').isDisabled(),true);
  await page.locator('[data-generate]').click();await page.waitForFunction(()=>saved===2);commands=await page.evaluate(()=>calls.filter(c=>c.method==='POST'));
  assert.equal(commands[2].body.generation_strategy,'offline');assert.equal(commands[2].body.reference_id,null);assert.equal(commands[2].body.required_provider,undefined);
  assert.equal(commands.filter(c=>c.path.endsWith('/research')).length,1);assert.deepEqual(external,[]);assert.deepEqual(await page.evaluate(()=>errors),[]);
  await page.frameLocator('iframe').first().getByText('Aviso tributario',{exact:false}).waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:path.join(output,'research-'+width+'.png'),fullPage:true});checks.push({width,all_versions:true,historical_without_attribution:true,documented_sources_adaptation:true,explicit_online_offline:true,no_external_requests:true});await ctx.close();
 }}finally{await browser.close();}await fs.writeFile(path.join(output,'research-ui.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(e=>{console.error(e);process.exit(1);});
