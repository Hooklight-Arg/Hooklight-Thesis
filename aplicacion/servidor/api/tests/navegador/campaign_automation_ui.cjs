/* Real frontend controllers + synthetic API responses exported by the PG validator. */
const {chromium}=require('playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const output=path.resolve(process.argv[2]),assets=path.resolve(__dirname,'../../app/static');
 const fixture=JSON.parse(await fs.readFile(path.join(output,'integration/ui-fixture.json'),'utf8'));
 const browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];
 try{
  for(const width of [1440,390]){
   const context=await browser.newContext({viewport:{width,height:1100},timezoneId:'America/Argentina/Buenos_Aires'});
   const page=await context.newPage(),errors=[];
   page.on('pageerror',error=>errors.push(error.message));
   await page.route('**/*',route=>route.abort());
   await page.route('http://127.0.0.1:32109/',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html></html>'}));
   await page.goto('http://127.0.0.1:32109/');
   await page.setContent('<!doctype html><html lang="es" data-theme="dark"><head><meta charset="UTF-8"></head><body><main style="max-width:1100px;margin:24px auto;padding:16px"><p class="eyebrow">CAMPAÑA · VISTA LOCAL DE REVISIÓN</p><h1>Simulación Empresa Faro Sintética</h1><div id="preview-host"></div></main></body></html>');
   await page.addStyleTag({path:path.join(assets,'operator.css')});
   await page.addScriptTag({path:path.join(assets,'revision-review.js')});
   await page.addScriptTag({path:path.join(assets,'operator-flow.js')});
   await page.evaluate(async fixture=>{
    window.reviewWrites=[];window.saved=0;
    const E=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    window.flow=createOperatorFlow({escapeHtml:E,context:()=>({user:{email:'operator@example.org',role:'platform_admin',organization_id:fixture.organization_id}}),
      ask:async()=>'',onSaved:async()=>{window.saved++;},api:async(url,options)=>{
       if(options){window.reviewWrites.push({url,body:JSON.parse(options.body)});return {saved:true};}
       if(url.endsWith('/settings'))return fixture.settings;
       if(url.endsWith('/batch-review/preview'))return fixture.preview;
       throw new Error('Unexpected read '+url);
      }});
    await flow.campaignReview(document.getElementById('preview-host'),{id:fixture.campaign_id,state:'draft'});
   },fixture);
   await page.getByText('Editar configuración',{exact:true}).click();
   assert.equal(await page.locator('select[name="difficulty"]').inputValue(),'alta');
   for(const name of ['name','difficulty','start_date','end_date','campaign_goal'])assert.equal(await page.locator(`[name="${name}"]`).isEnabled(),true);
   await page.screenshot({path:path.join(output,`campaign-review-${width}.png`),fullPage:true});
   await page.getByRole('button',{name:'Ver muestra y excepciones para aprobar en lote'}).click();
   assert.equal(await page.locator('[data-batch-content] iframe').count(),3);
   assert.equal(await page.locator('[data-batch-content] a[href^="#/emails/"]').count(),4);
   assert.equal(await page.evaluate(()=>window.reviewWrites.length),0);
   assert.equal(await page.locator('[data-approve-batch]').isEnabled(),true);
   assert.equal(await page.locator('[data-batch-content]').getByText('Excepciones · revisión individual obligatoria').count(),1);
   for(const iframe of await page.locator('[data-batch-content] iframe').all()){
    await iframe.scrollIntoViewIfNeeded();const frame=await (await iframe.elementHandle()).contentFrame();
    await frame.waitForFunction(()=>Boolean(document.body?.textContent?.trim()),null,{polling:100,timeout:5000});
   }
   await page.locator('.campaign-batch-sample').first().screenshot({path:path.join(output,`batch-sample-${width}.png`)});
   await page.locator('.campaign-batch-exception').screenshot({path:path.join(output,`batch-exception-${width}.png`)});
   await page.locator('[data-approve-batch]').click();
   await page.waitForFunction(()=>window.reviewWrites.length===1);
   const writes=await page.evaluate(()=>window.reviewWrites);
   assert.equal(writes.length,1);assert.equal(writes[0].body.preview_hash,fixture.preview.preview_hash);
   assert.equal(writes[0].body.confirmation,'APROBAR VALIDADOS');assert.equal(writes[0].body.include_exceptions,undefined);
   await page.locator('[name="name"]').fill('Nombre elegido por la administradora');
   await page.locator('[name="difficulty"]').selectOption('baja');
   await page.getByRole('button',{name:'Guardar configuración',exact:true}).click();
   assert.equal((await page.evaluate(()=>window.reviewWrites)).at(-1).body.name,'Nombre elegido por la administradora');
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   assert.deepEqual(errors,[]);checks.push(`campaign_edit_batch_sample_exceptions_individual_links_no_autowrite_${width}`);
   // Inspect the actual intake markup and the default; no script/provider traffic.
   await page.setContent(await fs.readFile(path.join(assets,'intake.html'),'utf8'));
   await page.addStyleTag({path:path.join(assets,'intake.css')});
   assert.equal(await page.locator('[name="campaign_difficulty"]').inputValue(),'media');
   for(const difficulty of ['baja','media','alta']){await page.locator('[name="campaign_difficulty"]').selectOption(difficulty);assert.equal(await page.locator('[name="campaign_difficulty"]').inputValue(),difficulty);}
   await page.locator('[name="campaign_difficulty"]').selectOption('media');
   await page.locator('#campaign-difficulty').locator('xpath=ancestor::section').screenshot({path:path.join(output,`intake-difficulty-${width}.png`)});
   checks.push(`intake_difficulty_default_and_three_options_${width}`);
   await context.close();
  }
 }finally{await browser.close();}
 await fs.writeFile(path.join(output,'ui-results.json'),JSON.stringify({passed:checks.length,checks,scope:'real controllers with isolated API fixtures; no installed runtime or manual acceptance'},null,2));
 console.log(JSON.stringify({passed:checks.length,checks}));
})().catch(error=>{console.error(error);process.exitCode=1;});
