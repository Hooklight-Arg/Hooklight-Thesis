const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Actual Operator UI, fully intercepted synthetic API, no external traffic. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {randomUUID}=require('node:crypto');

(async()=>{
  const output=process.argv[2];await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,channel:'msedge'});const checks=[];
  try{
    for(const width of [1440,390]){
      const context=await browser.newContext({viewport:{width,height:width===390?844:1000},timezoneId:'Asia/Tokyo'});
      const page=await context.newPage();const errors=[],unexpected=[],posts=[],receipts=new Map();
      let loseResponse=true,stale=false,version=2;
      const org=randomUUID(),emailA=randomUUID(),emailB=randomUUID(),emailC=randomUUID(),selection=randomUUID();
      const user={email:'gestor@example.com',role:'approver',organization_id:org,organization_name:'Institución de prueba'};
      const items=[{email_id:emailA,name:'Acceso al portal',recipient_count:1},{email_id:emailC,name:'Recibo disponible',recipient_count:1}];
      const schedule={schema_version:'hooklight.schedule.v1',selection_id:selection,selection_version:2,selection_hash:'a'.repeat(64),
        schedule_id:randomUUID(),version:2,items:[{email_id:emailA,sequence_number:1,scheduled_at:'2026-10-08T10:00:00-03:00'},
          {email_id:emailC,sequence_number:2,scheduled_at:'2026-10-09T15:00:00-03:00'}]};
      page.on('pageerror',e=>errors.push(e.message));
      await context.addInitScript(()=>sessionStorage.setItem('hooklight_operator_token','synthetic-b09'));
      await context.route('**/*',async route=>{
    if(await serveTestAsset(route)) return;
        const url=new URL(route.request().url()),json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        if(url.origin!=='http://127.0.0.1:8997'){unexpected.push(url.href);return route.abort();}
        if(url.pathname==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(url.pathname)){
          const file=url.pathname==='/operator/'?'operator.html':path.basename(url.pathname);
          return route.fulfill({contentType:file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',file))});
        }
        if(url.pathname==='/health/ready')return json({status:'ready',mode:'local_safe'});
        if(url.pathname==='/v1/auth/capabilities')return json({local_login_enabled:true});
        if(url.pathname==='/v1/auth/me')return json(user);
        if(url.pathname==='/v1/auth/organizations')return json({organizations:[{id:org,name:user.organization_name}],selected_organization_id:org,selected_organization:user,total:1,offset:0,limit:50,alerts:[]});
        if(url.pathname==='/v1/operator/overview')return json({counts:{},guard:{}});
        if(url.pathname.endsWith('/campaign-options'))return json({authorizations:[]});
        if(url.pathname.endsWith('/campaigns'))return json({items:[{id:'synthetic-campaign',name:'Concientización Octubre 2026',status:'draft'}],has_more:false});
        if(url.pathname.endsWith('/execution-selection'))return json({selection:{selection_id:selection,version:2,content_hash:'a'.repeat(64)},usable:!stale,items,blockers:stale?[{reason:'Cambió la aprobación; confirmá una selección nueva.'}]:[]});
        if(url.pathname.endsWith('/schedule'))return json({requires_manifest:true,expected_version:version,campaign_name:'Concientización Octubre 2026',schedule,items,blockers:[],usable:true});
        if(url.pathname.endsWith('/schedule/preview')){
          const payload=route.request().postDataJSON();assert(!('emails_per_participant'in payload));assert(!('email_ids'in payload));assert(!('timezone'in payload));
          return json({model:'domain_v1',campaign_name:'Concientización Octubre 2026',expected_version:version,preview_hash:'b'.repeat(64),schedule:{...schedule,version:version+1},items:items.map(i=>({...i,scheduled_count:i.recipient_count})),counts:{sent:0}});
        }
        if(url.pathname.endsWith('/schedule/confirm')){
          const payload=route.request().postDataJSON();posts.push(payload);
          if(stale)return json({detail:'Cambió la selección; revisá la agenda.'},409);
          let result=receipts.get(payload.idempotency_key);
          if(!result){version++;result={model:'domain_v1',campaign_name:'Concientización Octubre 2026',expected_version:version,schedule:{...schedule,version},items,counts:{sent:0},execution_enabled:false};receipts.set(payload.idempotency_key,result);}
          if(loseResponse){loseResponse=false;return route.abort('failed');}
          return json(result);
        }
        if(url.pathname.endsWith('/execution/preview'))return json({schedule_id:schedule.schedule_id,schedule_version:2,schedule_hash:'b'.repeat(64),selection_id:selection,selection_hash:'a'.repeat(64),expected_version:2,preview_hash:'c'.repeat(64),items,scheduled_deliveries:2,first_email_at:schedule.items[0].scheduled_at,last_email_at:schedule.items[1].scheduled_at});
        if(url.pathname.endsWith('/activate')){
          const payload=route.request().postDataJSON();posts.push(payload);
          assert.equal(payload.confirmation,'ACTIVAR');assert.equal(payload.schedule_id,schedule.schedule_id);assert.equal(payload.schedule_version,2);
          assert(!('subject' in payload)&&!('recipient' in payload));
          if(!receipts.has(payload.idempotency_key))receipts.set(payload.idempotency_key,{status:'running',model:'domain_v1',local_delivery:'idle'});
          if(loseResponse){loseResponse=false;return route.abort('failed');}
          return json(receipts.get(payload.idempotency_key));
        }
        unexpected.push(url.pathname);return json({});
      });
      await page.goto('http://127.0.0.1:8997/operator/');
      await page.locator('#schedule-campaign-id option[value="synthetic-campaign"]').waitFor({state:'attached'});
      if(width===390)await page.locator('#menu-button').click();
      await page.locator('.nav-item[data-section="schedule"]').click();
      await page.locator('#schedule-campaign-id').selectOption('synthetic-campaign');
      await page.locator('#manifest-schedule-period').waitFor({state:'visible'});
      assert(await page.locator('#activate-campaign').isEnabled());
      assert.equal(posts.length,0);
      await page.locator('#activate-campaign').click();
      await page.locator('#action-description').waitFor({state:'visible'});
      const summary=await page.locator('#action-description').innerText();
      assert(summary.includes('Acceso al portal')&&summary.includes('Recibo disponible')&&summary.includes('10:00')&&summary.includes('15:00')&&summary.includes('Mailpit'));
      assert(!summary.includes(emailB)&&!summary.includes(emailA));
      await page.screenshot({path:path.join(output,`confirmation-${width}.png`),fullPage:true});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await page.locator('#confirm-action').click();
      await page.waitForFunction(()=>document.querySelector('#global-message').textContent.includes('fetch')||document.querySelector('#global-message').textContent.includes('Failed'));
      await page.locator('#activate-campaign').click();await page.locator('#confirm-action').click();
      await page.waitForFunction(()=>document.querySelector('#global-message').textContent.includes('Activación registrada'));
      assert.equal(posts.length,2);assert.equal(posts[0].idempotency_key,posts[1].idempotency_key);assert.equal(receipts.size,1);
      assert(await page.locator('#activate-campaign').isDisabled());
      await page.screenshot({path:path.join(output,`activated-${width}.png`),fullPage:true});
      assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);
      checks.push({width,A_C:true,B_excluded:true,explicit_confirmation:true,timeout_same_key:true,no_transport_in_UI:true,overflow:false,page_errors:0,external_calls:0});
      await context.close();
    }
    console.log(JSON.stringify({result:'PASS',checks}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
