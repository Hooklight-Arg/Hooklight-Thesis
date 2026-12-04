const {chromium}=require('playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const out=process.argv[2],browser=await chromium.launch({headless:true,channel:'msedge'}),checks=[];await fs.mkdir(out,{recursive:true});
 try{for(const width of [1440,390]){
  const page=await browser.newPage({viewport:{width,height:1000}}),external=[];
  await page.route('**/*',route=>{const url=route.request().url();if(url.startsWith('http://127.0.0.1:8791/')||url.startsWith('data:'))return route.continue();external.push(url);return route.abort();});
  await page.goto('http://127.0.0.1:8791/',{waitUntil:'networkidle'});
  assert.equal(await page.locator('article').count(),8);
  for(let i=0;i<8;i++){
   const card=page.locator('article').nth(i);await card.scrollIntoViewIfNeeded();
   const frame=await card.locator('iframe').elementHandle().then(e=>e.contentFrame());
   await frame.locator('img[src^="data:image/png;base64,"]').waitFor();
   const image=await frame.locator('img[src^="data:image/png;base64,"]').evaluate(n=>({loaded:n.complete&&n.naturalWidth>0,width:n.naturalWidth}));
   assert.ok(image.loaded);assert.equal(await frame.locator('a').count(),1);
   assert.ok(await frame.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
   if(i===0||i===5)await card.screenshot({path:path.join(out,`sample-${i}-${width}.png`)});
  }
  assert.deepEqual(external,[]);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:path.join(out,`gallery-${width}.png`)});
  checks.push({width,logos_loaded:8,local_only:true,no_horizontal_overflow:true});await page.close();
 }}finally{await browser.close();}
 await fs.writeFile(path.join(out,'sample-ui.json'),JSON.stringify({result:'PASS',checks},null,2));console.log(JSON.stringify({result:'PASS',checks}));
})().catch(error=>{console.error(error);process.exit(1)});
