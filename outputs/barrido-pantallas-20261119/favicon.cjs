// Derive the site icon from the panel's existing Hooklight mark.
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1117-835-0_26.1117.835.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const ROOT=path.resolve(__dirname,'../..');
(async()=>{
 const svg=fs.readFileSync(ROOT+'/project/web/favicon.svg','utf8');
 const browser=await chromium.launch({headless:true,executablePath:ROOT+'/outputs/p4-guard-20261117/navegador/chromium-1234/chrome-win64/chrome.exe'}),p=await browser.newPage({viewport:{width:64,height:64},deviceScaleFactor:1});
 await p.setContent('<style>html,body{margin:0;width:64px;height:64px}svg{width:64px;height:64px}</style>'+svg);
 const png=await p.screenshot({omitBackground:true});await browser.close();
 // ICO directory entry containing a standard PNG payload (64 x 64, RGBA).
 const header=Buffer.alloc(22);header.writeUInt16LE(1,2);header.writeUInt16LE(1,4);header[6]=64;header[7]=64;header.writeUInt16LE(1,10);header.writeUInt16LE(32,12);header.writeUInt32LE(png.length,14);header.writeUInt32LE(22,18);
 const ico=Buffer.concat([header,png]);
 for(const dir of ['project/web','project/hooklight-ai/api/app/static'])fs.writeFileSync(ROOT+'/'+dir+'/favicon.ico',ico);
 for(const dir of ['project/web','project/hooklight-ai/api/app/static']){
  const files=fs.readdirSync(ROOT+'/'+dir,{recursive:true}).filter(f=>f.endsWith('.html'));
  for(const f of files){const file=ROOT+'/'+dir+'/'+f;let s=fs.readFileSync(file,'utf8');if(!/<head[\s>]/i.test(s))continue;s=s.replace(/\s*<link\b[^>]*\brel=["'](?:shortcut )?icon["'][^>]*>/gi,'');s=s.replace(/(<head[^>]*>)/i,'$1\n  <link rel="icon" type="image/x-icon" href="/favicon.ico">');fs.writeFileSync(file,s);}
 }
 console.log('Icono generado desde el emblema del panel; páginas actualizadas.');
})().catch(e=>{console.error(e);process.exitCode=1;});
