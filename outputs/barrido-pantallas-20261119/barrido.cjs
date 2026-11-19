const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1117-835-0_26.1117.835.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const ROOT=path.resolve(__dirname,'../..'),stage=process.argv[2]||'antes',api=process.env.BARRIDO_API||'http://127.0.0.1:8010';
const out=path.join(__dirname,stage);fs.mkdirSync(out,{recursive:true});
const results=[],inventory={},blocked=[];let browser;
if(process.env.BARRIDO_RESUME==='1'&&fs.existsSync(path.join(out,'resultados.json'))){const previous=JSON.parse(fs.readFileSync(path.join(out,'resultados.json'),'utf8'));fs.writeFileSync(path.join(out,'intento-previo.json'),JSON.stringify(previous,null,2));results.push(...previous.results);Object.assign(inventory,previous.inventory);blocked.push(...previous.blocked);}
let savedAt=0;
const save=(force=false)=>{if(!force&&results.length%5&&Date.now()-savedAt<5000)return;savedAt=Date.now();fs.writeFileSync(path.join(out,'resultados.json'),JSON.stringify({api,stage,results,inventory,blocked},null,2));};
async function http(c,token,url,data){const r=await c.request.fetch(api+url,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+token},...(data?{data}:{}),timeout:90000});return {status:r.status(),body:await r.json().catch(()=>null)};}
(async()=>{
 browser=await chromium.launch({headless:true,executablePath:path.join(ROOT,'outputs/p4-guard-20261117/navegador/chromium-1234/chrome-win64/chrome.exe')});
 const roles=['administrador','gestor','aprobador','analista','partner-admin','partner-gestor','partner-analista'];
 for(const role of roles){
  if(process.env.BARRIDO_ROLE&&role!==process.env.BARRIDO_ROLE)continue;
  const panel=role.startsWith('partner')?'partner':'operator',c=await browser.newContext({viewport:{width:1440,height:950},reducedMotion:'reduce'});
  const creds=JSON.parse(fs.readFileSync(path.join(ROOT,'datos-locales/.hooklight-demo-estado.json'),'utf8'));
  let login=await c.request.post(api+'/v1/auth/local-login',{data:{email:`hooklight.demo.${role}@example.com`,password:creds[role],context:'auto'}});
  for(const k of Object.keys(creds))delete creds[k];
  while(login.status()===429){const delay=Number(login.headers()['retry-after']||300);console.log('Límite real de ingreso:',delay,'s');await new Promise(r=>setTimeout(r,(delay+1)*1000));const d=JSON.parse(fs.readFileSync(path.join(ROOT,'datos-locales/.hooklight-demo-estado.json'),'utf8'));login=await c.request.post(api+'/v1/auth/local-login',{data:{email:`hooklight.demo.${role}@example.com`,password:d[role],context:'auto'}});}
  if(login.status()!==200)throw Error(role+' login '+login.status());
  const auth=await login.json(),token=auth.access_token;
  await c.addInitScript(({token,panel})=>{if(window!==window.top)return;sessionStorage.setItem('hooklight_'+panel+'_token',token);document.addEventListener('securitypolicyviolation',e=>(window.__sweepCSP||=[]).push({directive:e.violatedDirective,blocked:e.blockedURI}));},{token,panel});
  await c.route('**/v1/**',async route=>{const req=route.request(),u=new URL(req.url());if(['GET','HEAD','OPTIONS'].includes(req.method())||/^\/v1\/auth\/(organization|context\/global)$/.test(u.pathname)||u.pathname.endsWith('/global-search')||u.pathname.endsWith('/schedule/preview')||u.pathname==='/v1/operator/system-data/browse')return route.continue();blocked.push({role,method:req.method(),path:u.pathname});return route.abort();});
  const recheck=process.env.BARRIDO_RECHECK?new RegExp(process.env.BARRIDO_RECHECK):null;
  const completed=new Set(results.filter(r=>r.role===role&&!r.harness_error&&!r.generic_error&&!r.network.some(n=>n.status>=500)&&!recheck?.test(r.route)).map(r=>r.route));
  const queue=[],seen=new Set();const add=r=>{if(r&&r!=='#/notifications'&&r.startsWith('#/')&&!completed.has(r)&&!seen.has(r)&&!/[?&](create|stage)=/.test(r)){seen.add(r);queue.push(r);}};
  const baselineRoutes=()=>{if(stage!=='antes'&&fs.existsSync(__dirname+'/antes/resultados.json'))for(const r of JSON.parse(fs.readFileSync(__dirname+'/antes/resultados.json','utf8')).results)if(r.role===role)add(r.route);};
  baselineRoutes();
  const jsonList=async(plural,scope)=>{let cursor;const rows=[];do{const q=new URLSearchParams({scope,limit:'100',include_tests:'true',include_archived:'true',...(cursor?{cursor}:{})});const x=await http(c,token,'/v1/operator/resources/'+plural+'?'+q);if(x.status!==200)return {status:x.status,rows};rows.push(...x.body.items);cursor=x.body.next_cursor;}while(cursor);return {status:200,rows};};
  inventory[role]={};
  if(panel==='operator'){
   ['#/','#/global','#/organizations','#/campaigns','#/review','#/review?type=organizations','#/review?type=campaigns','#/review?type=emails','#/activity','#/metrics','#/recipients','#/account'].forEach(add);
   for(const [product,tabs] of Object.entries({guard:['overview','configuration','emails'],verify:['overview','consultations','quota'],academy:['overview','progress','configuration'],partner:['overview','configuration'],simulation:['configuration']}))for(const tab of tabs)add('#/products/'+product+'/'+tab);
   for(const name of ['plans','plans/products','plans/plans','plans/subscribers','catalog','catalog/pending','partners','users','configuration','data','audit'])add('#/administration/'+name);
   for(const name of ['organizations','campaigns','emails','revisions']){
    if(role==='analista'&&['emails','revisions'].includes(name))continue;
    const x=await jsonList(name,role==='administrador'?'global':'organization');inventory[role][name]=x;
    for(const row of x.rows){add('#/'+name+'/'+encodeURIComponent(row.id));if(name==='organizations')for(const tab of ['content','intakes','receipts'])add('#/organizations/'+row.id+'?tab='+tab);if(name==='campaigns')for(const tab of ['content','recipients','schedule','review','monitoring'])add('#/campaigns/'+row.id+'?tab='+tab);}
   }
   if(role==='administrador')for(const endpoint of ['/v1/operator/requests?limit=100&include_resolved=true','/v1/operator/resources/pending?scope=global&limit=100']){const x=await http(c,token,endpoint);inventory[role][endpoint]=x;if(x.status===200)for(const r of x.body.items||[])if(r.id)add('#/requests/'+r.id);}
  }else{
   ['overview','clients','campaigns','results','requests','team','activity','account','account/password','profile','metrics'].forEach(r=>add('#/'+r));
   const x=await http(c,token,'/v1/partner/overview');inventory[role].overview=x;
   for(const client of x.body?.clients||[]){for(const tab of ['results','campaigns','data','authorizations','products'])add('#/clients/'+client.id+'/'+tab);for(const camp of client.campaigns||[])for(const tab of ['','?tab=content','?tab=recipients','?tab=schedule','?tab=review','?tab=monitoring'])add('#/clients/'+client.id+'/campaigns/'+camp.id+tab);}
  }
  for(const query of ['defensa','demo','clínica','a','de']){const x=await http(c,token,'/v1/'+panel+'/global-search',{query,offset:0});if(x.status===200)for(const group of x.body.groups||[])for(const r of (group.items||[]).slice(0,10))add(r.href);inventory[role]['search:'+query]={status:x.status,groups:x.body?.groups?.map(g=>({kind:g.kind,items:g.items?.length}))};}
  let nextIndex=0;
  async function worker(){
  const p=await c.newPage();let active=null;
  p.on('response',r=>{if(active&&r.status()>=400)active.network.push({status:r.status(),url:r.url().replace(api,'')});});
  p.on('console',m=>{if(active&&m.type()==='error')active.console.push(m.text());});p.on('pageerror',e=>{if(active)active.console.push(e.message);});
  for(;;){
   if(nextIndex>=queue.length)break;const index=nextIndex++;
   const route=queue[index];active={role,route,network:[],console:[]};const started=Date.now();
   try{
    const targetCampaign=route.match(/\/campaigns\/([^/?]+)/)?.[1],currentCampaign=new URL(p.url()).hash.match(/\/campaigns\/([^/?]+)/)?.[1];
    const requestedTab=new URLSearchParams(route.split('?')[1]||'').get('tab')||'summary',tab=({monitoring:'results',drafts:'content'}[requestedTab]||requestedTab);
    const tabButton=p.locator('.campaign-detail [role="tab"][data-tab="'+tab+'"]');
    if(targetCampaign&&targetCampaign===currentCampaign&&await tabButton.count()){
      await tabButton.click();active.navigation='pestaña';
      await p.locator('.campaign-detail [role="tab"][data-tab="'+tab+'"][aria-selected="true"]').waitFor({state:'visible'});
    }else{
      await p.goto(api+'/'+panel+'/'+route,{waitUntil:'domcontentloaded',timeout:60000});
      await p.locator('#app-view').waitFor({state:'visible',timeout:30000});
      if(panel==='operator')await p.waitForFunction(()=>{const n=document.querySelector('#navigation-panel');return n?.getAttribute('aria-busy')==='false'&&n?.dataset.route===location.hash;},{},{timeout:60000});
      else {await p.waitForLoadState('networkidle',{timeout:15000}).catch(()=>{});}
    }
    active.actual_route=new URL(p.url()).hash;
    await p.waitForTimeout(120);
    active.title=await p.locator(panel==='operator'?'#navigation-title':'.section.active').first().innerText().then(s=>s.slice(0,180)).catch(()=>'');
    const body=await p.locator(panel==='operator'?'#main-content':'#app-view').innerText();
    active.messages=body.split('\n').filter(s=>/No se pudo|no disponible|no tiene acceso|no tenés permiso|requiere un administrador|Error|no está disponible/i.test(s)).slice(0,10);
    active.csp=await p.evaluate(()=>window.__sweepCSP||[]);
    active.generic_error=/No se pudo abrir este recurso|No se pudo cargar Inicio/.test(body);
    active.expected=/no tiene acceso|no tenés permiso|no está disponible para esta cuenta|Sección no disponible/i.test(body)&&!active.network.some(n=>n.status>=500);
    active.ok=!active.generic_error&&!active.console.length&&!active.network.length&&!active.csp.length;
    const links=await p.locator('a[href^="#/"]').evaluateAll(ns=>ns.filter(n=>n.getClientRects().length).map(n=>n.getAttribute('href')));active.links=links;links.forEach(add);
    // Opening a revision history only issues GET reads.
    if(/#\/(emails|revisions)\//.test(route)){const history=p.locator('.version-history');if(await history.count()){await history.evaluate(n=>n.open=true);await p.waitForTimeout(120);}}
    if((active.generic_error||active.network.some(n=>n.status>=500))&&results.filter(r=>r.role===role&&r.screenshot).length<15){active.screenshot=`${role}-${index}.png`;await p.screenshot({path:path.join(out,active.screenshot),fullPage:true});}
   }catch(e){active.harness_error=e.message;active.ok=false;}
   active.ms=Date.now()-started;results.push(active);active=null;save();
   if(index%25===0){baselineRoutes();console.log(stage,role,index+1,'/',queue.length,'errores',results.filter(r=>r.generic_error).length);}
  }
  await p.close();
  }
  await Promise.all(Array.from({length:Number(process.env.BARRIDO_WORKERS||1)},()=>worker()));
  await c.close();console.log(role,'terminado',queue.length);save(true);
 }
 await browser.close();console.log('BARRIDO_TERMINADO',results.length);
})().catch(async e=>{console.error(e);save(true);if(browser)await browser.close();process.exitCode=1;});
