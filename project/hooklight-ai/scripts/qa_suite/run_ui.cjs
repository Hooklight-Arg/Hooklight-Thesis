/* Offline/intercepted browser scenarios only. Each receives its own output dir.
 * No LOCAL URL is contacted: these files install synthetic route handlers.
 */
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process');
const repo=path.resolve(__dirname,'../../../..'),tests=path.join(repo,'project/hooklight-ai/api/tests');
const output=path.resolve(process.argv[2]||path.join(repo,'outputs/arreglos-qa1-F4-20261118/ui'));
const selected=['all_versions_reference_ui','authorization_renewal_ui','campaign_automation_ui',
  'campaign_create_dialog_ui','campaign_creation_ui','campaign_directory_ui','intake_draft_recovery_ui',
  'intake_sites_ui','intake_usability_ui','local_authorized_tests_ui','manifest_execution_ui',
  'manifest_schedule_ui','operator_approved_ux_ui','operator_consistency_ui','operator_login_ui',
  'operator_pending_ui','operator_verify_ui','organization_directory_ui','organization_logos_ui',
  'requests_directory_ui','request_notifications_ui','revision_review_ui','operator_post_manual_ui',
  'operator_ux_ui','research_ui','catalog_research_ui'];
const names=process.argv.slice(3).length?process.argv.slice(3):selected;
fs.mkdirSync(output,{recursive:true});
const results=[];
async function run(name){
 const dest=path.join(output,name);fs.mkdirSync(dest,{recursive:true});
 const log=fs.openSync(path.join(dest,'salida.log'),'w');
 const child=cp.spawn(process.execPath,['-r',path.join(__dirname,'ui_preload.cjs'),path.join(tests,name+'.cjs'),dest],
   {stdio:['ignore',log,log],windowsHide:true,env:process.env});
 let timedOut=false;
 const timer=setTimeout(()=>{
   timedOut=true;
   // Killing only Node leaves its browser children alive on Windows. Target
   // exactly this spawned harness and its descendants, never another task.
   if(process.platform==='win32')cp.execFile('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{windowsHide:true},error=>{
     if(error)child.kill();
   });
   else child.kill();
 },180000);
 const status=await new Promise(resolve=>{
   child.on('exit',(code,signal)=>resolve({code,signal}));
   child.on('error',error=>{
     fs.writeSync(log,'Browser harness spawn failed: '+error.message+'\n');
     resolve({code:null,signal:null,error:error.message});
   });
 });
 clearTimeout(timer);fs.closeSync(log);
 results.push({file:name+'.cjs',...status,pid:child.pid,timed_out:timedOut,kind:'interfaz con API sintética interceptada'});
 fs.writeFileSync(path.join(output,'resultados.json'),JSON.stringify(results,null,2));
 console.log(name,status);
}
(async()=>{for(let i=0;i<names.length;i+=2)await Promise.all(names.slice(i,i+2).map(run));
 process.exitCode=results.some(r=>r.code!==0)?1:0;})();
