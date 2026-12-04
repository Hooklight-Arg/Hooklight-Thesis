/* Administration only. Entitlement decisions always come from PostgreSQL. */
window.HooklightEntitlements={async mount({host,api,state,E,current,version,route,openPartner}){
 if(state.user?.role!=='platform_admin')throw new Error('Solo platform_admin.');
 const base='/v1/administration/entitlements',href='#/administration/plans',kind={person:'Persona',company:'Empresa',partner:'Partner'};
 const P=window.HooklightProducts;
 const productIcon=code=>P.icon(P.products[code==='partners'?'partner':code]?.icon||'metrics');
 const planProductIcon=included=>`<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="${included?'M5 12l4 4 10-10':'M6 12h12'}"/></svg>`;
 const quotaLabel=hours=>hours===720?'por mes':hours===168?'por semana':hours===24?'por día':`cada ${hours} ${hours===1?'hora':'horas'}`;
 const quotaWindow=hours=>hours%24===0?`${hours/24} días corridos`:`${hours} horas corridas`;
 const unlimitedLabels={administration:'cuenta de administración',evaluation:'cuenta de evaluación',configured:'uso ilimitado habilitado',plan:'plan sin tope comercial'};
 const renewalLabel=value=>{
   const date=new Date(value),timeZone='America/Argentina/Buenos_Aires';
   const year=new Intl.DateTimeFormat('es-AR',{timeZone,year:'numeric'});
   const options={timeZone,day:'2-digit',month:'2-digit'};
   if(year.format(date)!==year.format(new Date()))options.year='numeric';
   return new Intl.DateTimeFormat('es-AR',options).format(date)+' a las '+
     new Intl.DateTimeFormat('es-AR',{timeZone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(date);
 };
 const data=await api(base);if(!current(version))return;
 const names={simulation:'Simulator',guard:'Guard',verify:'Verify',academy:'Academy'};data.products.forEach(p=>{if(names[p.code])p.name=names[p.code];});
 const publicWeb=data.public_web_base_url||'';
 const destinations={verify:publicWeb+'/soluciones/verify.html',guard:'#/products/guard',simulation:'#/campaigns',academy:publicWeb+'/soluciones/academy.html',metrics:'#/metrics'};
 const planName=code=>data.plans.find(p=>p.code===code)?.name||'Sin plan';
 const formatUsd=value=>'USD '+new Intl.NumberFormat('es-AR',{maximumFractionDigits:2}).format(value);
 const price=p=>p.price_usd==null?'Por tamaño':formatUsd(p.price_usd);
 const verifyQuota=p=>p.verify_limit===null?'Ilimitado':p.verify_limit.toLocaleString('es-AR')+' '+(p.verify_limit===1?'consulta':'consultas')+' '+quotaLabel(p.verify_window_hours);
 const guardQuota=p=>p.guard_limit==null?'Sin tope comercial':p.guard_limit+' '+(p.guard_limit===1?'revisión':'revisiones')+' '+quotaLabel(p.guard_window_hours);
 const chip=(text,on=true)=>`<span class="ent-chip ${on?'positive':'neutral'}">${E(text)}</span>`;
 const tabs=`<nav class="ent-tabs" aria-label="Planes y productos">${[['products','Productos'],['plans','Planes'],['subscribers','Suscriptores']].map(([key,label])=>`<a href="${href}/${key}" ${route.entitlementTab===key?'aria-current="page"':''}>${label}<span>${data[key].length}</span></a>`).join('')}</nav>`;
 host.innerHTML=`<section class="entitlements">${tabs}<div class="ent-status" role="status" aria-live="polite"></div><div class="ent-content"></div></section>`;
 const content=host.querySelector('.ent-content'),status=host.querySelector('.ent-status');
 const active=()=>current(version)&&host.querySelector('.ent-content')===content;
 function message(text,error=false){if(active()){status.textContent=text;status.classList.toggle('error',error);}}
 async function save(path,body,method='PUT'){
   await api(base+path,{method,body:JSON.stringify(body)});
   if(!active())return false;
   await window.HooklightEntitlements.mount({host,api,state,E,current,version,route,openPartner});
   const next=host.querySelector('.ent-status');if(next)next.textContent='Cambios guardados. Los accesos ya reflejan la configuración actual.';
   return true;
 }
 const reason=`<label>Motivo del cambio<textarea name="reason" required minlength="3" maxlength="300" placeholder="Dejá una referencia para la auditoría"></textarea></label>`;
 function bindForm(form,submit){
   form.addEventListener('submit',async event=>{
     event.preventDefault();const button=form.querySelector('[type=submit]');button.disabled=true;message('Guardando cambios…');
     try{await submit(new FormData(form));}catch(error){message(error.message,true);button.disabled=false;}
   });
 }
 function editor(title,description,fields,submit){
   content.querySelector('.ent-editor')?.remove();
   const panel=document.createElement('section');panel.className='ent-editor product-shell-card';
   panel.innerHTML=`<div class="ent-row"><div><p class="ent-eyebrow">CONFIGURACIÓN</p><h2>${E(title)}</h2></div><button class="button secondary" data-close type="button">Cerrar</button></div><p>${E(description)}</p><form>${fields}${reason}<div class="ent-form-actions"><button class="button primary" type="submit">Guardar cambios</button></div></form>`;
   content.prepend(panel);panel.querySelector('[data-close]').onclick=()=>panel.remove();
   bindForm(panel.querySelector('form'),submit);panel.scrollIntoView({block:'start',behavior:'smooth'});panel.querySelector('input,select,textarea')?.focus({preventScroll:true});
 }
 function confirmProductDisable(name,count){
  return new Promise(resolve=>{
   const d=document.createElement('dialog');d.className='pa-dialog';d.setAttribute('aria-label','Desactivar producto');
   d.innerHTML=`<h2>Desactivar ${E(name)}</h2><p>${count} suscriptores perderán acceso hasta que lo vuelvas a activar.</p><p>El motivo y tu identidad quedan en Auditoría.</p><button type="button" class="button danger pa-hold">Mantené presionado 2 s</button><button type="button" class="button quiet" data-cancel>Cancelar</button><p role="status" aria-live="polite"></p>`;
   document.body.append(d);d.showModal();const button=d.querySelector('.pa-hold'),feedback=d.querySelector('[role=status]');let accepted=false,start=0,frame=0,holding=false;
   const stop=()=>{holding=false;cancelAnimationFrame(frame);button.style.setProperty('--hold','0%');};
   const tick=now=>{if(!holding||!d.open)return;const part=Math.min(1,(now-start)/2000);button.style.setProperty('--hold',part*100+'%');if(part===1){accepted=true;d.close();}else frame=requestAnimationFrame(tick);};
   const begin=()=>{if(holding)return;holding=true;start=performance.now();feedback.textContent='Seguí presionando para confirmar';frame=requestAnimationFrame(tick);};
   button.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();button.focus();button.setPointerCapture(e.pointerId);begin();};
   button.onpointerup=button.onpointercancel=button.onlostpointercapture=button.onblur=stop;
   button.onkeydown=e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();if(!e.repeat)begin();}};button.onkeyup=e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();stop();}};button.onclick=e=>e.preventDefault();
   const visibility=()=>{if(document.hidden)stop();};document.addEventListener('visibilitychange',visibility);
   d.querySelector('[data-cancel]').onclick=()=>d.close();d.addEventListener('close',()=>{stop();document.removeEventListener('visibilitychange',visibility);d.remove();resolve(accepted);},{once:true});
  });
 }
 function planEditor(p){
   editor('Editar '+p.name,'Se aplica a todos los suscriptores con este plan. Las autorizaciones de campaña siguen siendo obligatorias.',`
    <div class="ent-fields"><label>Precio ARS <span class="ent-muted">(vacío: a consultar)</span><input name="price_ars" type="number" min="0" max="100000000" value="${p.price_ars??''}" ${p.code==='free'?'readonly':''}></label>
    <label>Referencia de facturación<input name="billing_note" required maxlength="120" value="${E(p.billing_note)}"></label>
    <label>Cuota de Verify ${p.code==='free'?'':'<span class="ent-muted">(vacío: ilimitado)</span>'}<input name="verify_limit" type="number" min="1" max="10000" ${p.code==='free'?'required':''} value="${p.verify_limit??''}"></label>
    <label>Ventana comercial en horas<input name="verify_window_hours" type="number" min="1" max="8760" required value="${p.verify_window_hours}"></label></div>
    <fieldset><legend>Productos incluidos</legend><div class="ent-checks">${data.products.map(product=>{
      const disallowed=p.audience==='person'&&['simulation','metrics','partners'].includes(product.code)||p.audience==='company'&&product.code==='partners';
      return `<label><input type="checkbox" name="products" value="${product.code}" ${p.products.includes(product.code)?'checked':''} ${disallowed?'disabled':''}>${E(product.name)}${!product.enabled?' · desactivado globalmente':''}</label>`;
    }).join('')}</div></fieldset>`,f=>save('/plans/'+p.code,{revision:p.revision,price_ars:f.get('price_ars')===''?null:Number(f.get('price_ars')),billing_note:f.get('billing_note'),products:f.getAll('products'),verify_limit:f.get('verify_limit')===''?null:Number(f.get('verify_limit')),verify_window_hours:Number(f.get('verify_window_hours')),reason:f.get('reason')}));
 }
 if(route.entitlementTab==='products'){
   const product=data.products.find(p=>p.code===route.productCode);
   if(product){
     const included=data.plans.filter(p=>p.products.includes(product.code));
     content.innerHTML=`<a class="ent-back" href="${href}/products">← Todos los productos</a><article class="product-shell-card ent-product-detail"><div class="ent-row"><div class="ent-product-title"><span class="ent-product-icon" data-product="${product.code}">${productIcon(product.code)}</span><div><p class="ent-eyebrow">PRODUCTO</p><h2>${E(product.name)}</h2></div></div>${product.code==='guard'?'<div class="ent-product-actions"><button class="button primary" type="button" data-guard-extension>Ver extensión Gmail ↓</button><a class="button secondary" href="#/products/guard">Ver estado de Guard →</a></div>':product.code==='partners'?'<button class="button primary" type="button" data-open-partner-product>Abrir producto →</button>':`<a class="button primary" href="${E(destinations[product.code])}" ${['verify','academy'].includes(product.code)?'target="_blank" rel="noopener"':''}>Abrir producto →</a>`}</div><p>${E(product.description)}</p><div class="ent-detail-grid"><div><h3>Disponibilidad</h3>${chip(product.enabled?'Activo':'Desactivado',product.enabled)}<p>Se combina con el plan de cada suscriptor.</p></div><div><h3>Incluido en</h3><div class="ent-pills">${included.map(p=>chip(p.name)).join('')||'Ningún plan'}</div><p>${data.subscribers.filter(s=>s.products.includes(product.code)).length} suscriptores habilitados</p></div></div><h3>Configuración del producto</h3><p>${({guard:'Guard analiza solo el correo que la persona elige. Se bloquea mientras existe una campaña activa en la misma organización.',verify:'El plan define cuántas consultas podés hacer y cada cuánto se renuevan. Las cuentas de administración y evaluación tienen consultas sin límite. Un administrador puede habilitar el uso ilimitado a otros operadores. Las visitas sin sesión usan el plan Gratis.',simulation:'El plan habilita el producto. Cada campaña conserva sus aprobaciones, calendario y controles de envío.',academy:'El acceso requiere sesión y plan. El progreso personal queda vinculado a la identidad autenticada.',metrics:'El plan habilita resultados e informes; se mantienen los permisos de lectura de la organización.',partners:'El plan Clientes habilita la operación. Los permisos y vínculos de clientes siguen limitando el alcance.'})[product.code]}</p><form><label class="ent-switch"><input type="checkbox" name="enabled" ${product.enabled?'checked':''}>Producto activo en toda la plataforma</label><p class="ent-muted">Si lo desactivás, ningún suscriptor puede usarlo hasta que lo vuelvas a activar.</p>${reason.replace('minlength="3"','minlength="10"')}<button class="button primary" type="submit">Guardar configuración</button></form></article>`;
     content.querySelector('form').insertAdjacentHTML('beforebegin',`<h3>Cuota por plan · solo lectura</h3><ul>${data.plans.map(plan=>`<li><strong>${E(plan.name)}</strong>: ${!plan.products.includes(product.code)?'No incluido':product.code==='verify'?verifyQuota(plan)+' · por persona':product.code==='guard'?guardQuota(plan):'Incluido · sin cuota comercial de consultas'}</li>`).join('')}</ul><a href="#/administration/plans/plans">Ver Planes →</a>`);
     bindForm(content.querySelector('form'),async f=>{
       if(product.enabled&&!f.has('enabled')){
         const affected=data.subscribers.filter(row=>row.active&&row.products.includes(product.code)).length;
         if(!await confirmProductDisable(product.name,affected))throw new Error('Desactivación cancelada.');
       }
       return save('/products/'+product.code,{revision:product.revision,enabled:f.has('enabled'),reason:f.get('reason')});
     });
     const partner=content.querySelector('[data-open-partner-product]');
     if(partner)partner.onclick=()=>openPartner();
     const extension=content.querySelector('[data-guard-extension]');
     if(extension)extension.onclick=async()=>{
       extension.disabled=true;
       try{
         const response=await api(base+'/guard-extension'),blob=await response.blob(),url=URL.createObjectURL(blob);
         const download=document.createElement('a');download.href=url;download.download='hooklight-guard-gmail.zip';
         document.body.append(download);download.click();download.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
         message('Extensión original de aplicacion/extension-guard descargada. Su instalación se realiza desde el navegador.');
       }catch(error){message(error.message,true);}finally{if(extension.isConnected)extension.disabled=false;}
     };

   }else{
     content.innerHTML=`<div class="ent-row ent-section-heading"><div><h2>Productos</h2><p>Lo que ofrece Hooklight. Abrí una ficha para configurar su disponibilidad.</p></div><span class="ent-muted">6 productos independientes</span></div><div class="ent-product-grid">${data.products.map(p=>`<a class="ent-product-card" data-product="${p.code}" href="${href}/products/${p.code}"><div class="ent-row"><span class="ent-product-icon">${productIcon(p.code)}</span>${chip(p.enabled?'Activo':'Desactivado',p.enabled)}</div><h3>${E(p.name)}</h3><p>${E(p.description)}</p><div class="ent-card-footer"><span>${data.plans.filter(plan=>plan.products.includes(p.code)).map(plan=>E(plan.name)).join(' · ')||'Sin planes'}</span><b>Abrir ficha →</b></div></a>`).join('')}</div><p class="ent-footnote">Verify y Guard son productos distintos. El plan determina quién puede usar cada uno.</p>`;
   }
 }else if(route.entitlementTab==='plans'){
   content.innerHTML=`<div class="ent-section-heading"><h2>Planes</h2><p>Los planes de la landing, conectados a productos y suscriptores.</p></div><div class="ent-plan-grid">${data.plans.map(p=>`<article class="ent-plan ${p.code==='pro'?'featured':''}"><div class="ent-row"><h3>${E(p.name)}</h3>${chip(kind[p.audience],false)}</div><strong class="ent-price">${price(p)}</strong><p class="ent-muted">${p.price_usd==null?'Cotización mensual por tamaño':p.code==='free'?'Para siempre':'Por mes'}</p><div class="ent-quota">Verify: <b>${verifyQuota(p)}</b><small>por persona${p.verify_limit===null?'':' · '+quotaWindow(p.verify_window_hours)}</small></div>${p.products.includes('guard')?'<p class="ent-muted">Guard · '+guardQuota(p)+'</p>':''}<ul>${data.products.map(product=>`<li class="${p.products.includes(product.code)?'included':'excluded'}">${planProductIcon(p.products.includes(product.code))}<span class="sr-only">${p.products.includes(product.code)?'Incluido':'No incluido'} · </span>${E(product.name)}</li>`).join('')}</ul><button type="button" class="button secondary" data-plan="${p.code}">Editar plan</button></article>`).join('')}</div><form class="ent-row" data-pro-quote><label>Personas cubiertas en Pro o Clientes <input name="personas" type="number" min="1" step="1" required></label><button type="submit" class="button secondary">Cotizar en USD</button><output aria-live="polite"></output></form><aside class="ent-note">Cambiar los productos de un plan actualiza el acceso de sus suscriptores. El precio es una referencia comercial; esta pantalla no realiza cobros.</aside>`;
   content.querySelectorAll('[data-plan]').forEach(button=>button.onclick=()=>planEditor(data.plans.find(p=>p.code===button.dataset.plan)));
   const quoteForm=content.querySelector('[data-pro-quote]');
   quoteForm.addEventListener('submit',async event=>{
     event.preventDefault();
     const input=quoteForm.elements.personas,button=quoteForm.querySelector('button'),output=quoteForm.querySelector('output');
     const people=input.valueAsNumber;
     if(!Number.isSafeInteger(people)||people<1){output.textContent='Ingresá una cantidad entera positiva.';return;}
     input.disabled=button.disabled=true;
     output.textContent='Calculando…';
     try{
       const quote=await api('/v1/plans/pro/quote?personas='+people);
       output.textContent=`${formatUsd(quote.price_usd)} por mes`;
     }catch(error){output.textContent=error.message;}
     finally{input.disabled=button.disabled=false;}
   });
 }else{
   const queryParams=new URLSearchParams(location.hash.split('?')[1]);
   const filterProduct=queryParams.get('product');
   const summaryPage=queryParams.get('summary')==='1'&&['guard','verify','academy'].includes(filterProduct);
   const attentionPage=queryParams.get('attention')==='1'&&['guard','verify','academy'].includes(filterProduct);
   const filterDays=Number(queryParams.get('days'));
   let days=attentionPage&&[7,30,90].includes(filterDays)?filterDays:30;
   const summaryFilters=new URLSearchParams();
   for(const key of ['period','start','end','origin','organization'])if(queryParams.has(key))summaryFilters.set(key,queryParams.get(key));
   const projection=await api(summaryPage?base+'/product-summary/'+filterProduct+'?'+summaryFilters:base+'/subscriber-usage?days='+days);
   days=projection.days;
   if(!active())return;
   const rows=projection.subscribers;
   const names={simulation:'Simulator',guard:'Guard',verify:'Verify',academy:'Academy'};
   const sectionNames={company:'Empresas',person:'Personas',partner:'Partners'};
   const directorySections={all:'Todos',...sectionNames};
   const productKeys=Object.keys(names);
   const directDetail=rows.find(row=>row.id===queryParams.get('subscriber'));
   const originQuery=['direct','partner'].includes(queryParams.get('origin'))||queryParams.get('origin')?.startsWith('name:')?queryParams.get('origin'):'';
   const normalize=value=>String(value??'').normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('es');
   const number=new Intl.NumberFormat('es-AR',{maximumFractionDigits:1});
   const fmt=value=>value==null?'Sin datos':number.format(value);
   const date=value=>value?new Intl.DateTimeFormat('es-AR',{dateStyle:'short',timeZone:'America/Argentina/Buenos_Aires'}).format(new Date(value)):'Sin datos';
   const activeRows=rows.filter(row=>row.active&&row.plan_code);
   const origins=[...new Set(rows.flatMap(row=>row.partner_names))].sort((a,b)=>a.localeCompare(b,'es'));
   const select=(key,label,options)=>`<label>${label}<select name="${key}">${options.map(([value,text])=>`<option value="${E(value)}">${E(text)}</option>`).join('')}</select></label>`;
   const flags=row=>!row.active?'Suspendido':row.quota_level==='full'?(row.quota?.scope==='person_peak'?'Cuota individual agotada':'Cuota agotada'):row.near_limit?'Cerca del límite':row.unused?'Sin uso 30 días':row.plan_code?'Activo':'Sin plan';
   const origin=row=>row.kind==='person'?'Directo':row.partner_names.length?'Vía partner':'Directo';
   const productTitle=key=>`<span class="ent-product-label" data-product="${key}">${names[key]}</span>`;
   const status=row=>row.active&&row.near_limit
     ? `<span class="ent-chip" data-quota-level="${row.quota_level}">${flags(row)}</span>`
     : chip(flags(row),row.active&&Boolean(row.plan_code));
   const value=(row,key,detail=false)=>{
     if(!row.products.includes(key))return '<span aria-label="Producto no incluido">—</span>';
     if(key==='verify'){
       const count=`<b class="ent-period-total">${fmt(row.usage.verify)} en ${days} días</b>`;
       if(row.active&&row.unlimited_reason)return `${count}<small>Consultas sin límite (${E(unlimitedLabels[row.unlimited_reason])})</small>`;
       if(!row.quota)return count;
       const {used,limit,window_hours:windowHours,period_outside_window:outside}=row.quota;
       const percent=Math.min(100,100*used/limit);
       const label=windowHours===720?'Últimos 30 días':windowHours===168?'Últimos 7 días':windowHours===24?'Hoy':'Consultas del período';
       const scope=row.quota.scope==='person_peak'?'Mayor uso individual · ':'';
       const notes=[];
       if(used>limit)notes.push(fmt(used-limit)+' sobre la cuota actual');
       if(row.quota_level==='full'&&outside>0)notes.push(fmt(outside)+' fuera de la ventana de cuota');
       return `${count}<div class="ent-quota-meter" data-level="${row.quota_level}">
       <small>${scope}${label} · ${fmt(used)} de ${fmt(limit)}</small>
         <progress aria-label="${scope}Cuota actual de Verify" max="100" value="${percent}"></progress>
         ${notes.length?`<small>${notes.join(' · ')}</small>`:''}</div>`;
     }
     if(key==='academy'){
       if(row.kind==='company'){
         if(row.academy_percent!=null)return fmt(row.academy_percent)+' %';
         if(row.academy_active||row.usage.academy===null)return 'Muestra insuficiente';
       }
       if(!row.usage.academy)return detail?'Sin actividad registrada en el período':'—';
     }
     const count=row.usage[key];
     if(key==='simulation')return fmt(count)+(count===1?' simulación':' simulaciones');
     if(key==='guard')return fmt(count)+' análisis';
     return fmt(count);
   };
   const indicators=[
     ['Suscriptores activos',activeRows.length,Object.entries(sectionNames).map(([type,label])=>activeRows.filter(row=>row.kind===type).length+' '+label.toLowerCase()).join(' · ')],
     ['Empresas vía partners',rows.filter(row=>row.kind==='company'&&row.partner_names.length).length,''],
     ['Cuotas de Verify para atender',rows.filter(row=>row.near_limit).length,
       rows.filter(row=>row.active&&row.quota_level==='near').length+' cerca del límite · '+rows.filter(row=>row.active&&row.quota_level==='full').length+' agotadas'],
     ...(days===30?[['Sin uso en 30 días',rows.filter(row=>row.unused).length,'Con plan activo']]:[])
   ];
   content.innerHTML=`<div data-subscriber-directory><div class="ent-row ent-section-heading"><div><h2>Suscriptores</h2><p>${summaryPage?`Uso del ${date(projection.start+'T12:00:00-03:00')} al ${date(projection.end+'T12:00:00-03:00')}`:`Planes, origen y uso de los últimos ${days} días.`}</p></div><button class="button primary" type="button" data-enroll>Vincular suscriptor</button></div>
     <div class="ent-usage-stats">${indicators.map(([label,count,hint],index)=>`<article${index===2&&count>0?' class="ent-usage-warning"':''}><button class="ent-stat-link" type="button" data-indicator="${index}"><span>${label}</span><strong>${count}</strong>${hint?`<small>${hint}</small>`:''}</button></article>`).join('')}</div>
     <div class="ent-tabs" role="group" aria-label="Tipo de suscriptor">${Object.entries(directorySections).map(([type,label])=>`<button type="button" data-type="${type}" aria-pressed="false">${label}${type==='all'?'':`<span>${rows.filter(row=>row.kind===type).length}</span>`}</button>`).join('')}</div>
     <form class="ent-filters" aria-label="Filtrar suscriptores"><label>Buscar<input type="search" name="search" placeholder="Nombre, correo, CUIT"></label>
     ${select('origin','Origen',[['','Todos'],['direct','Directo'],['partner','Vía partner'],...origins.map(name=>['name:'+name,name])])}
     ${select('plan','Plan',[['','Todos'],...data.plans.map(plan=>[plan.code,plan.name]),['none','Sin plan']])}
     ${select('status','Estado',[['','Todos'],['Activo','Activo'],['Cerca del límite','Cerca del límite'],['Cuota agotada','Cuota agotada'],['Sin uso 30 días','Sin uso 30 días'],['Suspendido','Suspendido']])}
     ${select('product','Producto',[['','Todos'],...Object.entries(names)])}
     ${attentionPage?'<label class="ent-attention-toggle"><input type="checkbox" name="attention" checked>Solo casos para atender</label>':''}</form>
     <p data-count role="status"></p><div class="ent-subscriber-list"></div><p class="ent-footnote" data-academy-legend>— = sin actividad registrada</p></div><div data-subscriber-detail hidden></div>`;
   const form=content.querySelector('form.ent-filters');
   if(productKeys.includes(filterProduct))form.elements.product.value=filterProduct;
   const list=content.querySelector('.ent-subscriber-list');
   const directory=content.querySelector('[data-subscriber-directory]');
   const detail=content.querySelector('[data-subscriber-detail]');
   const originFilter=form.elements.origin;
   if(attentionPage)originFilter.value=originQuery;
   let type,selection=0;
   const organizationHref=row=>row.organization_id?`<a class="button secondary" href="#/organizations/${E(row.organization_id)}">Ver organización</a>`:'';
   function editSubscriber(row,suspend=false){
     const choices=data.plans.filter(plan=>plan.audience===row.kind);
     editor(suspend?'Suspender suscripción':'Cambiar plan',row.name,suspend?'<p>Los productos quedan deshabilitados hasta reactivar la suscripción.</p>':
       `<div class="ent-fields">${select('plan_code','Plan',[['','Sin plan'],...choices.map(p=>[p.code,p.name])])}<label><input type="checkbox" name="active" ${row.active?'checked':''}>Suscripción activa</label>${row.kind==='person'?`<label><input type="checkbox" role="switch" name="evaluation" ${row.evaluation?'checked':''}>Evaluación · uso ilimitado</label>`:''}</div>`,
       fields=>save('/subscribers/'+row.id,{revision:row.revision,plan_code:suspend?row.plan_code:fields.get('plan_code')||null,active:!suspend&&fields.has('active'),...(!suspend&&row.kind==='person'?{evaluation:fields.has('evaluation')}:{}),reason:fields.get('reason')}));
     if(!suspend)content.querySelector('.ent-editor [name=plan_code]').value=row.plan_code||'';
   }
   async function showDetail(row){
     const seq=++selection;
     content.querySelector('.ent-editor')?.remove();
     directory.hidden=true;
     detail.hidden=false;
     detail.innerHTML=`<button class="button quiet ent-back" type="button" data-close-detail>← Volver a Suscriptores</button>
       <article class="ent-subscriber-detail" aria-labelledby="subscriber-title"><div class="ent-row"><div><h2 id="subscriber-title" tabindex="-1">${E(row.name)}</h2><p>${chip(row.plan_name||'Sin plan')}${row.evaluation?chip('Evaluación'):''}${chip(origin(row))}${status(row)}</p></div>
       <div class="ent-row"><button class="button primary" type="button" data-change>Cambiar plan</button>${organizationHref(row)}
       ${row.active?'<button class="button secondary" type="button" data-suspend>Suspender</button>':''}</div></div>
       <section><h3>Origen</h3><p>${E(origin(row))}${row.enrolled_at?' · Cliente desde '+date(row.enrolled_at):''}${row.linked_since?' · En cartera desde '+date(row.linked_since):''}</p>
       ${row.partner_names.length?'<p>Simulator lo opera el partner.</p>':''}</section>
       <h3>${summaryPage?`Uso de ${names[filterProduct]} · ${date(projection.start+'T12:00:00-03:00')} al ${date(projection.end+'T12:00:00-03:00')}`:`Uso por producto · últimos ${days} días`}</h3><div class="ent-usage-stats">${(summaryPage?[filterProduct]:productKeys).map(key=>`<article data-product="${key}">${productTitle(key)}<div>${value(row,key,true)}</div>
       ${key==='verify'&&row.quota?.renews_at?`<small>Se libera una consulta el ${E(renewalLabel(row.quota.renews_at))}.</small>`:''}</article>`).join('')}</div>
       ${row.near_limit&&row.partner_names.length===1?`<p><button class="button secondary" type="button" data-quota-notice>Avisar a ${E(row.partner_names[0])}</button> <span role="status" data-quota-status></span></p>`:''}
       <h3>Plan y productos</h3><p>${E(row.plan_name||'Sin plan')} · ${row.products.filter(key=>names[key]).map(key=>productTitle(key)).join(' ')||'Sin productos incluidos'}</p>
       <h3>Add-ons mensuales</h3><p>El pedido de contacto requiere confirmación del equipo. El alta suma cuota y se renueva cada mes.</p><div data-addons role="status">Cargando add-ons…</div>
       ${row.active&&row.plan_code?'<button class="button secondary" type="button" data-grant-addon>Habilitar add-on</button>':''}
       <h3>Historial</h3><div role="status" data-history>Cargando historial…</div></article>`;
     detail.querySelector('[data-change]').onclick=()=>editSubscriber(row);
     const addons=detail.querySelector('[data-addons]');
     async function loadAddons(){
       try{
         const grants=await api(base+'/subscribers/'+row.id+'/addons');
         if(seq!==selection||!active())return;
         addons.innerHTML=grants.length?`<ul>${grants.map(g=>`<li>${E(g.addon_code)} · ${g.quota} de cuota mensual · ${E(g.status==='active'?'Activo':'Cancelado')} · Inicio ${date(g.period_start)}${g.status==='active'?` <button type="button" class="button quiet" data-cancel-addon="${E(g.id)}">Cancelar add-on</button>`:''}</li>`).join('')}</ul>`:'Sin add-ons habilitados.';
         addons.querySelectorAll('[data-cancel-addon]').forEach(button=>button.onclick=()=>editor('Cancelar add-on','La cuota del pack deja de estar disponible desde la cancelación.','',async fields=>{
           await save('/subscribers/'+row.id+'/addons/'+button.dataset.cancelAddon+'/cancel',{reason:fields.get('reason')},'POST');
         }));
       }catch(error){if(seq===selection&&active())addons.textContent=error.message;}
     }
     loadAddons();
     const grantAddon=detail.querySelector('[data-grant-addon]');
     if(grantAddon)grantAddon.onclick=async()=>{
       try{
         const products=await api('/v1/plans/addons');
         if(seq!==selection||!active())return;
         editor('Habilitar add-on','Confirmá el acuerdo comercial antes de habilitar. No se realiza ningún cobro en el sitio.',`<label>Add-on<select name="addon_code">${products.map(p=>`<option value="${E(p.code)}">${E(p.name)} · +${p.quota}/mes · USD ${E(p.price_usd)}</option>`).join('')}</select></label><label>Cantidad de packs<input name="quantity" type="number" min="1" max="100" step="1" value="1" required></label>`,async fields=>{
           await save('/subscribers/'+row.id+'/addons',{addon_code:fields.get('addon_code'),quantity:Number(fields.get('quantity')),reason:fields.get('reason')},'POST');
         });
       }catch(error){addons.textContent=error.message;}
     };
     const suspend=detail.querySelector('[data-suspend]');
     if(suspend)suspend.onclick=()=>editSubscriber(row,true);
     const notice=detail.querySelector('[data-quota-notice]');
     if(notice)notice.onclick=async()=>{
       notice.disabled=true;
       const feedback=notice.parentElement.querySelector('[data-quota-status]');
       try{
         const result=await api(base+'/subscribers/'+row.id+'/notify-partner',{method:'POST'});
         feedback.textContent=result.recorded?'Aviso registrado en Partner.':'La cartera ya tiene un aviso reciente.';
       }catch(error){feedback.textContent=error.message;notice.disabled=false;}
     };
     detail.querySelector('[data-close-detail]').onclick=()=>{
       selection++;
       content.querySelector('.ent-editor')?.remove();
       detail.hidden=true;
       directory.hidden=false;
       if(queryParams.has('subscriber')){
         queryParams.delete('subscriber');
         history.replaceState(history.state,'','#/administration/plans/subscribers'+(queryParams.size?'?'+queryParams:''));
       }
       (list.querySelector('[data-detail="'+row.id+'"]')||directory.querySelector('[data-type="'+type+'"]'))?.focus();
     };
     detail.scrollIntoView({block:'start'});
     detail.querySelector('#subscriber-title').focus({preventScroll:true});
     const auditHistory=detail.querySelector('[data-history]');
     try{
       const events=await api(base+'/subscribers/'+row.id+'/history');
       if(seq!==selection||!active())return;
       auditHistory.innerHTML=events.length?`<ul>${events.map(event=>`<li>${date(event.occurred_at)} · ${E(event.action==='addon.grant'?'Alta de '+event.addon_code:event.action==='addon.cancel'?'Cancelación de '+event.addon_code:planName(event.plan))} · ${E(event.reason)}</li>`).join('')}</ul>`:'Sin cambios registrados.';
     }catch(error){if(seq===selection&&active())auditHistory.textContent=error.message;}
   }
   let emailSearch, lookupTimer, page=0,sort='name',direction=1,indicator=null;
   function draw(){
     const query=normalize(form.elements.search.value.trim()), plan=form.elements.plan.value,
       stateFilter=form.elements.status.value, product=form.elements.product.value;
     const onlyAttention=form.elements.attention?.checked&&['guard','verify','academy'].includes(product);
     const source=type==='person'&&!onlyAttention?'direct':originFilter.value;
     const priority=row=>P.attentionRank(row,product);
     const emailMatches=emailSearch?.query===form.elements.search.value.trim()?emailSearch.ids:[];
     const matches=rows.filter(row=>(type==='all'||row.kind===type)&&(!query||emailMatches.includes(row.id)||normalize([row.name,row.masked_email,row.cuit].join(' ')).includes(query))&&
       (!plan||(row.plan_code||'none')===plan)&&(!stateFilter||flags(row)===stateFilter)&&(!product||row.products.includes(product))&&
       (!onlyAttention||priority(row))&&(!summaryPage||queryParams.get('activity')!=='1'||row.product_total>0||row.product_people>0)&&
       (!source||(source==='direct'?!row.partner_names.length:source==='partner'?row.partner_names.length:row.partner_names.includes(source.slice(5)))));
     const selected=indicator===null?matches:matches.filter(row=>indicator===0?row.active&&row.plan_code:indicator===1?row.kind==='company'&&row.partner_names.length:indicator===2?row.near_limit:row.unused);
     matches.splice(0,matches.length,...selected);
     const column=row=>({name:row.name,origin:origin(row),plan:row.plan_name,products:row.products.join(' '),status:flags(row)})[sort]||'';
     matches.sort((a,b)=>(onlyAttention?priority(a)-priority(b):0)||direction*String(column(a)).localeCompare(String(column(b)),'es',{numeric:true})||a.id.localeCompare(b.id));
     page=Math.min(page,Math.max(0,Math.ceil(matches.length/25)-1));
     const visible=matches.slice(page*25,(page+1)*25);
     content.querySelector('[data-count]').textContent=matches.length+' suscriptores';
     list.innerHTML=matches.length?`<div class="ent-table-wrap" tabindex="0" role="region" aria-label="${directorySections[type]}"><table><thead><tr>${[['name','Suscriptor'],['origin','Origen'],['plan','Plan'],['products','Productos'],['status','Estado']].map(([key,label])=>`<th scope="col" aria-sort="${sort===key?(direction===1?'ascending':'descending'):'none'}"><button type="button" data-sort="${key}">${label}${sort===key?(direction===1?' ↑':' ↓'):''}</button></th>`).join('')}<th scope="col">Acción</th></tr></thead><tbody>${visible.map(row=>{
       const initials=row.name.trim().split(/\s+/).slice(0,2).map(word=>Array.from(word)[0]).join('').toLocaleUpperCase('es-AR');
       const nameCell=`<div class="pa-person"><span class="pa-avatar" aria-hidden="true">${E(initials)}</span><div><strong>${E(row.name)}</strong><small>${E(row.kind==='person'?row.masked_email:row.industry)}</small></div></div>`;
       const planCell=E(row.plan_name||'Sin plan');
       const usageHint=key=>(names[key]||key)+(summaryPage&&key!==filterProduct?'':': '+fmt(row.usage[key])+' en '+days+' días');
       const cells=[chip(origin(row)),planCell,`<div class="ent-product-icons">${row.products.map(key=>`<span tabindex="0" data-product="${E(key)}" title="${E(usageHint(key))}" aria-label="${E(usageHint(key))}">${productIcon(key)}</span>`).join('')||'—'}</div>`];
       const alert=onlyAttention&&priority(row)===3?chip(P.attentionLabel(3,product),false):status(row);
       return `<tr><th scope="row">${nameCell}</th>${[...cells,alert].map(cell=>`<td>${cell}</td>`).join('')}<td><button class="ent-detail-action" type="button" data-detail="${E(row.id)}">Ver detalle <span aria-hidden="true">→</span></button></td></tr>`;
     }).join('')}</tbody></table></div>`:'<p>No hay suscriptores para estos filtros.</p>';
     list.insertAdjacentHTML('beforeend',HooklightNavigation.pagination(page,25,matches.length));
     list.querySelector('[data-page-previous]').onclick=()=>{page--;draw();};
     list.querySelector('[data-page-next]').onclick=()=>{page++;draw();};
     list.querySelectorAll('[data-sort]').forEach(button=>button.onclick=()=>{direction=sort===button.dataset.sort?-direction:1;sort=button.dataset.sort;page=0;draw();});
     content.querySelector('[data-academy-legend]').hidden=!matches.length||type==='partner'||(type==='all'&&(product||filterProduct)!=='academy');
     list.querySelectorAll('[data-detail]').forEach(button=>button.onclick=()=>showDetail(matches.find(row=>row.id===button.dataset.detail)));
   }
   form.onsubmit=event=>event.preventDefault();
   form.oninput=event=>{
     if(form.elements.attention&&event.target===form.elements.product){
       const supported=['guard','verify','academy'].includes(form.elements.product.value);
       if(!supported)form.elements.attention.checked=false;
       form.elements.attention.disabled=!supported;
     }
     page=0;indicator=null;draw();
     if(event.target!==form.elements.search)return;
     clearTimeout(lookupTimer);
     const email=form.elements.search.value.trim();
     if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)||email.includes('*')||email.length>254)return;
     lookupTimer=setTimeout(async()=>{
       if(!active())return;
       try{
         const {ids}=await api(base+'/subscriber-email-search',{method:'POST',body:JSON.stringify({email})});
         if(active()&&form.elements.search.value.trim()===email){
           emailSearch={query:email,ids};
           draw();
         }
       }catch(error){if(active()&&form.elements.search.value.trim()===email)message(error.message,true);}
     },250);
   };
   function chooseType(nextType,initial=false){
     type=nextType;page=0;sort='name';direction=1;indicator=null;emailSearch=null;clearTimeout(lookupTimer);
     form.reset();
     content.querySelectorAll('[data-indicator]').forEach(button=>button.setAttribute('aria-pressed','false'));
     const applicable=type==='person'?['verify','guard']:type==='partner'?data.products.filter(p=>data.plans.some(plan=>plan.audience==='partner'&&plan.products.includes(p.code))).map(p=>p.code):Object.keys(names);
     form.elements.product.innerHTML='<option value="">Todos</option>'+applicable.map(code=>`<option value="${E(code)}">${E(names[code]||data.products.find(p=>p.code===code)?.name||code)}</option>`).join('');
     form.elements.plan.innerHTML='<option value="">Todos</option>'+data.plans.filter(p=>type==='all'||p.audience===type).map(p=>`<option value="${E(p.code)}">${E(p.name)}</option>`).join('')+'<option value="none">Sin plan</option>';
     if(initial){form.elements.product.value=applicable.includes(filterProduct)?filterProduct:'';originFilter.value=originQuery;if(attentionPage)form.elements.attention.checked=true;}
     originFilter.disabled=type==='person';
     originFilter.closest('label').hidden=type==='person';
     content.querySelectorAll('[data-type]').forEach(option=>option.setAttribute('aria-pressed',String(option.dataset.type===type)));
     draw();
   }
   content.querySelectorAll('[data-type]').forEach(button=>button.onclick=()=>chooseType(button.dataset.type));
   chooseType(directDetail?.kind||(attentionPage||summaryPage?'all':'company'),true);
   content.querySelectorAll('[data-indicator]').forEach(button=>button.onclick=()=>{
     chooseType('all');indicator=Number(button.dataset.indicator);page=0;draw();
     content.querySelectorAll('[data-indicator]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
   });
   if(directDetail)await showDetail(directDetail);
   content.querySelector('[data-enroll]').onclick=()=>{
     editor('Vincular suscriptor','Elegí una identidad existente y su plan inicial.',`<div class="ent-fields"><label>Tipo<select name="kind">${Object.entries(kind).map(([key,label])=>`<option value="${key}">${label}</option>`).join('')}</select></label><label>Identidad<select name="identity" required></select></label><label>Plan<select name="plan_code"></select></label></div>`,async f=>save('/subscribers',{kind:f.get('kind'),[f.get('kind')==='person'?'user_id':'organization_id']:f.get('identity'),plan_code:f.get('plan_code')||null,reason:f.get('reason')},'POST'));
     const form=content.querySelector('.ent-editor form');
     function options(){const k=form.elements.kind.value;form.elements.identity.innerHTML='<option value="">Elegí una identidad</option>'+data.identities.filter(i=>i.kind===(k==='person'?'person':'company')&&!data.subscribers.some(s=>s.user_id===i.id||s.organization_id===i.id)).map(i=>`<option value="${i.id}">${E(i.name)}</option>`).join('');form.elements.plan_code.innerHTML='<option value="">Sin plan</option>'+data.plans.filter(p=>p.audience===k).map(p=>`<option value="${p.code}">${E(p.name)}</option>`).join('');}
     form.elements.kind.onchange=options;options();
   };
 }
}};
