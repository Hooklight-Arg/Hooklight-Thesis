const {serveTestAsset}=require('../support/offline_assets.cjs');
/* Isolated Operator login: synthetic credentials, no backend or native vault writes. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');

(async () => {
  const output = process.argv[2];
  await fs.mkdir(output, {recursive:true});
  const browser = await chromium.launch({headless:true, channel:'msedge'});
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({viewport:{width, height:900}});
      await context.addInitScript(() => {
        window.savedFixtures = [];
        window.PasswordCredential = class {
          constructor(form) { this.id=form.elements.email.value; this.password=form.elements.password.value; }
        };
        Object.defineProperty(navigator, 'credentials', {configurable:true, value:{
          store: async credential => {
            if (window.denySave) throw new Error('Synthetic user declined');
            window.savedFixtures.push({id:credential.id, password:credential.password});
          },
        }});
      });
      const page = await context.newPage();
      const errors=[];
      page.on('pageerror', e=>errors.push(e.message));
      let allowed=false, loginCalls=0;
      await page.route('**/*', async route => {
    if(await serveTestAsset(route)) return;
        const url=new URL(route.request().url());
        const reply=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
        assert.equal(url.origin,'http://127.0.0.1:8996');
        if(url.pathname==='/health/ready')return reply({mode:'local_safe'});
        if(url.pathname==='/v1/auth/capabilities')return reply({local_login_enabled:true,oidc_enabled:false,technical_token_enabled:false});
        if(url.pathname==='/v1/auth/local-login') {
          loginCalls++;
          assert.equal(route.request().method(),'POST');
          assert.equal(route.request().postDataJSON().password,'SyntheticPassword123!');
          return allowed?reply({access_token:'synthetic-token'}):reply({detail:'Credenciales incorrectas'},401);
        }
        // Stop after login to isolate password capture from unrelated workspaces.
        if(url.pathname==='/v1/auth/me')return reply({detail:'Synthetic temporary failure'},503);
        if(url.pathname.startsWith('/operator/')) {
          const file=url.pathname.slice('/operator/'.length)||'operator.html';
          assert.match(file,/^[a-z0-9.-]+$/i);
          return route.fulfill({body:await fs.readFile(path.join(__dirname,'../../app/static',file)),
            contentType:file.endsWith('.css')?'text/css':file.endsWith('.js')?'application/javascript':'text/html'});
        }
        return route.fulfill({status:404,body:''});
      });
      await page.goto('http://127.0.0.1:8996/operator/');
      const input=page.locator('#local-password'), toggle=page.locator('#toggle-local-password');
      await page.locator('#local-email').fill('qa@example.org');
      await input.fill('SyntheticPassword123!');
      assert.equal(await input.getAttribute('autocomplete'),'current-password');
      assert.equal(await page.locator('#local-login-form').getAttribute('method'),'post');
      await toggle.click();
      assert.equal(await input.getAttribute('type'),'text');
      assert.equal(await toggle.getAttribute('aria-label'),'Ocultar contraseña');
      assert.equal(await toggle.getAttribute('aria-pressed'),'true');
      assert.equal(loginCalls,0);
      await page.keyboard.press('Tab');
      await page.keyboard.press('Enter');
      assert.equal(await input.getAttribute('type'),'password');
      assert.equal(await toggle.getAttribute('aria-pressed'),'false');
      assert.equal(await input.inputValue(),'SyntheticPassword123!');
      await page.getByRole('button',{name:'Ingresar',exact:true}).click();
      await page.waitForFunction(()=>document.querySelector('#auth-message').textContent==='Credenciales incorrectas');
      assert.equal(await page.evaluate(()=>savedFixtures.length),0);
      assert.equal(await input.inputValue(),'');
      allowed=true;
      await input.fill('SyntheticPassword123!');
      await page.getByRole('button',{name:'Ingresar',exact:true}).click();
      await page.waitForFunction(()=>savedFixtures.length===1&&document.querySelector('#local-password').value==='');
      assert.equal(await page.evaluate(()=>savedFixtures[0].password),'SyntheticPassword123!');
      assert.equal(await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}).includes('SyntheticPassword123!')),false);
      // Declining native storage must not block an otherwise successful login.
      await page.evaluate(()=>{window.denySave=true;});
      await input.fill('SyntheticPassword123!');
      await page.getByRole('button',{name:'Ingresar',exact:true}).click();
      await page.waitForFunction(()=>document.querySelector('#local-password').value==='');
      assert.equal(await page.evaluate(()=>savedFixtures.length),1);
      // Browsers without PasswordCredential keep the usual autocomplete flow.
      await page.evaluate(()=>{delete window.PasswordCredential;});
      await input.fill('SyntheticPassword123!');
      await page.getByRole('button',{name:'Ingresar',exact:true}).click();
      await page.waitForFunction(()=>document.querySelector('#local-password').value==='');
      assert.equal(loginCalls,4);
      assert.deepEqual(errors,[]);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      await page.locator('#local-email').fill('');
      await page.evaluate(()=>{document.querySelector('#auth-message').textContent='';});
      await page.screenshot({path:path.join(output,`login-${width}.png`),fullPage:true});
      console.log(`PASS ${width}px: show/hide, keyboard, native save, declined/unsupported save, failed login, no app password storage`);
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
