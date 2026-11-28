/* Candidate API + disposable PostgreSQL; contact delivery must be a local capture.
   node subscription_addons_ui.cjs http://127.0.0.1:18847 output-dir synthetic.session.json */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium, expect} = require('playwright/test');
const base = new URL(process.argv[2]);
const output = path.resolve(process.argv[3]);
assert.ok(['127.0.0.1', 'localhost'].includes(base.hostname));

(async () => {
  const session = JSON.parse(await fs.readFile(process.argv[4], 'utf8'));
  await fs.mkdir(output, {recursive: true});
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  try {
    for (const [width, theme] of [[1440,'light'],[1440,'dark'],[390,'light'],[390,'dark'],[320,'dark']]) {
      const context = await browser.newContext({viewport:{width,height:1000},colorScheme:theme,reducedMotion:'reduce'});
      await context.addInitScript(token => sessionStorage.setItem('hooklight_product_token',token),session.token);
      const page = await context.newPage();
      const errors=[];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(new URL('/#productos-sueltos-personas',base).href);
      await page.evaluate(() => document.fonts.ready);
      const panel=page.locator('#productos-sueltos-personas');
      await panel.locator('summary').click();
      const verify=page.getByRole('spinbutton',{name:'Packs de Verify'});
      const guard=page.getByRole('spinbutton',{name:'Packs de Guard'});
      const notice=panel.locator('[data-addon-recommendation]');
      const summary=panel.locator('[data-addon-summary]');
      await expect(verify).toBeEnabled();
      await verify.fill('1');
      await expect(summary).toHaveText('Sueltos elegidos: USD 5 / mes.');
      await expect(notice).toBeHidden();
      await guard.fill('1');
      await expect(summary).toHaveText('Sueltos elegidos: USD 11 / mes.');
      await expect(notice).toContainText('Por casi lo mismo, el Plus te da todo ilimitado. USD 10 / mes');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const bounds=await panel.boundingBox();
      await page.setViewportSize({width,height:Math.max(1000,Math.ceil(bounds.height)+80)});
      await panel.screenshot({path:path.join(output,`${width}-${theme}-verify-guard.png`),animations:'disabled'});
      await guard.fill('0');
      await verify.fill('2');
      await expect(summary).toHaveText('Sueltos elegidos: USD 10 / mes.');
      await expect(notice).toBeVisible();
      await panel.screenshot({path:path.join(output,`${width}-${theme}-dos-verify.png`)});
      await verify.fill('0');
      await guard.fill('2');
      await expect(summary).toHaveText('Sueltos elegidos: USD 12 / mes.');
      await expect(notice).toBeVisible();
      await guard.fill('1');
      await expect(summary).toHaveText('Sueltos elegidos: USD 6 / mes.');
      await expect(notice).toBeHidden();
      await panel.getByRole('link',{name:'Sumar Verify'}).click();
      const form=page.locator('#contact-form');
      await expect(form.locator('[name="name"]')).toHaveValue(session.name);
      await expect(form.locator('[name="email"]')).toHaveValue(session.email);
      await expect(form.locator('[name="message"]')).toHaveValue(/1 × Verify suelto.*1 × Guard suelto/);
      await expect(form.locator('[data-contact-addon-notice]')).toContainText('USD 11 / mes');
      await page.locator('#contacto').screenshot({path:path.join(output,`${width}-${theme}-contacto.png`)});
      await form.locator('[data-contact-addon-notice]').getByRole('link',{name:'Quiero Plus'}).click();
      await expect(form.locator('[name="need"]')).toHaveValue('plus');
      await expect(form.locator('[data-contact-addon-notice]')).toBeHidden();
      await expect(form.locator('[name="message"]')).toHaveValue(/plan Plus/);
      // Request both packs, retaining the exact structured selection and profile.
      await page.goBack();
      await expect(form.locator('[name="message"]')).toHaveValue(/1 × Verify suelto.*1 × Guard suelto/);
      if (width===1440 && theme==='light') {
        await form.locator('[name="privacy_accepted"]').check();
        const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/v1/public/contact' && r.request().method()==='POST');
        await form.getByRole('button',{name:'Enviar consulta'}).click();
        const sent=await response;
        assert.equal(sent.status(),202);
        const payload=sent.request().postDataJSON();
        assert.deepEqual(payload.addon_selection,{verify_pack_30:1,guard_pack_60:1});
        assert.equal(payload.name,session.name);
        assert.equal(payload.email,session.email);
        await expect(page.locator('#contact-status')).toHaveText('Recibimos tu consulta, te respondemos a la brevedad.');
      }
      assert.deepEqual(errors,[]);
      console.log(`${width}px ${theme}: precios, 1+1, 2 Verify, 2 Guard, perfil, contacto y recomendación OK`);
      await context.close();
    }
    const context=await browser.newContext({viewport:{width:1440,height:1100},colorScheme:'light',reducedMotion:'reduce'});
    const page=await context.newPage();
    await page.goto(new URL('/#planes',base).href);
    const company=page.locator('#planes-empresas');
    await page.getByRole('tab',{name:'Empresas',exact:true}).click();
    await company.locator('#productos-sueltos summary').click();
    await company.getByRole('spinbutton',{name:'Packs de Verify'}).fill('100');
    const notice=company.locator('[data-addon-recommendation-company]');
    await expect(notice).toContainText('Te conviene el Pro: Verify y Guard sin tope comercial');
    await expect(company.locator('[data-addon-summary-company]')).toHaveText('Sueltos elegidos: USD 500 / mes.');
    await page.getByRole('radio',{name:'100+',exact:true}).check();
    await page.getByRole('spinbutton',{name:'Cantidad exacta (101 o más)'}).fill('135');
    const quote=await (await page.request.get(new URL('/v1/plans/pro/quote?personas=135',base).href)).json();
    const price='USD '+new Intl.NumberFormat('es-AR',{maximumFractionDigits:2}).format(quote.price_usd);
    await expect(notice).toContainText(price+' / mes');
    await company.locator('#productos-sueltos').screenshot({path:path.join(output,'empresa-pro-135.png')});
    await notice.getByRole('link',{name:'Quiero Pro'}).click();
    await expect(page.locator('#contact-form [name="need"]')).toHaveValue('pro');
    await expect(page.locator('#contact-form [name="pro_size"]')).toHaveValue('135');
    console.log('Empresas: catálogo real, recomendación de Pro por tramo 135 y contacto con tamaño OK');
    await context.close();
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
