const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Full existing Operator panel, synthetic API only, all other traffic blocked. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { randomUUID } = require('node:crypto');

(async () => {
  const output = process.argv[2];
  await fs.mkdir(output,{recursive:true});
  const browser = await chromium.launch({headless:true,channel:'msedge'});
  const checks=[];
  try {
    for (const width of [1440,390]) {
      const context=await browser.newContext({viewport:{width,height:width===390?844:1000}});
      const page=await context.newPage();
      const errors=[],unexpected=[],receipts=new Map();
      let loseResponse=false, expectedFailure=false, hasThird=false, version=4, effective=null, posts=0;
      const org={organization_id:randomUUID(),organization_name:'Institución sintética',classification:'operational',archived:false};
      const other={...org,organization_id:randomUUID(),organization_name:'Organización B'};
      let user={email:'fixture@example.com',...org,role:'approver'};
      const email=randomUUID(),ids=[randomUUID(),randomUUID(),randomUUID()], decisions=new Map();
      const artifacts=number=>[{artifact_id:randomUUID(),recipient:{participant_id:randomUUID(),address:'mesa@example.com',recipient_type:'shared_mailbox',shared_mailbox_label:'Mesa institucional'},content:{subject:`Recibo disponible ${number}`,sender_name:'Equipo de formación',sender_email:'formacion@example.com',
        html_body:'<html><head></head><body><h1>Recibo disponible</h1><p>Información para la mesa institucional.</p><img src="http://callback.invalid/pixel"><a href="http://callback.invalid/click">Documento</a><script>fetch("http://callback.invalid/script")</script></body></html>',
        landing_html:'<html><body><h1>Señales para revisar</h1><form action="http://callback.invalid/form"><input type="password"></form></body></html>'}}];
      const docs=ids.map((id,i)=>({revision_id:id,number:i+1,origin:'offline_fallback',artifacts:artifacts(i+1)}));
      const rows=()=>docs.slice(0,hasThird?3:2).map(doc=>({id:randomUUID(),model_kind:'domain_v1',email_id:email,email_name:'Acceso al portal',revision_id:doc.revision_id,revision_number:doc.number,revision_hash:'a'.repeat(64)}));
      const effect=()=>({approval:effective,revision_id:effective?.revision_id,usable:Boolean(effective),reason:null,execution_enabled:false});
      page.on('pageerror',error=>errors.push(error.message));
      page.on('console',msg=>{if(msg.type()==='error'&&!expectedFailure) errors.push(msg.text());});
      await context.addInitScript(()=>{if(window===window.top)sessionStorage.setItem('hooklight_operator_token','synthetic-browser-fixture');});
      await page.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
        const url=new URL(route.request().url());
        const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        if(url.origin!=='http://127.0.0.1:8997'){unexpected.push(url.href);return route.abort();}
        if(url.pathname==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(url.pathname)){
          const file=url.pathname==='/operator/'?'operator.html':path.basename(url.pathname);
          return route.fulfill({contentType:file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',file))});
        }
        if(url.pathname==='/health/ready')return json({status:'ready',mode:'local_safe'});
        if(url.pathname==='/v1/auth/capabilities')return json({local_login_enabled:true});
        if(url.pathname==='/v1/auth/me')return json(user);
        if(url.pathname==='/v1/auth/organizations')return json({organizations:[org,other],selected_organization_id:user.organization_id,selected_organization:user,total:2,offset:0,limit:50,alerts:[]});
        if(url.pathname==='/v1/auth/organization'){user={...user,...other};return json({user,access_token:'synthetic-other'});}
        if(url.pathname==='/v1/operator/overview')return json({counts:{},guard:{}});
        if(url.pathname.endsWith('/campaign-options'))return json({authorizations:[]});
        if(url.pathname.endsWith('/campaigns'))return json({items:[],has_more:false});
        if(url.pathname.endsWith('/drafts'))return json({items:rows()});
        if(url.pathname.endsWith('/reviews'))return json({email:{email_id:email,name:'Acceso al portal',version},items:[...decisions.values()],effective:effect()});
        if(url.pathname.endsWith('/preview')){
          const id=url.pathname.split('/').at(-2),doc=docs.find(item=>item.revision_id===id);
          return json({email:{email_id:email,name:'Acceso al portal',version},revision:{revision_id:id,document:doc,content_hash:'a'.repeat(64),recipient_set:{document:{version:1}}},latest_revision:{number:hasThird?3:2},decision:decisions.get(id),effective:effect(),can_approve:user.role==='approver',can_review:user.role==='approver'});
        }
        if(url.pathname.endsWith('/review')){
          posts++; const payload=route.request().postDataJSON(),id=url.pathname.split('/').at(-2);
          let result=receipts.get(payload.idempotency_key);
          if(!result){
            if(user.role!=='approver')return json({detail:'No tenés permiso'},403);
            if(payload.expected_version!==version)return json({detail:'El correo cambió; revisá nuevamente'},409);
            version++;effective={review_id:randomUUID(),revision_id:id,decision:payload.decision,reviewed_at:new Date().toISOString()};decisions.set(id,effective);
            result={approval:effective,email_version:version,effective:effect(),execution_enabled:false};receipts.set(payload.idempotency_key,result);
          }
          if(loseResponse){loseResponse=false;return route.abort('failed');}
          return json(result);
        }
        unexpected.push(url.pathname);return json({});
      });
      async function load(){await page.locator('#draft-campaign-id').fill('campaña-sintética');await page.locator('#draft-search button[type="submit"], #draft-search button:not([type])').click();await page.locator('.revision-review-card').waitFor();}
      async function openDrafts(){if(width===390)await page.locator('#menu-button').click();await page.locator('.nav-item[data-section="drafts"]').click();}
      await page.goto('http://127.0.0.1:8997/operator/');
      await openDrafts();await load();
      assert.equal(posts,0);assert.equal(await page.locator('.draft-check').count(),0);
      await page.getByRole('button',{name:'Revisar contenido y hash'}).click();
      await page.getByRole('button',{name:'Aprobar revisión 2',exact:true}).waitFor();
      assert.match(await page.locator('[data-review-preview]').innerText(),/Visualizando revisión 2/);
      assert.equal(posts,0);
      assert.equal(await page.locator('[data-review-preview] iframe').first().getAttribute('sandbox'),'');
      const previewDoc=await page.locator('[data-review-preview] iframe').first().getAttribute('srcdoc');
      assert(!previewDoc.includes('callback.invalid'));assert(!previewDoc.includes('<script'));
      await page.getByRole('button',{name:'Aprobar revisión 2',exact:true}).click();
      await page.locator('#action-input').fill('Contenido revisado');
      await page.getByRole('button',{name:'Aprobar esta revisión',exact:true}).click();
      await page.getByText('Decisión registrada: Aprobado. Ejecución sin seleccionar.',{exact:true}).waitFor();
      assert.equal(posts,1);assert.equal(effective.revision_id,ids[1]);
      hasThird=true;version++;await load();
      await page.getByRole('button',{name:'Revisar contenido y hash'}).click();
      await page.getByRole('button',{name:'Aprobar revisión 3',exact:true}).waitFor();
      assert.match(await page.locator('[data-effective-summary]').innerText(),/revisión 2/);
      assert.match(await page.locator('[data-review-preview]').innerText(),/Visualizando revisión 3/);
      assert.equal(effective.revision_id,ids[1]);
      assert.equal(await page.locator('#draft-list').isVisible(),false);
      await page.locator('[data-review-preview] iframe').first().contentFrame().getByRole('heading',{name:'Recibo disponible'}).waitFor();
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:path.join(output,`b07-${width}.png`),fullPage:true});
      await page.locator('[data-review-preview] iframe').first().scrollIntoViewIfNeeded();
      await page.locator('[data-review-preview] iframe').first().contentFrame().getByRole('heading',{name:'Recibo disponible'}).waitFor();
      await page.screenshot({path:path.join(output,`b07-${width}-preview.png`)});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      // Resume interaction after the capture in a fresh document. Chromium's
      // sandboxed-frame screenshot can retain stale pointer coordinates.
      await page.reload();await openDrafts();await load();await page.getByRole('button',{name:'Revisar contenido y hash'}).click();
      await page.getByRole('button',{name:'Aprobar revisión 3',exact:true}).waitFor();assert.equal(posts,1);
      // Lost response persists one key even across a browser reload.
      expectedFailure=true;loseResponse=true;
      await page.getByRole('button',{name:'Aprobar revisión 3',exact:true}).click();
      try {await page.locator('#action-dialog[open]').waitFor({timeout:3000});} catch(error){
        await page.screenshot({path:path.join(output,`diagnostic-${width}.png`)});
        throw new Error(JSON.stringify({errors,global:await page.locator('#global-message').innerText(),message:await page.locator('[data-review-message]').innerText(),button:await page.locator('[data-review-decision="approved"]').evaluate(node=>({disabled:node.disabled,html:node.outerHTML})),original:error.message}));
      }
      await page.locator('#action-input').fill('Revisión nueva');await page.getByRole('button',{name:'Aprobar esta revisión',exact:true}).click();
      await page.getByRole('button',{name:'Reintentar la misma decisión'}).waitFor();
      const receiptCount=receipts.size;
      await page.reload();await openDrafts();await load();await page.getByRole('button',{name:'Revisar contenido y hash'}).click();
      await page.getByRole('button',{name:'Reintentar la misma decisión'}).click();
      await page.getByText('Decisión registrada: Aprobado. Ejecución sin seleccionar.',{exact:true}).waitFor();
      assert.equal(receipts.size,receiptCount);expectedFailure=false;
      // Managers see content/authority but do not get approval controls.
      user={...user,role:'campaign_manager'};await page.reload();await openDrafts();await load();await page.getByRole('button',{name:'Revisar contenido y hash'}).click();
      await page.getByText('Visualizando revisión 3',{exact:true}).waitFor();
      assert.equal(await page.locator('[data-review-decision]').count(),0);
      await page.locator('#organization-select').selectOption(other.organization_id);
      await page.waitForFunction(()=>document.querySelector('#revision-review-list').hidden);
      assert.equal(await page.locator('#revision-review-list iframe').count(),0);
      assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
      checks.push(`${width}: version/hash/approved_vs_viewed, no implicit POST, isolated preview, response-loss replay, manager controls, context cleared, no overflow/errors/external requests`);
      await context.close();
    }
    console.log(JSON.stringify({checks,passed:checks.length,external_requests:0,real_mutations:0}));
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
