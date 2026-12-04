const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const {createHash, webcrypto}=require('node:crypto');
function harness({available=true,expired=false,level='Medio',action='Se detectaron algunas señales.',analysisStatus=200}={}) {
  let listener, storageListener, connectUrl; const calls=[]; const storage={}, notifications=[];
  const redirectUri='https://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.chromiumapp.org/oidc';
  const context=vm.createContext({self:{HOOKLIGHT_GUARD_CONFIG:{apiBaseUrl:'http://127.0.0.1:8010/v1'}},importScripts(){},Date,URL,URLSearchParams,TextEncoder,btoa,crypto:webcrypto,
    chrome:{runtime:{getURL:p=>'chrome-extension://qa/'+p,onMessage:{addListener:f=>listener=f}},
      identity:{getRedirectURL:()=>redirectUri,async launchWebAuthFlow({url}) {
        connectUrl=new URL(url);
        return redirectUri+'#code=one-use-code';
      }},
      tabs:{async query(filter){assert.deepEqual(JSON.parse(JSON.stringify(filter)),{url:['https://mail.google.com/*','https://outlook.office.com/*','https://outlook.live.com/*']});return [{id:1},{id:2}];},
        async sendMessage(id,message){notifications.push({id,message});if(id===2)throw new Error('tab closed');}},
      storage:{onChanged:{addListener:f=>storageListener=f},session:{
      async get(){return storage;},async set(v){Object.assign(storage,v);storageListener?.(Object.fromEntries(Object.keys(v).map(k=>[k,{}])),'session');},
      async remove(k){delete storage[k];storageListener?.({[k]:{}},'session');}}}},
    fetch:async(url,options={})=>{calls.push({url,options});let body={};let status=200;
      if(url.endsWith('/auth/capabilities'))body={environment:'local',local_login_enabled:true};
      if(url.endsWith('/auth/account/capabilities'))body={guard_web_origin:'http://127.0.0.1:8765'};
      if(url.endsWith('/auth/local-login'))body={access_token:'temporary-test-token',expires_in:300,user:{email:'qa@example.com'}};
      if(url.endsWith('/account/guard/redeem')){
        const payload=JSON.parse(options.body);
        assert.equal(connectUrl.origin,'http://127.0.0.1:8765');
        assert.equal(connectUrl.searchParams.get('guard_redirect'),redirectUri);
        assert.equal(connectUrl.searchParams.get('guard_challenge'),createHash('sha256').update(payload.verifier).digest('hex'));
        assert.equal(payload.token,'one-use-code');
        body={access_token:'personal-test-token',expires_in:300,user:{email:'p@example.com',role:'member'}};
      }
      if(url.endsWith('/guard/status')){body={available,blocked_reason:'Campaña activa'};status=expired?401:200;}
      if(url.endsWith('/emails/analyze')){status=analysisStatus;body=status===200?
        {risk_level:level,risk_score:50,suggested_action:action}:{detail:status===429?'Cuota de Guard agotada':'Acceso denegado'};}
      return {ok:status===200,status,json:async()=>body};
    }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../../../extension-guard/background.js'),'utf8'),context);
  const send=(message,url='chrome-extension://qa/popup.html')=>new Promise(resolve=>listener(message,{url},resolve));
  return {send,calls,storage,notifications};
}
test('local credentials only accepted from own popup; never stored',async()=>{
  const h=harness();const login={type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy-password'}};
  assert.equal((await h.send(login,'https://mail.google.com/')).ok,false);assert.equal(h.calls.length,0);
  assert.equal((await h.send(login)).ok,true);assert.equal(JSON.stringify(h.storage).includes('dummy-password'),false);
});
test('personal login opens the web account and only exchanges the code from the popup', async () => {
  const h=harness();
  const message={type:'HOOKLIGHT_ACCOUNT_LOGIN'};
  assert.equal((await h.send(message,'https://mail.google.com/')).ok,false);
  assert.equal(h.calls.length,0);
  assert.equal((await h.send(message)).ok,true);
  assert.equal(h.storage.hooklightSession.access_token,'personal-test-token');
  assert.equal(JSON.stringify(h.storage).includes('one-use-code'),false);
});
test('no analysis without explicit request and only selected payload transmitted',async()=>{
  const h=harness();await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
  assert.equal(h.calls.some(c=>c.url.endsWith('/emails/analyze')),false);
  const payload={body:'Only selected message',links:['http://example.com/']};
  assert.equal((await h.send({type:'HOOKLIGHT_ANALYZE_EMAIL',payload})).ok,true);
  const sent=h.calls.filter(c=>c.url.endsWith('/emails/analyze'));assert.equal(sent.length,1);assert.deepEqual(JSON.parse(sent[0].options.body),payload);
});
test('active campaign blocks analysis before content transmission',async()=>{
  const h=harness({available:false});await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
  assert.equal((await h.send({type:'HOOKLIGHT_ANALYZE_EMAIL',payload:{body:'private'}})).ok,false);
  assert.equal(h.calls.some(c=>c.url.endsWith('/emails/analyze')),false);
});
test('revoked session is removed immediately',async()=>{
  const h=harness({expired:true});await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
  assert.equal(h.storage.hooklightSession,undefined);
});

test('login and logout notify Gmail and both Outlook hosts without exposing the session',async()=>{
  const h=harness();
  await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(h.notifications.some(n=>n.id===1));
  assert.ok(h.notifications.every(n=>n.message.type==='HOOKLIGHT_SESSION_CHANGED'));
  assert.equal(JSON.stringify(h.notifications).includes('temporary-test-token'),false);
  const before=h.notifications.length;
  await h.send({type:'HOOKLIGHT_LOGOUT'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.ok(h.notifications.length>before);
});

test('popup uses the exact API recommendation and stores no message data',async()=>{
  const action='Se recomienda no interactuar con este correo.';
  const h=harness({level:'Alto',action});
  await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
  await h.send({type:'HOOKLIGHT_ANALYZE_EMAIL',payload:{sender:'private@example.test',body:'private content',links:['https://private.test/secret']}});
  const status=await h.send({type:'HOOKLIGHT_AUTH_STATUS'});
  assert.equal(status.data.last_analysis.suggested_action,action);
  assert.deepEqual(Object.keys(h.storage.hooklightLastAnalysis).sort(),['risk_level','risk_score','suggested_action']);
  assert.equal(JSON.stringify(h.storage.hooklightLastAnalysis).includes('private'),false);
  await h.send({type:'HOOKLIGHT_LOGOUT'});
  assert.equal(h.storage.hooklightLastAnalysis,undefined);
});

for (const host of ['outlook.office.com','outlook.live.com']) {
  test(`${host} uses the same authenticated backend and server gate`,async()=>{
    const h=harness();const url=`https://${host}/mail/`;
    const message={type:'HOOKLIGHT_ANALYZE_EMAIL',payload:{sender:'qa@example.test',body:'Selected Outlook message'}};
    assert.equal((await h.send(message,url)).ok,false);
    assert.equal(h.calls.length,0);
    await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
    assert.equal((await h.send(message,url)).ok,true);
    const calls=h.calls.slice(-2);
    assert.ok(calls[0].url.endsWith('/guard/status'));
    assert.ok(calls[1].url.endsWith('/emails/analyze'));
    assert.equal(calls[1].options.headers.Authorization,'Bearer temporary-test-token');
    assert.deepEqual(JSON.parse(calls[1].options.body),message.payload);
    assert.equal((await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{}},url)).ok,false);
  });
}

for (const status of [401,403,429]) {
  test(`Outlook cannot bypass backend rejection HTTP ${status}`,async()=>{
    const h=harness({analysisStatus:status});
    await h.send({type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy'}});
    const result=await h.send({type:'HOOKLIGHT_ANALYZE_EMAIL',payload:{body:'Only selected message'}},'https://outlook.office.com/mail/');
    assert.equal(result.ok,false);
    assert.equal(h.storage.hooklightLastAnalysis,undefined);
    if(status===401)assert.equal(h.storage.hooklightSession,undefined);
  });
}
