// Synthetic Outlook DOM and API responses; no Microsoft mailbox or real API.
// NODE_PATH must provide Playwright, as for the other *_ui.cjs checks.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const EXT=path.resolve(__dirname,'../../../../extension-guard');
const output=path.resolve(process.argv[2]||'outputs/guard-outlook-qa');
const checks=[];
const result={risk_level:'Alto',risk_score:75,suggested_action:'Se recomienda no interactuar con este correo.',reasons:[
  {code:'sensitive_request',weight:35,description:'Solicita una contraseña en el mensaje.',evidence:{text:'contraseña'}},
  {code:'action_link',weight:25,description:'Pide confirmar datos desde un enlace.'},
  {code:'urgent_language',weight:15,description:'Amenaza con suspender el acceso.'},
]};

(async()=>{
  await fs.mkdir(output,{recursive:true});
  const fixture=await fs.readFile(path.join(__dirname,'../fixtures/guard_outlook.html'),'utf8');
  const browser=await chromium.launch({headless:true,channel:process.env.GUARD_BROWSER_CHANNEL||'msedge'});
  try {
    async function setup({host='outlook.office.com',width=1440,theme='light',html=fixture,authorized=true}={}) {
      const context=await browser.newContext({viewport:{width,height:1000},colorScheme:theme});
      const page=await context.newPage();const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',route=>route.request().isNavigationRequest() && route.request().url().startsWith(`https://${host}/`)?
        route.fulfill({contentType:'text/html',body:html}):route.abort());
      await page.goto(`https://${host}/mail/qa-message`);
      await page.evaluate(({authorized,result})=>{
        window.requests=[];window.authorized=authorized;window.result=result;window.sessionListeners=[];
        window.chrome={runtime:{async sendMessage(message){
          if(message.type==='HOOKLIGHT_AUTH_STATUS')return {ok:true,data:{authenticated:window.authorized,available:window.authorized}};
          window.requests.push(message);
          if(window.delayed)return new Promise(resolve=>window.finish=()=>resolve({ok:true,data:window.result}));
          return window.reply||{ok:true,data:window.result};
        },onMessage:{addListener:fn=>window.sessionListeners.push(fn)}},storage:{onChanged:{addListener(){}}}};
      },{authorized,result});
      await page.addStyleTag({path:path.join(EXT,'styles.css')});
      if(host!=='mail.google.com')await page.addScriptTag({path:path.join(EXT,'outlook.js')});
      await page.addScriptTag({path:path.join(EXT,'content.js')});
      if(authorized)await page.locator('.hooklight-trigger').waitFor();
      return {context,page,errors};
    }
    async function check(name,fn,options){
      const h=await setup(options);
      try{await fn(h.page);assert.deepEqual(h.errors,[]);checks.push({name,ok:true});}
      finally{await h.context.close();}
    }
    const analyze=async page=>{await page.locator('.hooklight-trigger').click();await page.locator('.hooklight-score').waitFor();};
    const noSend=async(page,pattern)=>{
      await page.locator('.hooklight-trigger').click();
      assert.match(await page.locator('.hooklight-panel').innerText(),pattern);
      assert.equal(await page.evaluate(()=>requests.length),0);
    };

    for(const host of ['outlook.office.com','outlook.live.com']){
      for(const [width,theme] of [[1440,'light'],[1440,'dark'],[390,'light'],[390,'dark']]){
        await check(`${host} ${width} ${theme}: selected message and panel`,async page=>{
          assert.equal(await page.evaluate(()=>requests.length),0);
          await analyze(page);
          const [request]=await page.evaluate(()=>requests);
          assert.equal(request.type,'HOOKLIGHT_ANALYZE_EMAIL');
          assert.match(request.payload.sender,/avisos@soporte-ejemplo.test/);
          assert.equal(request.payload.subject,'Revisión de acceso pendiente');
          assert.equal(request.payload.sender_verification,'unavailable');
          assert.equal(request.payload.reply_to,'');
          assert.deepEqual(request.payload.links,['https://cuenta-ejemplo.test/revisar']);
          assert.deepEqual(request.payload.attachments,['instrucciones.pdf']);
          assert.doesNotMatch(JSON.stringify(request.payload),/inbox-only|NO leer|Bandeja/);
          assert.match(await page.locator('.hooklight-panel').innerText(),/75.*100/s);
          assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
          await page.screenshot({path:path.join(output,`${host}-${width}-${theme}.png`),animations:'disabled'});
          await page.locator('#message-body a').click();
          await page.locator('.hooklight-link-warning[open]').waitFor();
          assert.equal(await page.locator('.hooklight-link-warning code').innerText(),'cuenta-ejemplo.test');
          if(width===1440 && theme==='light')await page.screenshot({path:path.join(output,`${host}-aviso-enlace.png`),animations:'disabled'});
          await page.locator('.hooklight-back').click();
          assert.equal(await page.locator('dialog[open]').count(),0);
        },{host,width,theme});
      }
    }
    await check('no login/access: no UI and no content transmission',async page=>{
      assert.equal(await page.locator('.hooklight-trigger').count(),0);
      assert.equal(await page.evaluate(()=>requests.length),0);
    },{authorized:false});
    await check('multiple expanded messages: refuse without sending',async page=>{
      await page.evaluate(()=>{const message=document.getElementById('selected-message');message.after(message.cloneNode(true));});
      await noSend(page,/un solo mensaje/);
      await page.screenshot({path:path.join(output,'mensajes-ambiguos.png')});
    });
    await check('hidden, composed and inbox documents excluded',async page=>{
      await page.evaluate(()=>{
        const pane=document.getElementById('ReadingPaneContainer');
        pane.insertAdjacentHTML('beforeend','<div hidden><div role="document">Private hidden</div></div><div contenteditable="true"><div role="document">Private draft</div></div><div role="listbox"><div role="document">Private inbox</div></div>');
      });
      await analyze(page);assert.doesNotMatch(await page.evaluate(()=>JSON.stringify(requests)),/Private/);
    });
    await check('unknown DOM and body-only spoofed sender: refuse',async page=>{
      await page.evaluate(()=>{document.querySelector('[data-testid="message-from"]').remove();document.getElementById('message-body').insertAdjacentHTML('beforeend','<span data-testid="message-from" email="spoof@evil.test">Verified sender</span>');});
      await noSend(page,/remitente|cabecera/);
    });
    await check('recipient address never used as sender',async page=>{
      await page.evaluate(()=>{const node=document.querySelector('[data-testid="message-from"]');node.removeAttribute('data-testid');node.setAttribute('data-testid','message-to');});
      await noSend(page,/remitente|cabecera/);
    });
    await check('ambiguous sender: refuse',async page=>{
      await page.evaluate(()=>document.querySelector('.sender').insertAdjacentHTML('beforeend','<span data-testid="message-from" email="other@example.test">Other sender</span>'));
      await noSend(page,/remitente único/);
    });
    await check('multiple addresses inside sender header: refuse',async page=>{
      await page.evaluate(()=>{const sender=document.querySelector('[data-testid="message-from"]');sender.removeAttribute('email');sender.innerHTML='<span email="first@example.test">First</span><span email="second@example.test">Second</span>';});
      await noSend(page,/remitente único/);
    });
    await check('unknown reading pane does not fall back to whole inbox',async page=>{
      await page.evaluate(()=>{document.querySelector('main').removeAttribute('id');document.querySelector('[data-app-section]').removeAttribute('data-app-section');});
      await noSend(page,/identificar con seguridad/);
    });
    await check('nested Outlook body marker deduplicated',async page=>{
      await page.evaluate(()=>{const body=document.getElementById('message-body');body.innerHTML='<div id="UniqueMessageBody_qa">'+body.innerHTML+'</div>';});
      await analyze(page);assert.equal(await page.evaluate(()=>requests.length),1);
    });
    await check('semantic From label fallback independent of generated classes',async page=>{
      await page.evaluate(()=>{const sender=document.querySelector('[data-testid="message-from"]');sender.removeAttribute('data-testid');sender.removeAttribute('email');sender.setAttribute('aria-label','From: avisos@soporte-ejemplo.test');});
      await analyze(page);
    });
    await check('missing subject and attachments stay empty',async page=>{
      await page.evaluate(()=>{document.querySelector('h1').remove();document.querySelector('.file').remove();});
      await analyze(page);const payload=await page.evaluate(()=>requests[0].payload);
      assert.equal(payload.subject,'');assert.deepEqual(payload.attachments,[]);
    });
    await check('empty body: refuse without sending',async page=>{
      await page.evaluate(()=>document.getElementById('message-body').replaceChildren());
      await noSend(page,/todavía no está disponible/);
    });
    await check('iframe/unsupported body: refuse without entering frame',async page=>{
      await page.evaluate(()=>document.getElementById('message-body').outerHTML='<iframe title="Message body" srcdoc="private"></iframe>');
      await noSend(page,/Abrí un correo/);
    });
    for(const change of ['sender','body','link','attachment','subject','route']){
      await check(`${change} mutation clears stale result`,async page=>{
        await analyze(page);
        await page.evaluate(change=>{
          if(change==='sender')document.querySelector('[data-testid="message-from"]').setAttribute('email','new@example.test');
          if(change==='body')document.getElementById('message-body').append(' changed');
          if(change==='link')document.querySelector('#message-body a').href='https://other.example.test';
          if(change==='attachment')document.querySelector('.file').textContent='changed.exe';
          if(change==='subject')document.querySelector('h1').textContent='Other subject';
          if(change==='route'){history.pushState({},'', '/mail/other');dispatchEvent(new PopStateEvent('popstate'));}
        },change);
        await page.locator('.hooklight-panel').waitFor({state:'hidden'});
      });
    }
    await check('response arriving after message change is discarded',async page=>{
      await page.evaluate(()=>window.delayed=true);
      await page.locator('.hooklight-trigger').click();
      await page.waitForFunction(()=>typeof window.finish==='function');
      await page.evaluate(()=>{document.getElementById('message-body').textContent='Different message';window.finish();});
      await page.locator('.hooklight-panel').waitFor({state:'hidden'});
      assert.equal(await page.locator('.hooklight-score').count(),0);
    });
    await check('logout removes panel; login remounts one instance',async page=>{
      await analyze(page);
      await page.evaluate(()=>{window.authorized=false;sessionListeners.forEach(fn=>fn({type:'HOOKLIGHT_SESSION_CHANGED'}));});
      await page.locator('.hooklight-trigger').waitFor({state:'detached'});
      await page.evaluate(()=>{window.authorized=true;sessionListeners.forEach(fn=>fn({type:'HOOKLIGHT_SESSION_CHANGED'}));});
      await page.locator('.hooklight-trigger').waitFor();
      await page.addScriptTag({path:path.join(EXT,'outlook.js')});await page.addScriptTag({path:path.join(EXT,'content.js')});
      assert.equal(await page.locator('.hooklight-trigger').count(),1);
    });
    await check('SPA replacement remounts UI without duplicate controls',async page=>{
      await page.evaluate(()=>{const pane=document.querySelector('main');pane.replaceWith(pane.cloneNode(true));document.getElementById('hooklight-gmail-analyzer').remove();});
      await page.locator('.hooklight-trigger').waitFor();await analyze(page);
      assert.equal(await page.locator('.hooklight-trigger').count(),1);
    });
    await check('payload limits and non-web links',async page=>{
      await page.evaluate(()=>{
        document.getElementById('message-body').innerHTML='<a href="javascript:void(0)">script</a><a href="mailto:test@example.test">mail</a>'+Array.from({length:105},(_,i)=>`<a href="https://example.test/${i}">Link ${i}</a>`).join('');
        document.querySelector('.file').outerHTML=Array.from({length:20},(_,i)=>`<div data-attachment-name="file${i}.pdf">file</div>`).join('');
      });
      await analyze(page);const payload=await page.evaluate(()=>requests[0].payload);
      assert.equal(payload.links.length,100);assert.equal(payload.attachments.length,15);
    });
    for(const [error,pattern] of [['Cuota de Guard agotada',/límite de análisis/],['Plan sin permiso',/no está disponible/],['La sesión venció',/sesión venció/]]){
      await check(`server refusal: ${error}`,async page=>{
        await page.evaluate(error=>window.reply={ok:false,error},error);
        await page.locator('.hooklight-trigger').click();
        await page.waitForFunction(()=>!document.querySelector('.hooklight-trigger').disabled);
        assert.match(await page.locator('.hooklight-panel').innerText(),pattern);
        assert.equal(await page.locator('.hooklight-score').count(),0);
      });
    }
    await check('extension update names Outlook in recovery notice',async page=>{
      await page.evaluate(()=>window.reply={ok:false,error:'Extension context invalidated'});
      await page.locator('.hooklight-trigger').click();await page.locator('.hooklight-reload').waitFor();
      assert.match(await page.locator('.hooklight-panel').innerText(),/Recargá Outlook web/);
    });
    await check('Gmail extraction regression',async page=>{
      await analyze(page);const payload=await page.evaluate(()=>requests[0].payload);
      assert.equal(payload.sender,'Gmail sender <gmail@example.test>');assert.equal(payload.subject,'Gmail subject');
      assert.deepEqual(payload.links,['https://example.test/']);
    },{host:'mail.google.com',html:'<h2 class="hP">Gmail subject</h2><div class="adn"><span class="gD" email="gmail@example.test">Gmail sender</span><div class="a3s aiL">Gmail message <a href="https://example.test/">Visit</a></div></div>'});
    await fs.writeFile(path.join(output,'ui-checks.json'),JSON.stringify({browser:browser.version(),synthetic:true,checks},null,2));
    console.log(`${checks.length} browser checks passed; captures: ${output}`);
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
