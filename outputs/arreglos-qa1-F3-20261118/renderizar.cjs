const fs=require('fs'),path=require('path');
const {chromium}=require('playwright');
(async()=>{
 const root=__dirname;
 const cached=path.resolve(root,'../p4-guard-20261117/navegador/chromium-1234/chrome-win64/chrome.exe');
 const browser=await chromium.launch(fs.existsSync(cached)?{executablePath:cached,headless:true}:{channel:'msedge',headless:true});
 const page=await browser.newPage({viewport:{width:1000,height:1200},deviceScaleFactor:1});
 await page.route(/^https?:/,r=>r.abort());
 const results=[];
 const sample=process.argv.includes('--sample');
 const metadata=JSON.parse(fs.readFileSync(path.join(root,'correos/metadatos.json'),'utf8'));
 for(const group of ['correos','informes']){
  if(sample&&group==='informes')continue;
  const dir=path.join(root,group);
  const selected=fs.readdirSync(dir).filter(n=>n.endsWith('.html')).sort();
  for(const file of sample?selected.slice(0,1):selected){
   await page.setContent(fs.readFileSync(path.join(dir,file),'utf8'),{waitUntil:'load'});
   if(group==='correos')await page.evaluate(meta=>{
    if(!meta)throw new Error('Falta sobre de correo');
    const header=document.createElement('section');
    header.style.cssText='font:14px/1.4 Arial,sans-serif;background:#fff8e7;border:1px solid #d8cba8;padding:16px;margin-bottom:20px;color:#233249;';
    for(const text of ['QA aislado · historial sintético · sin envío real',meta.organization_name+' · '+meta.name,
     'Asunto: '+meta.subject,'Remitente: '+meta.sender_name+' <'+meta.sender_email+'>',
     'Dificultad: '+meta.difficulty+' · Estado conservado: '+meta.status]){
     const p=document.createElement('p');p.style.margin='0 0 6px';p.textContent=text;header.appendChild(p);
    }
    document.body.prepend(header);
   },metadata[file.replace('.html','')]);
   await page.pdf({path:path.join(dir,file.replace('.html','.pdf')),format:'A4',printBackground:true,preferCSSPageSize:true});
   await page.locator('body').screenshot({path:path.join(dir,file.replace('.html','.png'))});
   const body=await page.locator('body').innerText();
   if(body.includes('{{')||body.includes('undefined'))throw new Error('Marcador visible en '+file);
   if(group==='informes'){
    if(await page.getByRole('heading',{name:'El correo que recibieron y sus señales',exact:true}).count()!==1)throw new Error('Falta sección del correo en '+file);
    if(!body.includes(metadata[file.replace('.html','')].subject))throw new Error('Falta asunto acreditado en '+file);
   }
   results.push({file:group+'/'+file,renderer:'Chromium Edge',text_chars:body.length});
  }
 }
 await browser.close();
 fs.writeFileSync(path.join(root,sample?'renderizado-muestra.json':'renderizado.json'),JSON.stringify(results,null,2));
 console.log(JSON.stringify({pdfs:results.length,emails:results.filter(x=>x.file.startsWith('correos')).length,reports:results.filter(x=>x.file.startsWith('informes')).length}));
})().catch(e=>{console.error(e);process.exit(1)});
