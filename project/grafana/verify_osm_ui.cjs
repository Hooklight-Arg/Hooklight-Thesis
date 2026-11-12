/* Verify the two provisioned LOCAL dashboards and actual OSM tiles.
   GET-only; Grafana credentials are attached exclusively to localhost. */
const {chromium}=require('playwright');
const {spawnSync}=require('node:child_process');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const base='http://127.0.0.1:3000',root=path.resolve(__dirname,'../..');
function env(name){
 const result=spawnSync('docker',['compose','exec','-T','grafana','printenv',name],{cwd:root,encoding:'utf8'});
 assert.equal(result.status,0,'Cannot read LOCAL Grafana credentials');return result.stdout.trim();
}
function osm(url){return url.protocol==='https:'&&/^(?:[abc]\.)?tile\.openstreetmap\.org$/.test(url.hostname)&&/^\/\d+\/\d+\/\d+\.png$/.test(url.pathname);}
(async()=>{
 const output=process.argv[2],organization=process.argv[3];
 assert(output&&/^[a-f0-9-]{36}$/.test(organization||''),'Provide output directory and existing LOCAL organization UUID');
 await fs.mkdir(output,{recursive:true});
 const authorization='Basic '+Buffer.from(env('GF_SECURITY_ADMIN_USER')+':'+env('GF_SECURITY_ADMIN_PASSWORD')).toString('base64');
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{for(const variant of ['single','multi']){
  const uid='hooklight-organization-'+variant;
  let dashboard;
  for(let i=0;i<30;i++){
   const response=await fetch(base+'/api/dashboards/uid/'+uid,{headers:{Authorization:authorization}});
   assert(response.ok,'Cannot read provisioned dashboard');dashboard=(await response.json()).dashboard;
   if(dashboard.panels.find(p=>p.id===201)?.options?.basemap?.type==='osm-standard')break;
   await new Promise(resolve=>setTimeout(resolve,500));
  }
  assert.deepEqual(dashboard.panels.find(p=>p.id===201).options.basemap,{name:'OpenStreetMap',type:'osm-standard',config:{}});
  const context=await browser.newContext({viewport:{width:1440,height:1100}}),page=await context.newPage();
  const pending=[],tiles=[],errors=[],tileRequests=[];
  await context.route('**/*',route=>{
   const request=route.request(),url=new URL(request.url());
   if(request.method()!=='GET'&&url.pathname!=='/api/ds/query')return route.abort();
   if(url.origin===base)return route.continue({headers:{...request.headers(),authorization}});
   if(osm(url)){
    assert.equal(url.search,'','OSM must not use API keys');
    const headers={...request.headers()};delete headers.authorization;delete headers.cookie;
    tileRequests.push(url.href);return route.continue({headers});
   }
   if(/carto/i.test(url.hostname))errors.push('Unexpected CARTO request');
   return route.abort();
  });
  page.on('response',response=>{
   if(!osm(new URL(response.url())))return;
   pending.push((async()=>{
    try{
     assert.equal(response.status(),200,'OSM tile HTTP status');
     assert.match(response.headers()['content-type']||'',/^image\/png/);
     const body=await response.body();assert.equal(body.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
     tiles.push({url:response.url(),status:response.status(),bytes:body.length});
    }catch(error){errors.push(error.message);}
   })());
  });
  page.on('requestfailed',request=>{if(osm(new URL(request.url())))errors.push('OSM tile failed: '+request.failure()?.errorText);});
  await page.goto(base+'/d/'+uid+'/organization?var-organization='+organization);
  await page.locator('.ol-viewport').waitFor({timeout:30000});
  const started=Date.now();let loaded=0;
  while(Date.now()-started<30000){
   loaded=await page.evaluate(()=>{
    for(let el=document.querySelector('.ol-viewport');el;el=el.parentElement){
     const key=Object.keys(el).find(k=>k.startsWith('__reactFiber'));let fiber=el[key];
     for(let i=0;fiber&&i<30;i++,fiber=fiber.return){
      const component=fiber.stateNode;
      if(component?.map?.getView&&component?.layers){
       const source=component.layers[0].layer.getSource();
       return (source.tileCache?.getValues?.()||[]).filter(tile=>tile.getState()===2).length;
      }
     }
    }return 0;
   });
   if(tileRequests.length>0&&loaded>=tileRequests.length&&tiles.length===tileRequests.length)break;
   await page.waitForTimeout(200);
  }
  await Promise.all(pending);assert(tiles.length>0,'No valid OSM PNG received');assert(loaded>=tileRequests.length,'Visible OSM tiles did not finish loading');assert.deepEqual(errors,[]);
  await page.waitForTimeout(400); // OpenLayers fades newly loaded tiles in over 250ms.
  await page.locator('.ol-viewport').screenshot({path:path.join(output,'osm-'+variant+'.png')});
  checks.push({dashboard_uid:uid,basemap:'osm-standard',tile_requests:tileRequests.length,valid_png_responses:tiles.length,loaded_tiles:loaded,api_key:false,errors});
  await context.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(output,'osm-results.json'),JSON.stringify({status:'PASS',checks},null,2));
 console.log(JSON.stringify({status:'PASS',checks}));
})().catch(error=>{console.error(error.message);process.exitCode=1;});
