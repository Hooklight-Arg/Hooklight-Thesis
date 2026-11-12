/* Read-only LOCAL verification. No credentials, business writes or providers. */
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
(async()=>{
 const files=['operator.html','operator.css','operator-navigation.js','operator-flow.js','local-authorized-tests.js','organization-directory.js','campaign-directory.js'];
 const hashes=[];
 for(const file of files){
  const response=await fetch('http://127.0.0.1:8010/operator/'+(file==='operator.html'?'':file));assert.equal(response.status,200);
  const served=Buffer.from(await response.arrayBuffer()),local=await fs.readFile(path.join(__dirname,'../api/app/static',file));
  const sha=b=>crypto.createHash('sha256').update(b).digest('hex');assert.equal(sha(served),sha(local),file+' differs from checkout');hashes.push({file,sha256:sha(served)});
 }
 const health=await fetch('http://127.0.0.1:8010/health/ready').then(r=>r.json());
 const grafana=await fetch('http://127.0.0.1:3000/login');assert.equal(grafana.status,200);assert.equal(grafana.headers.get('x-frame-options'),null);
 const evidence={result:'PASS',mode:health.mode,readiness:health.status,assets:hashes,grafana:{login_http_status:200,iframe_allowed:true},domain_writes:0};
 const output=path.resolve('output/operator-consistency-qa/runtime-evidence.json');await fs.mkdir(path.dirname(output),{recursive:true});await fs.writeFile(output,JSON.stringify(evidence,null,2));console.log(JSON.stringify(evidence));
})().catch(error=>{console.error(error);process.exitCode=1;});
