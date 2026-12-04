const { chromium } = require('playwright');
const { pathToFileURL } = require('url');
const path = require('path');
const fs = require('fs');
(async () => {
  const output = path.resolve(__dirname, '../../../../../outputs/catalog-research-20261029');
  const data = JSON.parse(fs.readFileSync(path.join(output, 'coverage.json'), 'utf8'));
  const browser = await chromium.launch({headless:true,channel:'msedge'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    let external=0;
    await page.route(/^https?:/, route => { external++; return route.abort(); });
    await page.goto(pathToFileURL(path.join(output,'index.html')).href);
    if(await page.locator('tbody tr').count()!==data.totals.catalog) throw Error('Incomplete catalog');
    await page.screenshot({path:path.join(output,'coverage-desktop.png')});
    await page.locator('#filter').fill('BBVA');
    if(await page.locator('tbody tr:visible').count()!==1) throw Error('Incremental filter failed');
    await page.locator('tbody tr:visible summary').click();
    await page.screenshot({path:path.join(output,'evidence-bbva.png')});
    await page.setViewportSize({width:390,height:844});
    await page.screenshot({path:path.join(output,'coverage-mobile.png')});
    if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1)) throw Error('Page overflow');
    await page.locator('#filter').fill('');
    if(await page.locator('tbody tr:visible').count()!==data.totals.catalog) throw Error('Filter reset failed');
    if(external) throw Error('External request');
    const result={result:'PASS',catalog_rows:data.totals.catalog,incremental_filter:true,mobile_no_page_overflow:true,external_requests:external};
    fs.writeFileSync(path.join(output,'ui.json'),JSON.stringify(result,null,2));
    process.stdout.write(JSON.stringify(result));
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exit(1)});
