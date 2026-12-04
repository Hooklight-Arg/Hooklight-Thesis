// Lecturas HTTP contra el entorno E2E; no es una prueba de carga de producción.
const fs=require('node:fs'),path=require('node:path');
const {tokenPanel}=require('./sesion');const {URLS,secreto,raizRepo}=require('./entorno');
(async()=>{
 const token=await tokenPanel('administrador','global'),rows=[];
 for(const url of [URLS.web+'/',URLS.api+'/health/ready',URLS.api+'/v1/auth/config',URLS.api+'/v1/operator/campaign-directory?scope=global',URLS.api+'/v1/operator/metrics?scope=global&period=full']){
  const samples=[],statuses={};
  for(let i=0;i<25;i++){
   const start=performance.now();const r=await fetch(url,{headers:{Authorization:'Bearer '+token,'X-Hooklight-QA-Runner':secreto('qa_runner_token')}});await r.arrayBuffer();
   samples.push(performance.now()-start);statuses[r.status]=(statuses[r.status]||0)+1;
  }
  samples.sort((a,b)=>a-b);rows.push({url,samples:25,http:statuses,p50Ms:Math.round(samples[12]*100)/100,p95Ms:Math.round(samples[23]*100)/100});
 }
 const output=path.join(raizRepo,'outputs/entrega-20261202/rendimiento.json');
 fs.writeFileSync(output,JSON.stringify({at:new Date().toISOString(),scope:'HTTP secuencial en Docker QA, equipo con otras pruebas activas; incluye lectura del cuerpo, no render visual ni capacidad del VPS',rows},null,2));
 console.log(JSON.stringify(rows));if(rows.some(r=>Object.keys(r.http).some(status=>status!=='200')))process.exitCode=1;
})().catch(e=>{console.error(e.message);process.exitCode=1;});
