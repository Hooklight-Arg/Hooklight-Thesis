/* Use only a disposable QA database and synthetic administrator session. */
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium,expect}=require('playwright/test');
const base=new URL(process.argv[2]);
const output=path.resolve(process.argv[3]);
assert.ok(['127.0.0.1','localhost'].includes(base.hostname));
(async()=>{
  const session=JSON.parse(await fs.readFile(process.argv[4],'utf8'));
  const browser=await chromium.launch({headless:true,channel:'msedge'});
  try{
    const context=await browser.newContext({viewport:{width:1440,height:1200},reducedMotion:'reduce'});
    await context.addInitScript(token=>sessionStorage.setItem('hooklight_operator_token',token),session.token);
    const page=await context.newPage();
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>new URL(route.request().url()).origin===base.origin?route.continue():route.abort());
    await page.goto(new URL(`/operator/#/administration/plans/subscribers?subscriber=${session.subscriber_id}`,base).href);
    await expect(page.getByRole('heading',{name:'Add-ons mensuales'})).toBeVisible();
    await page.getByRole('button',{name:'Habilitar add-on'}).click();
    const editor=page.locator('.ent-editor');
    await editor.locator('[name="addon_code"]').selectOption('guard_pack_60');
    await editor.locator('[name="quantity"]').fill('2');
    await editor.locator('[name="reason"]').fill('Alta sintética para QA de add-ons');
    await editor.getByRole('button',{name:'Guardar cambios'}).click();
    const grants=page.locator('[data-addons]');
    await expect(grants).toContainText('guard_pack_60 · 120 de cuota mensual · Activo');
    await expect(page.locator('[data-history]')).toContainText('Alta de guard_pack_60');
    await fs.mkdir(output,{recursive:true});
    await page.locator('.ent-subscriber-detail').screenshot({path:path.join(output,'administracion-alta.png')});
    await grants.getByRole('button',{name:'Cancelar add-on'}).click();
    await editor.locator('[name="reason"]').fill('Baja sintética al cerrar QA');
    await editor.getByRole('button',{name:'Guardar cambios'}).click();
    await expect(grants).toContainText('guard_pack_60 · 120 de cuota mensual · Cancelado');
    await expect(page.locator('[data-history]')).toContainText('Cancelación de guard_pack_60');
    await page.locator('.ent-subscriber-detail').screenshot({path:path.join(output,'administracion-baja.png')});
    assert.deepEqual(errors,[]);
    console.log('Administración real en QA: alta de dos packs Guard, auditoría, remonte del detalle y cancelación OK');
    await context.close();
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
