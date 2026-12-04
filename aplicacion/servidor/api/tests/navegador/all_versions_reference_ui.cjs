/* Actual review controller; paged synthetic versions; no mutation endpoints. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:width===390?844:1000}}),page=await context.newPage(),external=[];
  await page.route('**/*',route=>{if(route.request().url()==='http://127.0.0.1:8996/')return route.fulfill({contentType:'text/html',body:'<main><div id="workspace"></div></main>'});external.push(route.request().url());return route.abort();});
  await page.goto('http://127.0.0.1:8996/');await page.addStyleTag({content:'body{font-family:Arial;margin:20px}select,iframe{max-width:100%}iframe{width:100%;height:240px}pre,code,p{overflow-wrap:anywhere}'});
  await page.addScriptTag({path:path.join(__dirname,'../../app/static/revision-review.js')});
  await page.evaluate(async()=>{
   window.calls=[];window.controllerErrors=[];window.deferOne=false;window.releaseOne=null;
   window.HooklightNavigation={href:r=>'#/revisions/'+r.id};
   const docs=[1,2,3].map(n=>({revision_id:'r'+n,number:n,document:{number:n,artifacts:[{artifact_id:'a'+n,recipient:{address:'fixture@example.org',recipient_type:'shared_mailbox',shared_mailbox_label:'Finanzas'},content:{subject:'Asunto versión '+n,sender_name:'ARCA · Notificaciones',sender_email:'no-reply@mg.hooklight.org',html_body:'<html><body><h1>Contenido versión '+n+'</h1><a href="{{TRACKING_LINK}}">Consultar</a><img src="{{OPEN_PIXEL}}"></body></html>',landing_html:'<html><body>Educación</body></html>'}}]},content_hash:String(n).repeat(64),captured_at:'2026-10-09T12:00:00Z'}));
   const reference={status:'available',brand:'ARCA',checked_at:'2026-10-09T12:00:00Z',sources:[{url:'https://www.arca.gob.ar/',title:'ARCA · fuente pública',sha256:'a'.repeat(64)}]};
   docs[2].generation_info={artifacts:{a3:{context_trace:{local_context:{organization:'Organización fixture',sector:'Transporte',recipient_area:'Administración',recipient_role:'Equipo',scenario_used:'Aviso ARCA',declared_systems:[{name:'ARCA'}]},simulated_identity:{basis:'Sistema autorizado'},policy_version:'v2',provider_payload_hash:'a'.repeat(64),provider_payload:{},brand_reference:reference}}}};
   const api=async(p,options={})=>{calls.push({path:p,method:options.method||'GET'});if(options.method&&options.method!=='GET')throw Error('Viewing cannot mutate');const u=new URL(p,'http://fixture'),parts=u.pathname.split('/');
    if(u.pathname.endsWith('/revisions')){const start=Number(u.searchParams.get('offset'));return {items:docs.slice(start,start+2),has_more:start+2<docs.length};}
    if(u.pathname.endsWith('/reviews'))return {items:[],has_more:false};
    if(u.pathname.endsWith('/preview')){const id=parts.at(-2);if(id==='r1'&&deferOne)await new Promise(resolve=>releaseOne=resolve);const doc=docs.find(d=>d.revision_id===id);return {email:{email_id:'e',campaign_id:'c'},revision:doc,latest_revision:{id:'r3',number:3},decision:{decision:{r1:'correction_requested',r2:'approved',r3:'pending'}[id]},effective:{approval:null},can_review:false,can_approve:false};}
    return docs.find(d=>d.revision_id===parts.at(-1));};
   const controller=createRevisionReviewController({api,context:()=>({token:'fixture',user:{email:'fixture@example.org',organization_id:'o',role:'platform_admin'}}),ask:()=>{throw Error('Viewing cannot approve');},escapeHtml:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),statusLabel:s=>({pending:'Pendiente',approved:'Aprobado',correction_requested:'Requiere corrección'})[s],onError:e=>controllerErrors.push(e.message),host:document.getElementById('workspace')});
   await controller.loadSingle('c','e',null,'r3',3);
  });
  const select=page.locator('[data-review-revision]');assert.deepEqual(await select.locator('option').allTextContents(),['Versión 1','Versión 2','Versión 3 · Actual']);assert.equal(await select.inputValue(),'r3');assert.equal(await page.locator('.version-history').getAttribute('open'),null);
  assert.ok((await page.locator('[data-review-preview]').innerText()).includes('Versión actual · Versión 3'));
  await select.selectOption('r1');await page.getByText('Requiere corrección',{exact:false}).waitFor();assert.ok((await page.locator('[data-review-preview]').innerText()).includes('Versión histórica · Versión 1'));
  await select.selectOption('r2');await page.getByText('Aprobado',{exact:false}).waitFor();
  await select.selectOption('r3');await page.locator('.brand-reference-evidence').waitFor();await page.locator('.brand-reference-evidence summary').click();assert.ok((await page.locator('.brand-reference-evidence').innerText()).includes('composición original'));
  await page.screenshot({path:path.join(output,'all-versions-'+width+'.png'),fullPage:true});
  await page.evaluate(()=>deferOne=true);await select.selectOption('r1');await page.waitForFunction(()=>typeof releaseOne==='function');await select.selectOption('r2');await page.getByText('Aprobado',{exact:false}).waitFor();await page.evaluate(()=>releaseOne());await page.waitForTimeout(50);
  assert.ok((await page.locator('[data-artifact-sender]').innerText()).includes('Asunto versión 2'));assert.equal(await select.inputValue(),'r2');
  const calls=await page.evaluate(()=>window.calls);assert.equal(calls.filter(c=>c.method!=='GET').length,0);assert.equal(calls.filter(c=>c.path.includes('/revisions?')).length,2);assert.deepEqual(await page.evaluate(()=>controllerErrors),[]);assert.deepEqual(external,[]);
  checks.push({width,all_paged_versions_without_opening_history:true,default_latest:true,historical_status:true,no_mutations:true,stale_response_discarded:true,reference_sources_visible:true});await context.close();
 }}finally{await browser.close();}await fs.writeFile(path.join(output,'all-versions-ui.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(e=>{console.error(e);process.exit(1);});
