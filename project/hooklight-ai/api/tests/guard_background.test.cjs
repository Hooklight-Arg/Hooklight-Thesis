const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
function harness({available=true,expired=false}={}) {
  let listener; const calls=[]; const storage={};
  const context=vm.createContext({self:{HOOKLIGHT_GUARD_CONFIG:{apiBaseUrl:'http://127.0.0.1:8010/v1'}},importScripts(){},Date,URL,TextEncoder,
    chrome:{runtime:{getURL:p=>'chrome-extension://qa/'+p,onMessage:{addListener:f=>listener=f}},storage:{session:{
      async get(){return storage;},async set(v){Object.assign(storage,v);},async remove(k){delete storage[k];}}}},
    fetch:async(url,options={})=>{calls.push({url,options});let body={};let status=200;
      if(url.endsWith('/auth/capabilities'))body={environment:'local',local_login_enabled:true};
      if(url.endsWith('/auth/local-login'))body={access_token:'temporary-test-token',expires_in:300,user:{email:'qa@example.com'}};
      if(url.endsWith('/guard/status')){body={available,blocked_reason:'Campaña activa'};status=expired?401:200;}
      if(url.endsWith('/emails/analyze'))body={risk_level:'Medio'};
      return {ok:status===200,status,json:async()=>body};
    }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../extensions/gmail/background.js'),'utf8'),context);
  const send=(message,url='chrome-extension://qa/popup.html')=>new Promise(resolve=>listener(message,{url},resolve));
  return {send,calls,storage};
}
test('local credentials only accepted from own popup; never stored',async()=>{
  const h=harness();const login={type:'HOOKLIGHT_LOCAL_LOGIN',payload:{email:'qa@example.com',password:'dummy-password'}};
  assert.equal((await h.send(login,'https://mail.google.com/')).ok,false);assert.equal(h.calls.length,0);
  assert.equal((await h.send(login)).ok,true);assert.equal(JSON.stringify(h.storage).includes('dummy-password'),false);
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
