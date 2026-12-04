const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Authorized B13.1 UX regression tests: full real assets, isolated HTTP fixtures. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const N=require('../../app/static/operator-navigation.js');
const output=process.argv[2];
const orgA='11111111-1111-4111-8111-111111111111',orgB='22222222-2222-4222-8222-222222222222';
const emailId='33333333-3333-4333-8333-333333333333',revId='44444444-4444-4444-8444-444444444444';
const names={[orgA]:'AXION energy · Organización con un nombre largo para revisar navegación',[orgB]:'Organización B'};
function resource(kind,id,org=orgA,name) {return {kind,id,name:name||names[id],organization_id:org,organization_name:names[org],campaign_id:['campaign','email','revision'].includes(kind)?'campaign-X':null,email_id:['email','revision'].includes(kind)?emailId:null,canonical_url:`/v1/operator/resources/${kind==='organization'?'organizations':kind+'s'}/${id}`,owner_url:'/v1/operator/resources/organizations/'+org,metadata:{number:1,execution_mode:'local_safe'},capabilities:{read_content:true}};}
const resources=[resource('organization',orgA,orgA),resource('organization',orgB,orgB),resource('campaign','campaign-X',orgA,'Concientización Octubre 2026'),resource('email',emailId,orgA,'Recibo de sueldo y acceso a los beneficios del personal'),resource('revision',revId,orgA,'Recibo de sueldo · Revisión 1')];
(async()=>{
  await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  const checks=[];
  try {
    for(const width of [1440,390]) {
      const context=await browser.newContext({viewport:{width,height:width===390?844:1000}});
      const page=await context.newPage();
      let user={email:'fixture@example.test',role:'platform_admin',organization_id:null,organization_name:null};
      let emptyCampaign=false,expireCurrent=false;
      let slow=false,slowSignal=null,role='platform_admin',globalPosts=0,alerts=false,allowScopedB=false;
      const unexpected=[],errors=[],posts=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('console',msg=>{if(msg.type()==='error'&&!msg.text().startsWith('Failed to load resource'))errors.push(msg.text());});
      await page.route('**/*',async r=>{
    if(await serveTestAsset(r)) return;
        const url=new URL(r.request().url()),p=url.pathname;
        const json=(body,status=200)=>r.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        if(url.origin!=='http://127.0.0.1:8993'){unexpected.push(url.origin);return r.abort();}
        if(p==='/operator/'||/^\/operator\/[\w-]+\.(js|css)$/.test(p)) {const f=p==='/operator/'?'operator.html':path.basename(p);return r.fulfill({contentType:f.endsWith('.js')?'text/javascript':f.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(__dirname,'../../app/static',f))});}
        if(r.request().method()==='POST') posts.push(p);
        if(p==='/health/ready')return json({status:'ready',mode:'local_safe'});
        if(p==='/v1/auth/capabilities')return json({local_login_enabled:true});
        if(p==='/v1/auth/local-login') {
          assert.equal(r.request().postDataJSON().context,'auto');
          user={...user,role,organization_id:role==='platform_admin'?null:orgA,organization_name:role==='platform_admin'?null:names[orgA]};
          return json({access_token:'fixture-'+role,user});
        }
        if(p==='/v1/auth/me')return json(user);
        if(p==='/v1/auth/context/global'){globalPosts++;if(role!=='platform_admin')return json({},403);user={...user,organization_id:null,organization_name:null};return json({access_token:'fixture-global-'+globalPosts,user});}
        if(p==='/v1/auth/organization') {const id=r.request().postDataJSON().organization_id;if(role!=='platform_admin'&&id!==orgA&&!allowScopedB)return json({},403);user={...user,organization_id:id,organization_name:names[id]};return json({access_token:'fixture-'+id,user});}
        if(p==='/v1/auth/organizations')return json({organizations:[orgA,orgB].filter(id=>role==='platform_admin'||id===orgA).map(id=>({organization_id:id,organization_name:names[id],classification:'unclassified'})),selected_organization_id:user.organization_id,selected_organization:user.organization_id?{organization_id:user.organization_id,organization_name:user.organization_name}:null,total:2,offset:0,limit:50,alerts:alerts?[{organization_id:orgA,organization_name:names[orgA],campaign_id:'campaign-X',state:'accepted_unconfirmed'}]:[]});
        if(p.startsWith('/v1/operator/resources/')) {if(expireCurrent){expireCurrent=false;return json({},401);}
          if(url.searchParams.get('scope')==='global')assert.equal(user.organization_id,null,'GLOBAL requires a real GLOBAL token exchange');
          if(url.searchParams.get('scope')==='global' && role!=='platform_admin')return json({},403);
          const parts=p.split('/'),plural=parts[4],id=parts[5];
          const kind={organizations:'organization',campaigns:'campaign',emails:'email',revisions:'revision'}[plural];
          if(id) {const value=resources.find(x=>x.id===decodeURIComponent(id));if(!value||role!=='platform_admin'&&value.organization_id!==user.organization_id||role==='analyst'&&['email','revision'].includes(value?.kind)||['organization_id','campaign_id','email_id'].some(f=>url.searchParams.has(f)&&value[f]!==url.searchParams.get(f)))return json({},404);return json(value);}
          let items=resources.filter(x=>!kind||x.kind===kind);if(emptyCampaign&&kind==='email')items=[];
          const requestedOrg=user.organization_id;
          if(slow&&plural==='campaigns') {const failure=slow==='401';slow=false;slowSignal?.();await new Promise(resolve=>setTimeout(resolve,600));if(failure)return json({},401);}
          if(url.searchParams.get('scope')==='organization')items=items.filter(x=>x.organization_id===requestedOrg);
          for(const f of ['organization_id','campaign_id','email_id'])if(url.searchParams.has(f))items=items.filter(x=>x[f]===url.searchParams.get(f));
          if(plural==='activity')items=[{kind:'activity',id:'act',action:'campaign.read',occurred_at:'2026-10-05T10:00:00Z',organization_name:names[orgA],resource:resources[2]}];
          if(plural==='pending')items=[resources[2]];
          if(plural==='search')items=items.filter(x=>x.name.includes(url.searchParams.get('search')));
          return json({items,total:items.length,next_cursor:null});
        }
        if(p.endsWith('/campaign-options'))return json({authorizations:[{id:'consent-fixture',authority_first_name:'Persona',authority_last_name:'Responsable',allowed_start_date:'2026-10-01',allowed_end_date:'2026-12-01'}]});
        if(p.endsWith('/campaigns'))return json({items:[{...resources[2],status:'draft'}],has_more:false});
        if(p==='/v1/operator/live-tests')return json({items:[{campaign_id:'campaign-X',organization_id:orgA,name:'Concientización Octubre 2026',state:'draft'}]});
        if(p==='/v1/operator/live-tests/campaign-X/preview')return json({campaign_name:'Concientización Octubre 2026',campaign_id:'campaign-X',state:'draft',runtime_mode:'local_safe',content:{recipient:'synthetic@example.test',sender_name:'Equipo',sender_email:'equipo@example.test',subject:'Ejemplo sin envío',generation_mode:'local_fallback'},html_preview:'<p>Ejemplo aislado, sin tracking ni recursos externos.</p>',send_enabled:false,blocking_reasons:['Envío real deshabilitado']});
        if(p==='/v1/operator/overview')return json({counts:{},guard:{}});
        unexpected.push(p);return json({detail:'Unexpected fixture route'},404);
      });
      const settled=async()=>page.waitForFunction(()=>document.getElementById('navigation-panel').dataset.route===location.hash&&document.getElementById('navigation-panel').getAttribute('aria-busy')==='false');
      const go=async hash=>{await page.evaluate(h=>location.hash=h,hash);await settled();};
      const screenshot=async name=>{
        await page.evaluate(()=>window.scrollTo(0,0));await page.waitForTimeout(200);
        await page.screenshot({path:path.join(output,`${width}-${name}.png`),fullPage:name!=='sidebar-abierta'});
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`${name}: page overflow at ${width}`);
      };
      const clean=async()=>{const visible=await page.locator('#app-view').innerText();assert.ok(!/GLOBAL|Cambiar contexto|Volver a GLOBAL|Elegí una sección o un recurso/.test(visible),'Internal scope leaked into UX');};
      const title=async text=>assert.ok((await page.locator('#navigation-title').innerText()).includes(text));
      const clickMenu=async()=>{await page.locator('#menu-button').click();};
      await page.goto('http://127.0.0.1:8993/operator/');
      await page.locator('#local-email').waitFor({state:'visible'});
      assert.ok(!(await page.locator('#auth-view').innerText()).includes('SIMULATOR'));
      await screenshot('login');
      await page.getByRole('link',{name:'¿Olvidaste tu contraseña?',exact:true}).click();
      assert.ok((await page.locator('#password-help').innerText()).includes('todavía no está disponible'));
      await page.getByRole('link',{name:'¿Olvidaste tu contraseña?',exact:true}).click();
      await page.locator('#local-email').fill('fixture@example.test');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();await title('Inicio');
      assert.equal(user.organization_id,null);await clean();await screenshot('inicio');
      assert.deepEqual(await page.locator('#header-navigation a').allTextContents(),['Inicio','Organizaciones','Campañas','Solicitudes','Actividad']);
      assert.equal(await page.locator('#header-search').getAttribute('href'),'#/search');assert.equal(await page.locator('#sidebar a[href="#/search"]').count(),1);
      assert.equal(await page.locator('#sidebar a[href="#/local"]').count(),1);assert.equal(await page.locator('#sidebar a[href="#/live"]').count(),1);
      const headerHeight=await page.locator('.topbar').evaluate(el=>el.getBoundingClientRect().height);
      await page.locator('#notifications-button').click();assert.equal(await page.locator('#notifications-panel').isVisible(),true);assert.ok((await page.locator('#notifications-panel').innerText()).includes('todavía no'));assert.equal(await page.locator('.topbar').evaluate(el=>el.getBoundingClientRect().height),headerHeight);await screenshot('notificaciones-preparadas');await page.keyboard.press('Escape');
      await page.locator('#account-button').click();assert.ok((await page.locator('#operator-identity').innerText()).includes('Administrador de Hooklight'));await page.keyboard.press('Escape');
      checks.push(`${width}: simplified login, honest recovery, header navigation, hidden security scope and stable popovers`);
      if(width===1440){assert.equal(await page.locator('#sidebar').isVisible(),true);await clickMenu();assert.equal(await page.locator('#sidebar').isVisible(),false);await screenshot('sidebar-cerrada');await clickMenu();assert.equal(await page.locator('#sidebar').isVisible(),true);await screenshot('sidebar-abierta');}
      else{assert.equal(await page.locator('#sidebar').isVisible(),false);await screenshot('sidebar-cerrada');await clickMenu();assert.equal(await page.locator('#sidebar').isVisible(),true);await screenshot('sidebar-abierta');await page.keyboard.press('Shift+Tab');assert.equal(await page.locator('#menu-button').evaluate(e=>e===document.activeElement),true);await page.keyboard.press('Tab');assert.equal(await page.locator('#sidebar a').first().evaluate(e=>e===document.activeElement),true);await page.keyboard.press('Escape');assert.equal(await page.locator('#menu-button').evaluate(e=>e===document.activeElement),true);await clickMenu();await page.locator('#sidebar-backdrop').click({position:{x:350,y:350}});assert.equal(await page.locator('#sidebar').isVisible(),false);}
      checks.push(`${width}: sidebar open/closed, keyboard and mobile focus/inert/backdrop`);
      await go('#/organizations');await title('Organizaciones');await screenshot('organizaciones');
      const beforeFilters=globalPosts;await page.locator('#visual-filters summary').click();await page.locator('#organization-show-tests').check();await settled();assert.equal(globalPosts,beforeFilters);assert.equal(user.organization_id,null);
      await page.locator('#navigation-results .resource-card').filter({hasText:names[orgA]}).first().click();await settled();await title(names[orgA]);assert.equal(user.organization_id,orgA);await clean();assert.equal(await page.locator('#navigation-panel').getAttribute('data-kind'),'organization');assert.equal(await page.locator('#new-campaign').isVisible(),true);await screenshot('organizacion');
      await page.locator('#new-campaign').click();assert.equal(await page.locator('#campaign-create-form').isVisible(),true);assert.equal(await page.locator('#campaign-create-name').evaluate(e=>e===document.activeElement),true);await page.locator('#campaign-create-name').fill('Nombre elegido por la persona');await screenshot('nueva-campana-formulario');await page.locator('#campaign-create-cancel').click();
      await page.locator('#navigation-results .resource-card').filter({hasText:'Concientización'}).click();await settled();await title('Concientización');assert.equal(await page.locator('#navigation-panel').getAttribute('data-kind'),'campaign');assert.ok((await page.locator('#navigation-back').innerText()).includes(names[orgA]));await screenshot('campana');
      await page.locator('#navigation-results .resource-card').filter({hasText:'Recibo de sueldo'}).click();await settled();await title('Recibo');assert.equal(await page.locator('#navigation-panel').getAttribute('data-kind'),'email');assert.equal(await page.locator('#breadcrumbs li').count(),4);assert.ok((await page.locator('#navigation-back').innerText()).includes('Concientización'));await screenshot('correo');
      await page.locator('#navigation-results .resource-card').click();await settled();await title('Versión');await screenshot('version');await page.locator('#navigation-back').click();await settled();await title('Recibo');
      const canonical=page.url();await page.reload();await settled();await title('Recibo');assert.equal(page.url(),canonical);await page.locator('#navigation-back').click();await settled();await title('Concientización');await page.goBack();await settled();await title('Recibo');await page.goForward();await settled();await title('Concientización');
      if(width===390)await page.locator('#breadcrumb-expand').click();await page.locator('#breadcrumbs a').filter({hasText:names[orgA]}).click();await settled();await title(names[orgA]);await page.locator('#breadcrumbs a').filter({hasText:'Hooklight'}).click();await settled();await title('Inicio');assert.equal(user.organization_id,null);
      checks.push(`${width}: distinct Organization/Campaign/Email/Version, B03 form, whole-card tap, breadcrumbs/back/reload/history`);
      await page.locator('#header-search').click();await settled();await title('Buscar en Hooklight');assert.equal(await page.locator('#navigation-query').evaluate(e=>e===document.activeElement),true);await screenshot('buscar-inicial');
      await page.locator('#navigation-query').fill('Concientización');await page.locator('#navigation-search button').click();await page.locator('#navigation-results .resource-card').waitFor();await settled();await screenshot('busqueda');await page.locator('#navigation-results .resource-card').first().click();await settled();await title('Concientización');assert.ok(page.url().endsWith('#/campaigns/campaign-X'));
      for(const source of ['activity','pending']){await go('#/'+source);await page.locator('#navigation-results .resource-card').first().click();await settled();await title('Concientización');assert.ok(page.url().endsWith('#/campaigns/campaign-X'));}
      alerts=true;await go('#/organizations');await settled();await page.waitForTimeout(50);assert.equal(await page.locator('#organization-alerts').innerText(),'');await go('#/campaigns/campaign-X');await page.locator('#organization-alerts .contextual-attention').waitFor();await screenshot('atencion-contextual');await go('#/search');await settled();assert.equal(await page.locator('#organization-alerts').innerText(),'');alerts=false;
      await go('#/organizations/'+orgB+'/campaigns/campaign-X');await title('No se pudo');assert.equal(await page.locator('#navigation-results').innerText(),'Volver a intentar');await screenshot('acceso-denegado');
      checks.push(`${width}: one canonical search, activity/pending convergent, warnings only on affected resource, ownership mismatch denied`);
      for(const mode of [true,'401']){
        await go('#/organizations/'+orgA);slow=mode;const started=new Promise(resolve=>slowSignal=resolve);await page.evaluate(()=>location.hash='#/campaigns');await started;
        await go('#/organizations/'+orgB);await page.waitForTimeout(700);await title(names[orgB]);assert.ok(!(await page.locator('#navigation-results').innerText()).includes('Concientización'));assert.equal(await page.locator('#app-view').isVisible(),true);assert.equal(await page.locator('#draft-campaign-id').inputValue(),'');assert.equal(await page.locator('#monitoring-campaign-id').inputValue(),'');
      }
      checks.push(`${width}: stale in-flight data and late 401 never cross organizations or log out new session`);
      await go('#/local');await title('Local');await screenshot('local');await page.locator('#navigation-results a[href="#/live"]').click();await settled();await title('Live Test');await screenshot('live-test-entrada');await page.locator('#navigation-results .resource-card').first().click();await settled();assert.equal(await page.locator('#section-live').isVisible(),true);assert.ok(page.url().endsWith('?tab=live'));await screenshot('live-test-detalle');await page.locator('#navigation-back').click();await settled();await title('Concientización');
      emptyCampaign=true;await go('#/campaigns');await go('#/campaigns/campaign-X');assert.ok((await page.locator('#navigation-results').innerText()).includes('todavía no tiene correos'));await screenshot('campana-vacia');emptyCampaign=false;
      await go('#/search');await page.locator('#navigation-query').fill('Nombre inexistente');await page.locator('#navigation-search button').click();await page.getByRole('heading',{name:'No encontramos resultados.'}).waitFor();await screenshot('busqueda-vacia');
      checks.push(`${width}: Local/Live Test inventory and read-only preview, useful empty states without fake create commands`);
      await page.goto('http://127.0.0.1:8993/operator/?organization='+orgA);await settled();await title(names[orgA]);assert.ok(page.url().endsWith('#/organizations/'+orgA));
      for(const newRole of ['campaign_manager','approver','analyst']){
        await page.locator('#logout-button').click();role=newRole;await page.locator('#local-email').fill('fixture@example.test');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();assert.equal(user.organization_id,orgA);
        assert.equal(await page.locator('#sidebar a[href="#/local"]').count(),0);assert.equal(await page.locator('#sidebar a[href="#/live"]').count(),0);assert.equal(await page.locator('#sidebar a[href="#/global"]').count(),0);
        const before=globalPosts;await go('#/global');await title(names[orgA]);assert.equal(globalPosts,before);await go('#/local');await title('No se pudo');assert.equal(globalPosts,before);
        if(newRole==='analyst'){await go('#/campaigns/campaign-X');assert.equal(await page.locator('#navigation-actions a[href*="drafts"]').count(),0);await go('#/emails/'+emailId);await title('No se pudo');}
        if(newRole==='campaign_manager'){allowScopedB=true;await go('#/organizations/'+orgB);await title(names[orgB]);assert.equal(user.organization_id,orgB);assert.equal(globalPosts,before);allowScopedB=false;}
        checks.push(`${width}: ${newRole} retains scoped authority; no LOCAL and no implicit global privileges`);
      }
      for(const forbiddenRole of ['member','partner_admin','partner_manager','partner_analyst']){
        if(await page.locator('#logout-button').isVisible())await page.locator('#logout-button').click();role=forbiddenRole;await page.locator('#local-email').fill('fixture@example.test');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await page.locator('#auth-message').filter({hasText:'no tiene acceso'}).waitFor();assert.equal(await page.locator('#app-view').isVisible(),false);
      }
      checks.push(`${width}: member and all Partner roles stay outside Operator`);
      role='platform_admin';await page.locator('#local-email').fill('fixture@example.test');await page.locator('#local-password').fill('SyntheticPassword123!');await page.getByRole('button',{name:'Ingresar',exact:true}).click();await settled();
      await go('#/global');await page.emulateMedia({reducedMotion:'reduce'});assert.equal(await page.locator('.resource-card').first().evaluate(e=>getComputedStyle(e).transitionDuration),'0s');await page.emulateMedia({reducedMotion:'no-preference'});
      expireCurrent=true;await page.evaluate(()=>location.hash='#/organizations');await page.locator('#auth-message').filter({hasText:'La sesión venció'}).waitFor();assert.equal(await page.locator('#app-view').isVisible(),false);assert.equal(await page.locator('#sidebar a').count(),0);assert.equal(await page.locator('#navigation-results').innerText(),'');
      checks.push(`${width}: current 401 clears session/content; reduced-motion respected`);
      assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.ok(posts.every(p=>p.startsWith('/v1/auth/')));
      checks.push(`${width}: zero domain writes, generation, activation, sends or external requests; console/page errors zero`);
      await context.close();
    }
    await fs.writeFile(path.join(output,'frontend-result.json'),JSON.stringify({status:'PASS',screens:'real repository assets with isolated synthetic APIs',checks},null,2));console.log(JSON.stringify({status:'PASS',checks}));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
