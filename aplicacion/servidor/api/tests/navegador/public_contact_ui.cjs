/* Candidate API + disposable PostgreSQL + isolated SMTP capture only.
   node public_contact_ui.cjs http://127.0.0.1:18840 output-dir [synthetic-session.json] */
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium, expect} = require('playwright/test');
const base = new URL(process.argv[2]);
const output = path.resolve(process.argv[3]);
assert.ok(['127.0.0.1', 'localhost'].includes(base.hostname), 'Solo QA local aislado');

(async () => {
  await fs.mkdir(output, {recursive: true});
  const session = process.argv[4] ? JSON.parse(await fs.readFile(process.argv[4], 'utf8')) : null;
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  try {
    for (const [width, theme, finalChoice] of [
      [1440, 'light', 'plus'], [1440, 'dark', 'pro'],
      [390, 'light', 'partner_reseller'], [390, 'dark', 'guard'],
    ]) {
      const context = await browser.newContext({viewport: {width, height: 1000}, colorScheme: theme, reducedMotion: 'reduce'});
      const page = await context.newPage();
      const errors = [];
      const sends = [];
      page.on('pageerror', error => errors.push(error.message));
      page.on('request', request => {
        assert.ok(!request.url().startsWith('mailto:'));
        if (request.method() === 'POST' && request.url().endsWith('/v1/public/contact')) sends.push(request.postDataJSON());
      });
      // Account comes from a synthetic user in this QA database, not a mocked profile.
      if (session && finalChoice === 'pro') await context.addInitScript(token => sessionStorage.setItem('hooklight_product_token', token), session.token);
      const contact = page.locator('#contact-form');
      const shot = async (step, locator) => {
        const fixed = page.locator('.site-header, .skip-link');
        const previous = await fixed.evaluateAll(elements => elements.map(element => {
          const value = element.style.visibility;
          element.style.visibility = 'hidden';
          return value;
        }));
        try {
          await locator.screenshot({path: path.join(output, `${width}-${theme}-${finalChoice}-${step}.png`), animations: 'disabled'});
        } finally {
          await fixed.evaluateAll((elements, values) => elements.forEach((element, index) => { element.style.visibility = values[index]; }), previous);
        }
      };
      if (width === 1440 && theme === 'light') {
        for (const [value, label] of [['10', 'hasta 10'], ['50', '11–50'], ['100', '51–100']]) {
          await page.goto(new URL('/#plan-pro', base).href);
          await page.locator(`[name="tramo-pro"][value="${value}"]`).check();
          await page.locator('[data-plan-choice="pro"]').click();
          await expect(contact.locator('[name="need"] option:checked')).toHaveText(`Pro · ${label} personas`);
          await page.reload();
          await expect(contact.locator('[name="message"]')).toHaveValue(new RegExp(label));
          await contact.locator('[name="need"]').selectOption('plus');
          await expect(contact.locator('[name="pro_size"]')).toBeDisabled();
        }
        for (const [solution, label, choice] of [['guard', 'Comprar Guard', 'guard'],
          ['simulator', 'Comprar Simulator', 'simulator'], ['partner', 'Quiero ser partner', 'partner']]) {
          await page.goto(new URL(`/soluciones/${solution}.html`, base).href);
          await page.getByRole('link', {name: label}).first().click();
          await expect(contact.locator('[name="need"]')).toHaveValue(choice);
          assert.ok((await contact.locator('[name="message"]').inputValue()).length >= 10);
        }
      }
      const choices = ['plus', 'pro', 'verify', 'guard', 'academy', 'simulator', 'partner_referred', 'partner_reseller'];
      for (const choice of [...choices.filter(value => value !== finalChoice), finalChoice]) {
        const anchor = ['plus'].includes(choice) ? 'plan-plus' : choice.startsWith('partner_') ? 'plan-clientes' : 'plan-pro';
        await page.goto(new URL('/#' + anchor, base).href);
        if (['verify', 'guard', 'academy', 'simulator'].includes(choice)) await page.locator('#productos-sueltos summary').click();
        if (choice === 'pro') {
          await page.getByRole('radio', {name: '100+', exact: true}).check();
          await page.locator('#pro-size').fill('135');
        }
        const link = page.locator(`[data-contact-need="${choice}"]:visible`).first();
        if (choice === finalChoice) await shot('01-quiero', link.locator('xpath=ancestor::article'));
        await link.click();
        await expect(page).toHaveURL(/\/planes\?.*#resumen-suscripcion$/);
        await expect(contact.locator('[name="need"]')).toHaveValue(choice);
        const message = contact.locator('[name="message"]');
        assert.ok((await message.inputValue()).length >= 10);
        if (choice === 'pro') {
          await expect(contact.locator('[name="pro_size"]')).toHaveValue('135');
          await expect(message).toHaveValue(/135 personas/);
          await expect(contact.locator('[name="need"] option:checked')).toHaveText('Pro · 135 personas');
        }
        if (choice === finalChoice) {
          if (session && choice === 'pro') {
            await expect(contact.locator('[name="name"]')).toHaveValue(session.name || 'Persona Contacto QA');
            await expect(contact.locator('[name="email"]')).toHaveValue(session.email || 'persona-contacto-qa@example.com');
          } else {
            await contact.locator('[name="name"]').fill('Contacto QA');
            await contact.locator('[name="email"]').fill('contacto-qa@example.com');
          }
          await message.fill((await message.inputValue()) + ' Quiero coordinar una demostración.');
          await contact.locator('[name="privacy_accepted"]').check();
          await shot('02-formulario', page.locator('#contacto'));
          const response = page.waitForResponse(response => response.url().endsWith('/v1/public/contact') && response.request().method() === 'POST');
          await contact.getByRole('button', {name: 'Enviar consulta'}).click();
          assert.equal((await response).status(), 202);
          await expect(page.locator('#contact-status')).toHaveText('Recibimos tu consulta, te respondemos a la brevedad.');
          for (const key of ['name', 'email', 'need', 'message', 'website', 'pro_size']) await expect(contact.locator(`[name="${key}"]`)).toHaveValue('');
          await expect(contact.locator('[name="privacy_accepted"]')).not.toBeChecked();
          assert.equal(new URL(page.url()).searchParams.has('contact'), false);
          await shot('03-enviado', page.locator('#contacto'));
          assert.equal(sends.length, 1);
          assert.equal(sends[0].need, choice);
          assert.ok(sends[0].message.endsWith('Quiero coordinar una demostración.'));
        }
      }
      // Failed submissions preserve the editable draft and enable a retry.
      await page.goto(new URL('/?contact=plus#contacto', base).href);
      await contact.locator('[name="name"]').fill('Contacto Error QA');
      await contact.locator('[name="email"]').fill('error-qa@example.com');
      await contact.locator('[name="privacy_accepted"]').check();
      const before = await contact.locator('[name="message"]').inputValue();
      await page.route('**/v1/public/contact', route => route.fulfill({status: 503, json: {detail: 'Fallo controlado de QA'}}));
      await contact.getByRole('button', {name: 'Enviar consulta'}).click();
      await expect(page.locator('#contact-status')).toHaveAttribute('data-error', 'true');
      await expect(contact.locator('[name="message"]')).toHaveValue(before);
      await expect(contact.getByRole('button', {name: 'Enviar consulta'})).toBeEnabled();
      assert.deepEqual(errors, []);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      console.log(`${width}px ${theme}: 8 CTA, borrador editable, envío 202, limpieza y error 503 controlado OK`);
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
