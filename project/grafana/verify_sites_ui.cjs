/* Grafana 11.1 renderer + real generated SQL, synthetic SELECT-only CTEs.
   Temporary dashboards are removed; no business records, mails or providers. */
const {chromium}=require('playwright'),{spawnSync}=require('node:child_process');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../..'),base='http://127.0.0.1:3000';
const ORG='dddddddd-0000-4000-8000-000000000001';
const S=['dddddddd-0000-4000-8000-000000000011','dddddddd-0000-4000-8000-000000000012','dddddddd-0000-4000-8000-000000000013'];
function env(name){const r=spawnSync('docker',['compose','exec','-T','grafana','printenv',name],{cwd:root,encoding:'utf8'});if(r.status!==0)throw new Error('LOCAL Grafana credentials unavailable');return r.stdout.trim();}
function fixture(multi){return `-- qa_sites_fixture: declared synthetic workplaces; no IP
organizations AS(SELECT '${ORG}'::uuid id,'Empresa sintética QA'::text name),
organization_sites AS(SELECT '${ORG}'::uuid organization_id,v.id::uuid id,v.name::text name,'Argentina'::text country,'Mendoza'::text province,v.department::text department,v.locality::text locality
 FROM(VALUES('${S[0]}','Casa central','Capital','Ciudad de Mendoza')${multi?`,('${S[1]}','Sede Sur','San Rafael','Ciudad de San Rafael'),('${S[2]}','Sede sin coordenadas','Sin referencia','Localidad declarada')`:''})v(id,name,department,locality)),
participants AS(SELECT '${ORG}'::uuid organization_id,('eeeeeeee-0000-4000-8000-'||lpad(v.id::text,12,'0'))::uuid id,v.site::uuid site_id,true is_active,true consent,'26-35'::text age_range
 FROM(VALUES(1,'${S[0]}'),(2,'${S[0]}'),(3,'${S[0]}')${multi?`,(4,'${S[1]}'),(5,'${S[2]}')`:''})v(id,site)),
campaigns AS(SELECT 'sites-qa-campaign'::text id,'Campaña ficticia QA'::text name,'${ORG}'::uuid organization_id,'completed'::text status,'local_safe'::text execution_mode,
 now()-interval '2 days' start_date,now()-interval '1 hour' results_closed_at,now()-interval '1 hour' results_close_at),
campaign_deliveries AS(SELECT p.organization_id,'sites-qa-campaign'::text campaign_id,p.id,'mailpit'::text transport,
 jsonb_build_object('id',s.id,'name',s.name,'country',s.country,'province',s.province,'department',s.department,'locality',s.locality) site_snapshot
 FROM participants p JOIN organization_sites s ON s.id=p.site_id WHERE s.name<>'Sede sin coordenadas'),
campaign_delivery_attribution AS(SELECT organization_id,campaign_id,id delivery_id,id participant_id,id::text||'@example.test' recipient_key,'individual'::text recipient_type,now()-interval '1 day' sent_at FROM campaign_deliveries),
campaign_event_attribution AS(SELECT organization_id,campaign_id,id delivery_id,'click'::text event_type,now()-interval '23 hours' event_at FROM campaign_deliveries WHERE site_snapshot->>'name'='Sede Sur'),
organization_site_geo AS(SELECT 'Argentina'::text country,'Mendoza'::text province,department::text department,''::text locality,lat::double precision lat,lon::double precision lon,'department'::text AS "precision",'Referencia de Mendoza · aproximada'::text source
 FROM(VALUES('Capital',-32.8895,-68.8458),('San Rafael',-34.6177,-68.3301))v(department,lat,lon))
`;}
(async()=>{
 const output=process.argv[2];await fs.mkdir(output,{recursive:true});
 const authorization='Basic '+Buffer.from(env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).toString('base64');
 async function api(url,options={}){const r=await fetch(base+url,{...options,headers:{Authorization:authorization,'Content-Type':'application/json',...options.headers}});const body=await r.json();if(!r.ok)throw new Error('Grafana API '+r.status+': '+JSON.stringify(body).slice(0,300));return body;}
 const browser=await chromium.launch({headless:true,channel:'msedge'}),created=[],checks=[];
 try{for(const multi of [false,true]){
  const source=JSON.parse(await fs.readFile(path.join(__dirname,'dashboards',`hooklight-organization-${multi?'multi':'single'}.json`),'utf8'));
  const uid='sites-qa-'+crypto.randomUUID().slice(0,8);source.id=null;source.uid=uid;source.title='QA LOCAL · datos ficticios · '+(multi?'múltiples sedes':'sede única');source.version=1;source.refresh='';
  for(const panel of source.panels){if([200,201,202].includes(panel.id))for(const target of panel.targets)target.rawSql=target.rawSql.replace('WITH bounds AS (','WITH '+fixture(multi)+', bounds AS (');}
  for(const v of source.templating.list){
   const options=v.name==='organization'?[['Empresa sintética QA',ORG]]:v.name==='site'?[['Todos','__all'],['Casa central',S[0]],...(multi?[['Sede Sur',S[1]],['Sede sin coordenadas',S[2]]]:[])]:[['Todos','__all']];
   v.type='custom';v.query=options.map(([label,value])=>label+' : '+value).join(', ');v.definition=v.query;v.refresh=0;v.includeAll=false;v.current={selected:true,text:options[0][0],value:options[0][1]};v.options=options.map(([text,value],index)=>({text,value,selected:index===0}));delete v.allValue;delete v.datasource;
  }
  await api('/api/dashboards/db',{method:'POST',body:JSON.stringify({dashboard:source,overwrite:false,message:'Temporary LOCAL SELECT-only QA'})});created.push(uid);
  const context=await browser.newContext({viewport:{width:1440,height:1100},extraHTTPHeaders:{Authorization:authorization}}),page=await context.newPage(),errors=[],frames=[];
  await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());
  page.on('response',async response=>{if(!response.url().includes('/api/ds/query'))return;try{const body=await response.json();for(const result of Object.values(body.results||{})){if(result.error)errors.push(result.error);for(const frame of result.frames||[]){const fields=frame.schema?.fields||[];if(fields.some(f=>f.name==='lat'))frames.push({fields:fields.map(f=>f.name),values:frame.data.values});}}}catch(e){errors.push(e.message);}});
  const url=base+'/d/'+uid+'/qa?orgId=1';await page.goto(url);
  await page.getByText('Mapa de sedes asignadas',{exact:true}).waitFor({timeout:30000});
  const started=Date.now();while(!frames.length&&Date.now()-started<30000)await page.waitForTimeout(200);
  if(!frames.length){await page.screenshot({path:path.join(output,'grafana-debug.png'),fullPage:false});await fs.writeFile(path.join(output,'grafana-debug.txt'),await page.locator('body').innerText());}
  assert(frames.length,'Map query did not return a frame: '+errors.join(' | '));await page.waitForTimeout(1200);
  const last=frames.at(-1),col=name=>last.values[last.fields.indexOf(name)];
  assert.equal(col('lat').length,multi?2:1);assert.deepEqual([...new Set(col('Tasa de clic (%)'))].sort((a,b)=>a-b),multi?[0,100]:[0]);
  assert.deepEqual([...col('Destinatarios asignados')].sort(),multi?[1,3]:[3]);
  assert.equal(await page.getByText('Resultados por sede',{exact:true}).count(),multi?1:0);
  const variableTests=await page.locator('[data-testid]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-testid')).filter(t=>/variable/i.test(t)));
  const siteLabel=page.getByTestId('data-testid Dashboard template variables submenu Label Sede');
  assert.equal(await siteLabel.count(),multi?1:0);
  const mapState=await page.evaluate(()=>{for(const el of document.querySelectorAll('.ol-viewport, .ol-viewport *')){for(let parent=el;parent;parent=parent.parentElement){const key=Object.keys(parent).find(k=>k.startsWith('__reactFiber'));let f=parent[key];for(let i=0;f&&i<30;i++,f=f.return){const c=f.stateNode;if(c?.map?.getView&&c?.props?.options?.view)return {options:c.props.options.view,zoom:c.map.getView().getZoom(),center:c.map.getView().getCenter(),size:c.map.getSize(),layers:c.layers.map(l=>({name:l.options.name,extent:l.layer.getSource?.()?.getExtent?.()}))};}}}return null;});
  await fs.writeFile(path.join(output,`map-state-${multi?'multi':'single'}.json`),JSON.stringify(mapState,null,2));
  assert(mapState&&mapState.zoom>=5,'Map camera must show the coordinate catalog region');
  await fs.writeFile(path.join(output,`variable-controls-${multi?'multi':'single'}.json`),JSON.stringify({url:page.url(),testIds:variableTests}));
  if(multi)assert((await page.locator('body').innerText()).includes('Sede sin coordenadas'));
  await page.screenshot({path:path.join(output,`grafana-${multi?'multi':'single'}.png`),fullPage:false});
  if(multi){
   const siteControl=page.getByTestId('data-testid template variable').filter({has:siteLabel});
   await siteControl.getByTestId('data-testid Dashboard template variables Variable Value DropDown value link text Todos').click();
   frames.length=0;await page.getByTestId('data-testid Dashboard template variables Variable Value DropDown option text Sede Sur').click();
   const begin=Date.now();while(!frames.length&&Date.now()-begin<30000)await page.waitForTimeout(200);
   assert(frames.length,'Selecting the site did not refresh the map');
   assert.equal(frames.at(-1).values[frames.at(-1).fields.indexOf('lat')].length,1);
   assert(new URL(page.url()).searchParams.get('var-site')===S[1]);
  }
  assert.deepEqual(errors,[]);checks.push({multiple:multi,marker_points:multi?2:1,rate_colors:multi?[0,100]:[0],recipient_sizes:multi?[1,3]:[3],site_filter:multi,breakdown:multi,unknown_site_list:multi,query_errors:0,external_requests_blocked:true});
  await context.close();
 }}finally{await browser.close();for(const uid of created)await api('/api/dashboards/uid/'+uid,{method:'DELETE'});}
 await fs.writeFile(path.join(output,'grafana-sites-ui.json'),JSON.stringify({status:'PASS',synthetic:true,temporary_dashboards_removed:true,checks},null,2));console.log(JSON.stringify({status:'PASS',checks,temporary_dashboards_removed:true}));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
