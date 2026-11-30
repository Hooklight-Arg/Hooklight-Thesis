/* Fixed personal mini-plans, real candidate API, synthetic profile and local mail capture. */
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium,expect}=require('playwright/test');
const base=new URL(process.argv[2]);
const output=path.resolve(process.argv[3]);
assert.ok(['127.0.0.1','localhost'].includes(base.hostname));
(async()=>{
  const session=JSON.parse(await fs.readFile(process.argv[4],'utf8'));
  await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  try{
    for(const [width,theme] of [[1440,'light'],[1440,'dark'],[390,'light'],[390,'dark'],[320,'dark']]){
      const context=await browser.newContext({viewport:{width,height:1100},colorScheme:theme,reducedMotion:'reduce'});
      await context.addInitScript(token=>sessionStorage.setItem('hooklight_product_token',token),session.token);
      const page=await context.newPage();
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(new URL('/planes?aud=persona&plan=free',base).href);
      await page.evaluate(()=>document.fonts.ready);
      const panel=page.locator('#productos-sueltos-personas');
      await expect(panel.locator('summary')).toContainText('Para vos');
      await panel.locator('summary').click();
      await expect(panel.locator('input[type="number"]')).toHaveCount(0);
      const verify=panel.getByRole('link',{name:'Sumar Verify'});
      const guard=panel.getByRole('link',{name:'Sumar Guard'});
      const summary=panel.locator('[data-addon-summary]');
      const recommendation=panel.locator('[data-addon-recommendation]');
      await expect(verify).toBeVisible();
      await verify.click();
      await expect(summary).toHaveText('Sueltos elegidos: USD 5 / mes.');
      await expect(recommendation).toBeHidden();
      await verify.click();
      await expect(summary).toHaveText('Sueltos elegidos: USD 5 / mes.');
      assert.equal(JSON.parse(await page.evaluate(()=>HooklightPlanFlow.contactParams().get('addons'))).verify_pack_30,1);
      await guard.click();
      await expect(summary).toHaveText('Sueltos elegidos: USD 11 / mes.');
      await expect(recommendation).toContainText('Por casi lo mismo, el Plus te da todo ilimitado. USD 10 / mes');
      const form=page.locator('#contact-form');
      await expect(form.locator('[name="name"]')).toHaveValue(session.name);
      await expect(form.locator('[name="email"]')).toHaveValue(session.email);
      await expect(form.locator('[name="message"]')).toHaveValue(/1 × Verify suelto/);
      await expect(form.locator('[name="message"]')).toHaveValue(/1 × Guard suelto/);
      await expect(form.locator('[data-contact-addon-notice]')).toContainText('USD 11 / mes');
      const bounds=await panel.boundingBox();
      await page.setViewportSize({width,height:Math.max(1100,Math.ceil(bounds.height)+80)});
      await panel.screenshot({path:path.join(output,`${width}-${theme}-persona.png`),animations:'disabled'});
      await page.locator('#contacto').screenshot({path:path.join(output,`${width}-${theme}-contacto-persona.png`)});
      await panel.getByRole('button',{name:'Quitar Guard de la selección'}).click();
      await expect(summary).toHaveText('Sueltos elegidos: USD 5 / mes.');
      await expect(recommendation).toBeHidden();
      await expect(form.locator('[name="message"]')).not.toHaveValue(/Guard suelto/);
      await guard.click();
      await expect(form.locator('[data-contact-addon-notice]')).toContainText('USD 11 / mes');
      await form.locator('[data-contact-addon-notice]').getByRole('link',{name:'Quiero Plus'}).click();
      await expect(form.locator('[name="need"]')).toHaveValue('plus');
      await expect(form.locator('[data-contact-addon-notice]')).toBeHidden();
      await page.goBack();
      await expect(form.locator('[name="message"]')).toHaveValue(/1 × Guard suelto/);
      if(width===1440 && theme==='light'){
        await form.locator('[name="privacy_accepted"]').check();
        const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/v1/public/contact' && r.request().method()==='POST');
        await form.getByRole('button',{name:'Enviar consulta'}).click();
        const sent=await response;
        assert.equal(sent.status(),202);
        assert.deepEqual(sent.request().postDataJSON().addon_selection,{verify_pack_30:1,guard_pack_60:1});
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      assert.deepEqual(errors,[]);
      console.log(`${width}px ${theme}: sin contador, selección fija e idempotente, Plus, perfil y contacto OK`);
      await context.close();
    }
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
