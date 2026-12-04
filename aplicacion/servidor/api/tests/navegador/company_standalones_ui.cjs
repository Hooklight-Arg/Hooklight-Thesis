/* Real company quote API and disposable PostgreSQL; contact delivery is a local capture. */
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium,expect}=require('playwright/test');
const base=new URL(process.argv[2]);
const output=path.resolve(process.argv[3]);
const endpoint='/v1/plans/company/quote';
const usd=n=>'USD '+new Intl.NumberFormat('es-AR',{maximumFractionDigits:2}).format(n);
assert.ok(['127.0.0.1','localhost'].includes(base.hostname));
(async()=>{
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  await fs.mkdir(output,{recursive:true});
  try{
    for(const [width,theme] of [[1440,'light'],[1440,'dark'],[390,'light'],[390,'dark'],[320,'dark']]){
      const context=await browser.newContext({viewport:{width,height:1100},colorScheme:theme,reducedMotion:'reduce'});
      const page=await context.newPage();
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.goto(new URL('/planes?aud=empresa&plan=pro&tramo=10',base).href);
      const panel=page.locator('#productos-sueltos');
      await expect(panel.locator('summary')).toContainText('Para tu equipo');
      await panel.locator('summary').click();
      const pro=page.locator('#pro-quote-value');
      for(const [radio,size,prices,proPrice,label] of [
        ['≤10',10,[7,7,6,15],25,'hasta 10 empleados'],
        ['11–50',50,[14,14,12,30],49,'11–50 empleados'],
        ['51–100',100,[28,28,24,60],99,'51–100 empleados'],
      ]){
        await page.getByRole('radio',{name:radio,exact:true}).check();
        await expect(pro).toHaveText(usd(proPrice));
        await expect(panel.locator('[data-company-price]')).toHaveText(prices.map(p=>usd(p)+' / mes'));
        await expect(panel.locator('[data-company-team]')).toHaveText(Array(4).fill('para '+label));
        const total=prices.reduce((a,b)=>a+b,0);
        const percent=Math.round((total-proPrice)/total*100);
        await expect(panel.locator('[data-company-comparison]')).toContainText(`~${percent}% menos`);
        await expect(panel.locator('[data-company-comparison]')).toContainText(`Sueltos: ${usd(total)} / mes. Pro: ${usd(proPrice)} / mes.`);
        const bounds=await panel.boundingBox();
        await page.setViewportSize({width,height:Math.max(1100,Math.ceil(bounds.height)+80)});
        await panel.screenshot({path:path.join(output,`${width}-${theme}-empresa-${size}.png`),animations:'disabled'});
      }
      await page.getByRole('radio',{name:'100+',exact:true}).check();
      const size=page.getByRole('spinbutton',{name:'Cantidad exacta (101 o más)'});
      const response=page.waitForResponse(r=>r.url().includes(endpoint+'?personas=135'));
      await size.fill('135');
      assert.equal((await response).status(),200);
      await expect(pro).toHaveText('Contactanos');
      await expect(panel.locator('[data-company-price]')).toHaveText(Array(4).fill('Contactanos'));
      await expect(panel.locator('[data-company-comparison]')).not.toContainText('%');
      await panel.screenshot({path:path.join(output,`${width}-${theme}-empresa-contactanos.png`),animations:'disabled'});
      await panel.getByRole('link',{name:'Sumar Simulator'}).click();
      const form=page.locator('#contact-form');
      await expect(form.locator('[name="message"]')).toHaveValue(/Simulator.*135 empleados/);
      await expect(form.locator('[name="pro_size"]')).toBeDisabled();
      assert.equal(new URL(page.url()).searchParams.get('tramo'),'135');
      assert.equal(new URL(page.url()).searchParams.has('addons'),false);
      await form.locator('[data-contact-addon-notice]').getByRole('link',{name:'Contactanos por Pro'}).click();
      await expect(form.locator('[name="pro_size"]')).toHaveValue('135');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      assert.deepEqual(errors,[]);
      console.log(`${width}px ${theme}: cuatro precios por tramo, ahorro real, etiquetas, 100+ y contacto de equipo OK`);
      await context.close();
    }
    const page=await browser.newPage();
    await page.goto(new URL('/#planes',base).href);
    const pro=page.locator('#pro-quote-value');
    await expect(pro).toHaveText('USD 25');
    const q50=await (await page.request.get(new URL(endpoint+'?personas=50',base).href)).json();
    await page.route('**'+endpoint+'?personas=50',async route=>{
      await new Promise(resolve=>setTimeout(resolve,400));
      await route.fulfill({json:q50}).catch(()=>{});
    });
    const old=page.waitForRequest(r=>r.url().includes(endpoint+'?personas=50'));
    await page.getByRole('radio',{name:'11–50',exact:true}).check();
    await old;
    await page.getByRole('radio',{name:'51–100',exact:true}).check();
    await expect(pro).toHaveText('USD 99');
    await page.unrouteAll({behavior:'wait'});
    await expect(pro).toHaveText('USD 99');
    await page.route('**'+endpoint+'?personas=50',r=>r.fulfill({status:503,json:{detail:'QA'}}));
    await page.getByRole('radio',{name:'11–50',exact:true}).check();
    await expect(pro).toHaveText('La cotización no está disponible en este momento.');
    await expect(page.locator('[data-company-price]')).toHaveText(Array(4).fill('La cotización no está disponible en este momento.'));
    await page.unrouteAll({behavior:'wait'});
    await page.getByRole('button',{name:'Volver a cotizar'}).click();
    await expect(pro).toHaveText('USD 49');
    console.log('Respuesta vieja, fallo y reintento: Pro y cuatro sueltos se actualizan juntos sin precios obsoletos OK');
    await page.goto(new URL('/planes?aud=empresa&tramo=50&productos=verify,guard,academy,simulator',base).href);
    const form=page.locator('#contact-form');
    await expect(form.locator('[name="message"]')).toHaveValue(/Verify, Guard, Academy, Simulator.*11–50 empleados/);
    await expect(form.locator('[data-contact-addon-notice]')).toContainText('USD 70 / mes');
    await form.locator('[name="name"]').fill('Equipo QA');
    await form.locator('[name="email"]').fill('equipo-qa@example.com');
    await form.locator('[name="privacy_accepted"]').check();
    const sent=page.waitForResponse(r=>new URL(r.url()).pathname==='/v1/public/contact' && r.request().method()==='POST');
    await form.getByRole('button',{name:'Enviar consulta'}).click();
    const delivery=await sent;
    assert.equal(delivery.status(),202);
    assert.equal(Object.hasOwn(delivery.request().postDataJSON(),'addon_selection'),false);
    console.log('Contacto de equipo: productos y tramo persistidos en el mensaje sin solicitar mini-planes personales OK');
    await page.close();
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
