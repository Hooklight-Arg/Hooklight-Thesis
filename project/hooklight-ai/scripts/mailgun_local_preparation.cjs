/* Reuse encrypted n8n credential in memory. No message endpoint exists here. */
const fs=require('fs'),crypto=require('crypto');
const {Client}=require('/usr/local/lib/node_modules/n8n/node_modules/pg');
const {Cipher}=require('/usr/local/lib/node_modules/n8n/node_modules/n8n-core');
const mode=process.argv[2],directory=process.argv[3],credentialId=process.argv[4];
async function main(){
 const db=new Client({host:process.env.DB_POSTGRESDB_HOST,port:Number(process.env.DB_POSTGRESDB_PORT||5432),database:process.env.DB_POSTGRESDB_DATABASE,user:process.env.DB_POSTGRESDB_USER,password:process.env.DB_POSTGRESDB_PASSWORD});await db.connect();
 try{
  const {rows}=await db.query('SELECT id,type,data FROM credentials_entity WHERE id=$1',[credentialId]);
  if(rows.length!==1||rows[0].type!=='mailgunApi')throw new Error('Configured Mailgun credential unavailable');
  const encryptionKey=process.env.N8N_ENCRYPTION_KEY||JSON.parse(fs.readFileSync('/home/node/.n8n/config','utf8')).encryptionKey;
  const credential=JSON.parse(new Cipher({encryptionKey}).decrypt(rows[0].data));
  if(mode==='metadata'){
   const workflows=(await db.query('SELECT id,name,active,"activeVersionId" FROM workflow_entity ORDER BY id')).rows;
   const executions=(await db.query('SELECT count(*)::int AS count FROM execution_entity')).rows[0];
   const report={credential_id:credentialId,credential_fields:Object.keys(credential),workflows,executions:executions.count};
   fs.mkdirSync(directory,{recursive:true});fs.writeFileSync(directory+'/n8n-baseline.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report));return;
  }
  if(mode==='execution-audit'){
   const entries=(await db.query('SELECT e.id,e."workflowId",e.status,d.data FROM execution_entity e JOIN execution_data d ON d."executionId"=e.id WHERE e."workflowId"=ANY($1) ORDER BY e.id DESC LIMIT 2',[['hooklight-local-authorized-b10-v1','hooklight-local-generation-v1']])).rows;
   const parse=require('/usr/local/lib/node_modules/n8n/node_modules/flatted').parse;
   const audited=entries.map(row=>{const executed=Object.keys(parse(row.data).resultData?.runData||{});if(executed.some(name=>/Send Authorized|Confirm Exact Real/.test(name)))throw new Error('Unexpected transport execution');return {id:row.id,workflow:row.workflowId,status:row.status,executed_nodes:executed,mailgun_executed:false};});
   if(audited.length!==2)throw new Error('Missing negative webhook execution evidence');
   fs.writeFileSync(directory+'/negative-webhooks.json',JSON.stringify({entries:audited,email_sends:0},null,2));console.log(JSON.stringify(audited));return;
  }
  const domain=credential.emailDomain||credential.domain;
  const base=credential.apiDomain?'https://'+credential.apiDomain:(credential.apiBaseUrl||credential.baseUrl||(credential.apiRegion==='eu'?'https://api.eu.mailgun.net':'https://api.mailgun.net'));
  if(!['https://api.mailgun.net','https://api.eu.mailgun.net'].includes(base)||domain!=='mg.hooklight.org'||!credential.apiKey)throw new Error('Unexpected Mailgun credential scope');
  async function api(path,method='GET',data){
   if(path.includes('/messages'))throw new Error('Sending is forbidden during preparation');
   const r=await fetch(base+path,{method,headers:{Authorization:'Basic '+Buffer.from('api:'+credential.apiKey).toString('base64'),...(data instanceof URLSearchParams?{'Content-Type':'application/x-www-form-urlencoded'}:{})},body:data,signal:AbortSignal.timeout(20000)});
   if(!r.ok){let reason='';try{const error=await r.json();reason=String(error.message||error.error||'').slice(0,250).split(credential.apiKey).join('[redacted]');}catch(_){}throw new Error('Mailgun configuration endpoint status '+r.status+' '+reason);}
   return r.json();
  }
  const scope='/v3/domains/'+encodeURIComponent(domain);
  const domainInfo=await api(scope),webhooks=await api(scope+'/webhooks');
  const report={domain,base,state:domainInfo.domain?.state,webhooks:webhooks.webhooks};
  if(mode==='signing-probe'){
   const origin=process.argv[5];if(!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(origin))throw new Error('Unexpected temporary origin');
   const signing=(await api('/v5/accounts/http_signing_key')).http_signing_key;
   if(typeof signing!=='string'||signing.length<16)throw new Error('Existing account signing key unavailable');
   const timestamp=Math.floor(Date.now()/1000).toString(),token=crypto.randomBytes(24).toString('hex');
   const signature=crypto.createHmac('sha256',signing).update(timestamp+token).digest('hex');
   const payload={signature:{timestamp,token,signature},'event-data':{id:'hooklight-preparation-'+crypto.randomUUID(),event:'delivered','user-variables':{delivery_id:crypto.randomUUID()}}};
   const r=await fetch(origin+'/webhooks/mailgun',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(20000)});
   const result=await r.json();if(r.status!==409||result.detail!=='El evento no corresponde a una entrega live_test activa.')throw new Error('Public existing signing key probe failed, status '+r.status+' '+String(result.detail||'').slice(0,200));
   payload.signature.signature='0'.repeat(64);
   const invalid=await fetch(origin+'/webhooks/mailgun',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(20000)});
   if(invalid.status!==401)throw new Error('Invalid signature not rejected');
   const checked={existing_account_signing_key_reused:true,public_signature_verified:true,nonexistent_delivery_status:r.status,invalid_signature_status:invalid.status,recorded:false,email_sends:0};
   fs.writeFileSync(directory+'/signing-probe.json',JSON.stringify(checked,null,2));console.log(JSON.stringify(checked));return;
  }
  if(mode==='inspect'){
   fs.mkdirSync(directory,{recursive:true});fs.writeFileSync(directory+'/mailgun-before.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report));return;
  }
  if(mode==='configure'){
   const origin=process.argv[5];if(!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(origin))throw new Error('Unexpected temporary origin');
   const url=origin+'/webhooks/mailgun';
   const expired=process.argv[6];
   if(expired){
    if(!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com\/webhooks\/mailgun$/.test(expired))throw new Error('Unexpected expired LOCAL callback');
    try{await require('dns').promises.lookup(new URL(expired).hostname);throw new Error('Prior callback still resolves; refusing to remove it');}
    catch(error){if(error.code!=='ENOTFOUND')throw error;}
   }
   const events=[];
   for(const event of ['delivered','permanent_fail']){
    const prior=webhooks.webhooks?.[event]?.urls||[];
    if(prior.includes(url))continue;
    const kept=expired?prior.filter(entry=>entry!==expired):prior;
    if(kept.length>=3)throw new Error('Mailgun webhook slots full for '+event+'; no existing callback removed');
    if(prior.length!==kept.length){const body=new FormData();for(const entry of [...kept,url])body.append('url',entry);
     await api(scope+'/webhooks/'+event,'PUT',body);continue;}
    events.push(event);
   }
   if(events.length){const body=new URLSearchParams({url});for(const event of events)body.append('event_types',event);
    await api('/v4/domains/'+encodeURIComponent(domain)+'/webhooks','POST',body);}
   const after=await api(scope+'/webhooks');
   for(const event of Object.keys(webhooks.webhooks||{})){
    for(const old of webhooks.webhooks[event].urls||[])if(old!==expired&&!after.webhooks?.[event]?.urls.includes(old))throw new Error('Existing webhook was not preserved');
   }
   const prepared={domain,base,url,events:['delivered','permanent_fail'],webhooks:after.webhooks,preserved_unrelated_callbacks:true,replaced_expired_local:expired||null,email_sends:0};
   fs.writeFileSync(directory+'/mailgun-prepared.json',JSON.stringify(prepared,null,2));console.log(JSON.stringify(prepared));return;
  }
  throw new Error('Unknown preparation mode');
 }finally{await db.end();}
}
main().catch(e=>{console.error('Preparation failed: '+e.message);process.exit(1);});
