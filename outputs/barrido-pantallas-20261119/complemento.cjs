const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1117-835-0_26.1117.835.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const ROOT=path.resolve(__dirname,'../..'),stage=process.argv[2]||'antes',api=process.env.BARRIDO_API||'http://127.0.0.1:8010',web=stage==='antes'?'http://127.0.0.1:8765':'http://127.0.0.1:8776';
const out=path.join(__dirname,'complemento-'+stage);fs.mkdirSync(out,{recursive:true});
const rows=[],search=[],blocked=[];let browser;
const save=()=>fs.writeFileSync(out+'/resultados.json',JSON.stringify({stage,api,rows,search,blocked},null,2));
(async()=>{
 browser=await chromium.launch({headless:true,executablePath:ROOT+'/outputs/p4-guard-20261117/navegador/chromium-1234/chrome-win64/chrome.exe'});
 const inventories=JSON.parse(fs.readFileSync(__dirname+'/antes/resultados.json','utf8')).inventory;
 for(const role of ['administrador','gestor','aprobador','analista','partner-admin','partner-gestor','partner-analista']){
  const panel=role.startsWith('partner')?'partner':'operator',c=await browser.newContext({viewport:{width:1440,height:950}});
  let token;
  for(;;){const d=JSON.parse(fs.readFileSync(ROOT+'/datos-locales/.hooklight-demo-estado.json','utf8'));const r=await c.request.post(api+'/v1/auth/local-login',{data:{email:`hooklight.demo.${role}@example.com`,password:d[role],context:'auto'}});for(const k of Object.keys(d))delete d[k];if(r.status()===429){console.log('Esperando límite real de ingreso');await new Promise(resolve=>setTimeout(resolve,(Number(r.headers()['retry-after']||300)+1)*1000));continue;}assert.equal(r.status(),200);token=(await r.json()).access_token;break;}
  await c.addInitScript(({token,panel})=>{if(window===window.top)sessionStorage.setItem('hooklight_'+panel+'_token',token);},{token,panel});
  await c.route('**/v1/**',route=>{const r=route.request(),u=new URL(r.url());if(['GET','HEAD','OPTIONS'].includes(r.method())||/^\/v1\/auth\/(organization|context\/global)$/.test(u.pathname)||u.pathname.endsWith('/global-search')||u.pathname==='/v1/operator/system-data/browse')return route.continue();blocked.push({role,path:u.pathname,method:r.method()});return route.abort();});
  const p=await c.newPage();let active=null;
  p.on('response',r=>{if(active&&r.status()>=400)active.network.push({status:r.status(),path:r.url().replace(api,'')});});p.on('console',m=>{if(active&&m.type()==='error')active.console.push(m.text());});p.on('pageerror',e=>{if(active)active.console.push(e.message);});
  const visit=async(route,label=route,action=null)=>{active={role,route,label,network:[],console:[]};try{if(action)await action();else{await p.goto(api+'/'+panel+'/'+route);await p.locator('#app-view').waitFor({state:'visible'});if(panel==='operator')await p.waitForFunction(()=>document.querySelector('#navigation-panel')?.getAttribute('aria-busy')==='false');else await p.waitForLoadState('networkidle');}await p.waitForTimeout(80);active.actual_route=new URL(p.url()).hash;active.generic_error=await p.getByText('No se pudo abrir este recurso',{exact:true}).count()>0;active.ok=!active.generic_error&&!active.console.length&&!active.network.length;}catch(e){active.error=e.message;active.ok=false;}rows.push(active);active=null;save();};
  const request=async(url,data)=>{const r=await c.request.fetch(api+url,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+token},...(data?{data}:{}),timeout:120000});return r;};
  for(const [kind,query] of Object.entries({organization:panel==='partner'?'Empresa':'Organización',campaign:'Campaña',form:'Formulario',partner:'Partner',enrollment:'Inscripción',user:panel==='partner'?'Equipo':'Usuario',brand:'Marca',plan:'Plan',product:'Producto',subscriber:'Suscriptor',request:'Solicitud'})){
   const r=await request('/v1/'+panel+'/global-search',{query,group:kind,offset:0});const data=await r.json();const group=data.groups?.find(g=>g.kind===kind),items=(group?.items||[]).slice(0,10);search.push({role,kind,status:r.status(),available:group?.total||0,opened:items.length,items:items.map(x=>({id:x.id,href:x.href}))});
   for(const item of items)await visit(item.href,'Buscador · '+kind+' · '+item.id);
  }
  await visit(panel==='operator'?'#/global':'#/overview');
  const bell=p.locator(panel==='operator'?'#notifications-button':'#partner-bell');if(await bell.count())await visit(new URL(p.url()).hash,'Notificaciones · abrir campana',async()=>{await bell.click();await p.waitForTimeout(300);});
  if(role==='administrador'){
   for(const [route,attribute] of [['#/administration/catalog','data-bc-brand'],['#/administration/catalog/pending','data-bc-review']]){
    await visit(route);let page=1;
    for(;;){const ids=await p.locator('['+attribute+']').evaluateAll(ns=>ns.map(n=>n.getAttribute(n.hasAttribute('data-bc-brand')?'data-bc-brand':'data-bc-review')));
     for(const id of ids)await visit(route,attribute+'='+id,async()=>{await p.locator('['+attribute+'="'+id+'"]').click();await p.locator('dialog.bc-dialog[open]').waitFor({state:'visible'});const dialog=p.locator('dialog.bc-dialog[open]');assert((await dialog.innerText()).length>20);await dialog.getByRole('button',{name:'Cerrar',exact:true}).click();});
     const next=p.locator('[data-bc-next]');if(!await next.count()||await next.isDisabled())break;await next.click();page++;if(page%10===0)console.log(stage,'catálogo',attribute,page);
    }
   }
  }
  if(panel==='operator'){
   const campaigns=inventories[role]?.campaigns?.rows||[];
   for(const camp of campaigns.filter(c=>c.metadata?.report_available)){
    const endpoint='/v1/operator/resources/campaigns/'+encodeURIComponent(camp.id)+'/report.pdf?scope='+(role==='administrador'?'global':'organization');
    const row={role,route:endpoint,label:'Informe PDF',network:[],console:[]};try{const r=await request(endpoint);row.status=r.status();if(r.status()===200){const bytes=await r.body();row.ok=bytes.subarray(0,5).toString()==='%PDF-';row.bytes=bytes.length;fs.mkdirSync(out+'/pdf',{recursive:true});fs.writeFileSync(out+'/pdf/'+role+'-'+camp.id+'.pdf',bytes);}else{row.ok=false;row.detail=(await r.text()).slice(0,300);}}catch(e){row.ok=false;row.error=e.message;}rows.push(row);save();
   }
  }
  console.log(stage,role,'complemento',rows.filter(r=>r.role===role).length);await c.close();
 }
 const c=await browser.newContext(),p=await c.newPage();
 for(const url of [api+'/favicon.ico',web+'/favicon.ico',web+'/index.html',web+'/soluciones/guard.html',web+'/soluciones/verify.html',web+'/soluciones/academy.html',web+'/soluciones/simulator.html',web+'/soluciones/partner.html',api+'/operator/',api+'/partner/',api+'/intake',api+'/partner/inscripcion',api+'/intake/terminos',api+'/operator/recupero']){
  const row={role:'público',route:url.replace(api,'').replace(web,''),label:url,network:[],console:[]};try{const r=await c.request.get(url);row.status=r.status();row.ok=r.status()===200;if(url.endsWith('.ico'))row.ok=row.ok&&(await r.body()).subarray(0,6).toString('hex')==='000001000100';else{const text=await r.text();row.icon=text.match(/<link[^>]*rel="icon"[^>]*>/)?.[0];if(stage==='despues')row.ok=row.ok&&row.icon?.includes('/favicon.ico');}}catch(e){row.ok=false;row.error=e.message;}rows.push(row);save();
 }
 await c.close();await browser.close();save();console.log('COMPLEMENTO_TERMINADO',stage,rows.length);
})().catch(async e=>{rows.push({fatal:e.message});save();console.error(e);if(browser)await browser.close();process.exitCode=1;});
