/* Render an already downloaded official SVG as a bounded local PNG. No network. */
const {chromium}=require('playwright'),fs=require('node:fs/promises');
(async()=>{
 const [source,output]=process.argv.slice(2),svg=await fs.readFile(source),browser=await chromium.launch({headless:true,channel:'msedge'});
 try{const page=await browser.newPage({viewport:{width:72,height:72},deviceScaleFactor:1});await page.route('**/*',route=>route.abort());await page.setContent('<style>html,body{margin:0;background:transparent}img{display:block;width:72px;height:72px;object-fit:contain}</style><img alt="" src="data:image/svg+xml;base64,'+svg.toString('base64')+'">');await page.locator('img').evaluate(img=>img.decode());await page.screenshot({path:output,omitBackground:true});console.log(JSON.stringify({status:'PASS',width:72,height:72,network:false}));}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
