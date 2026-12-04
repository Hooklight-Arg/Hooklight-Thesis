/* Integration: HOOKLIGHT_CSP_QA_BASE must point to a disposable API/web QA. */
const test=require('node:test'),assert=require('node:assert/strict');
const base=process.env.HOOKLIGHT_CSP_QA_BASE;
test('inert preview preserves CSS under CSP without scripts, navigation or external requests',{skip:!base},async()=>{
 const {chromium}=require('playwright');
 const browser=await chromium.launch({headless:true,...(process.env.HOOKLIGHT_QA_BROWSER?{executablePath:process.env.HOOKLIGHT_QA_BROWSER}:{})});
 try{
  const page=await browser.newPage(),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error'&&/Content Security|violates|Refused|Blocked script execution/.test(m.text()))errors.push(m.text());});
  page.on('request',r=>{if(r.url().includes('should-not-contact.example'))requests.push(r.url());});
  await page.goto(base+'/operator/');await page.waitForFunction(()=>Boolean(window.HooklightInertPreview));
  const result=await page.evaluate(async()=>{
   const frame=document.createElement('iframe');frame.id='preview-regression';document.body.append(frame);
   const html='<style>.note{color:rgb(12,34,56);padding:17px;background-image:url(https://should-not-contact.example/css)}</style><body style="background-color:rgb(240,241,242)"><p class="note" style="font-weight:700" onclick="parent.__previewExecuted=true">Contenido de prueba</p><script>parent.__previewExecuted=true</script><img src="https://should-not-contact.example/pixel"><noscript><img src="https://should-not-contact.example/noscript"></noscript><a href="https://should-not-contact.example/">Enlace inerte</a><form action="https://should-not-contact.example/"><input></form></body>';
   const mounted=await HooklightInertPreview.mount(frame,html),doc=frame.contentDocument,css=frame.contentWindow.getComputedStyle(doc.querySelector('.note'));
   const result={mounted,color:css.color,padding:css.padding,fontWeight:css.fontWeight,background:frame.contentWindow.getComputedStyle(doc.body).backgroundColor,executed:Boolean(window.__previewExecuted),scripts:doc.querySelectorAll('script').length,images:doc.querySelectorAll('img').length,href:doc.querySelector('a').getAttribute('href'),disabled:doc.querySelector('input').disabled,sandbox:frame.getAttribute('sandbox')};
   HooklightInertPreview.clear(frame);return result;
  });
  assert.deepEqual(result,{mounted:true,color:'rgb(12, 34, 56)',padding:'17px',fontWeight:'700',background:'rgb(240, 241, 242)',executed:false,scripts:0,images:0,href:null,disabled:true,sandbox:'allow-same-origin'});
  await page.waitForFunction(()=>!document.querySelector('#preview-regression').contentDocument.body?.textContent);
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
 }finally{await browser.close();}
});
