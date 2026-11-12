/* Offline responsive/print QA for the owned report HTML. No application session. */
const {pathToFileURL} = require('node:url');
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.HOOKLIGHT_PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const input = path.resolve(process.argv[2]);
  const out = path.resolve(process.argv[3]);
  fs.mkdirSync(out, {recursive: true});
  const browser = await chromium.launch({headless: true, ...(process.env.HOOKLIGHT_REPORT_BROWSER_CHANNEL ? {channel:process.env.HOOKLIGHT_REPORT_BROWSER_CHANNEL} : {})});
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({viewport: {width, height: 1000}});
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.route('https://**', route => route.abort());
      await page.goto(pathToFileURL(input).href);
      const dimensions = await page.evaluate(() => ({
        viewport: innerWidth,
        scroll: document.documentElement.scrollWidth,
        clipped: [...document.querySelectorAll('.bcard, .area, .score, .rec')]
          .filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.className),
        plans: [...document.querySelectorAll('.pack .pname')].map(node => node.textContent),
        catalogue:document.querySelectorAll('.cat,.prod').length,
        outcome:document.querySelector('.outcome-headline')?.textContent,
        hints:document.querySelectorAll('div.hint').length,
      }));
      assert.ok(dimensions.scroll <= width, JSON.stringify(dimensions));
      assert.deepEqual(dimensions.clipped, []);
      assert.deepEqual(dimensions.plans,['Capacitar al equipo','Capacitar y volver a medir','Acompañamiento continuo']);
      assert.equal(dimensions.catalogue,0);
      assert.ok(dimensions.outcome.includes('6 de 10'));
      assert.equal(dimensions.hints,0);
      assert.deepEqual(errors, []);
      await page.screenshot({path: path.join(out, `${width}.png`), fullPage: true});
      await page.emulateMedia({media: 'print'});
      const print = await page.evaluate(() => ({
        pageBreaks:[...document.querySelectorAll('.pagebreak')].map(node=>getComputedStyle(node).breakAfter),
        separators:[...document.querySelectorAll('.pagebreak')].map(node=>getComputedStyle(node).display),
        proposalBreak:getComputedStyle(document.querySelector('#propuesta')).breakBefore,
      }));
      assert.ok(print.pageBreaks.every(value=>value==='auto'));
      assert.ok(print.separators.every(value=>value==='none'));
      assert.equal(print.proposalBreak,'auto');
      console.log(JSON.stringify({width, status: 'PASS', ...dimensions, print}));
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
