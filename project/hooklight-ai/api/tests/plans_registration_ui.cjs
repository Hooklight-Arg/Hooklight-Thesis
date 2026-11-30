/* Existing registration end to end, with account mail captured in an isolated QA file. */
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium,expect}=require('playwright/test');
const base=new URL(process.argv[2]);
const output=path.resolve(process.argv[3]);
const capture=path.resolve(process.argv[4]);
assert.ok(['127.0.0.1','localhost'].includes(base.hostname));
(async()=>{
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  await fs.mkdir(output,{recursive:true});
  try{
    for(const [index,entry] of ['/#plan-gratis','/planes?aud=persona&plan=free'].entries()){
      const context=await browser.newContext({viewport:{width:1440,height:1100},reducedMotion:'reduce'});
      const page=await context.newPage();
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(new URL(entry,base).href);
      const button=index===0?page.locator('#plan-gratis [data-product-signup]'):page.locator('[data-subscription-signup]');
      await button.click();
      const dialog=page.locator('#product-account-dialog');
      const email=`registro-niveles-${Date.now()}-${index}@example.com`;
      await dialog.locator('[data-account-login] [name="email"]').fill(email);
      const sent=page.waitForResponse(r=>new URL(r.url()).pathname==='/v1/auth/account/register'&&r.request().method()==='POST');
      await dialog.locator('[data-account-login] button[type="submit"]').click();
      const response=await sent;
      assert.equal(response.status(),202);
      const destination=response.request().postDataJSON().return_to;
      if(index===0) assert.equal(destination,'/#plan-gratis');
      else assert.match(destination,/^\/planes\?aud=persona&plan=free#resumen-suscripcion$/);
      await expect.poll(async()=>{try{return JSON.parse(await fs.readFile(capture,'utf8')).email;}catch{return '';}}).toBe(email);
      const mail=JSON.parse(await fs.readFile(capture,'utf8'));
      await page.goto(new URL('/#'+mail.fragment+'='+mail.token,base).href);
      await expect(dialog.locator('[data-step-form] [name="password"]')).toBeVisible();
      const password='Solo-QA-Planes-2026!';
      await dialog.locator('[data-step-form] [name="password"]').fill(password);
      await dialog.locator('[data-step-form] [name="confirmation"]').fill(password);
      await dialog.getByRole('button',{name:'Activar mi cuenta',exact:true}).click();
      if(index===0) await expect(page).toHaveURL(new URL('/#plan-gratis',base).href);
      else {
        await expect(page).toHaveURL(/\/planes\?aud=persona&plan=free#resumen-suscripcion$/);
        await expect(page.locator('[data-subscription-description]')).toHaveText('Gratis');
        await expect(page.locator('[data-subscription-price]')).toHaveText('USD 0');
      }
      await expect.poll(()=>page.evaluate(()=>window.HooklightProductAccess?.state().ent?.plan?.code)).toBe('free');
      await page.screenshot({path:path.join(output,index===0?'registro-landing-completado.png':'registro-planes-completado.png')});
      assert.deepEqual(errors,[]);
      console.log(`${index===0?'Landing':'/planes'}: mismo modal, alta real en QA, verificación capturada, cuenta Gratis y retorno correcto OK`);
      await context.close();
    }
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
