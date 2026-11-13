/* Administration only. Entitlement decisions always come from PostgreSQL. */
window.HooklightEntitlements={async mount({host,api,state,E,current,version,route,openPartner}){
 if(state.user?.role!=='platform_admin')throw new Error('Solo platform_admin.');
 const base='/v1/administration/entitlements',href='#/administration/plans',kind={person:'Persona',company:'Empresa',partner:'Partner'};
 const icons={verify:'⌕',guard:'◇',simulation:'◎',academy:'▱',metrics:'↗',partners:'◈'};
 const data=await api(base);if(!current(version))return;
 const names={simulation:'Simulator',guard:'Guard',verify:'Verify',academy:'Academy'};data.products.forEach(p=>{if(names[p.code])p.name=names[p.code];});
 const publicWeb=data.public_web_base_url||'';
 const destinations={verify:publicWeb+'/soluciones/verify.html',guard:'#/products/guard',simulation:'#/campaigns',academy:publicWeb+'/soluciones/academy.html',metrics:'#/metrics'};
 const planName=code=>data.plans.find(p=>p.code===code)?.name||'Sin plan';
 const price=p=>p.price_ars===null?'A consultar':p.price_ars===0?'Gratis':'$ '+p.price_ars.toLocaleString('es-AR');
 const chip=(text,on=true)=>`<span class="ent-chip ${on?'positive':'neutral'}">${E(text)}</span>`;
 const tabs=`<nav class="ent-tabs" aria-label="Planes y productos">${[['products','Productos'],['plans','Planes'],['subscribers','Suscriptores']].map(([key,label])=>`<a href="${href}/${key}" ${route.entitlementTab===key?'aria-current="page"':''}>${label}<span>${data[key==='products'?'products':key==='plans'?'plans':'subscribers'].length}</span></a>`).join('')}</nav>`;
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
 function planEditor(p){
   editor('Editar '+p.name,'Se aplica a todos los suscriptores con este plan. Las autorizaciones de campaña siguen siendo obligatorias.',`
    <div class="ent-fields"><label>Precio ARS <span class="ent-muted">(vacío: a consultar)</span><input name="price_ars" type="number" min="0" max="100000000" value="${p.price_ars??''}" ${p.code==='free'?'readonly':''}></label>
    <label>Referencia de facturación<input name="billing_note" required maxlength="120" value="${E(p.billing_note)}"></label>
    <label>Cuota de Verify<input name="verify_limit" type="number" min="1" max="10000" required value="${p.verify_limit}"></label>
    <label>Ventana en horas<input name="verify_window_hours" type="number" min="1" max="8760" required value="${p.verify_window_hours}"></label></div>
    <fieldset><legend>Productos incluidos</legend><div class="ent-checks">${data.products.map(product=>{
      const disallowed=p.audience==='person'&&['simulation','metrics','partners'].includes(product.code)||p.audience==='company'&&product.code==='partners';
      return `<label><input type="checkbox" name="products" value="${product.code}" ${p.products.includes(product.code)?'checked':''} ${disallowed?'disabled':''}>${E(product.name)}${!product.enabled?' · desactivado globalmente':''}</label>`;
    }).join('')}</div></fieldset>`,f=>save('/plans/'+p.code,{revision:p.revision,price_ars:f.get('price_ars')===''?null:Number(f.get('price_ars')),billing_note:f.get('billing_note'),products:f.getAll('products'),verify_limit:Number(f.get('verify_limit')),verify_window_hours:Number(f.get('verify_window_hours')),reason:f.get('reason')}));
 }
 if(route.entitlementTab==='products'){
   const product=data.products.find(p=>p.code===route.productCode);
   if(product){
     const included=data.plans.filter(p=>p.products.includes(product.code));
     content.innerHTML=`<a class="ent-back" href="${href}/products">← Todos los productos</a><article class="product-shell-card ent-product-detail"><div class="ent-row"><div class="ent-product-title"><span class="ent-product-icon">${icons[product.code]}</span><div><p class="ent-eyebrow">PRODUCTO</p><h2>${E(product.name)}</h2></div></div>${product.code==='guard'?'<div class="ent-product-actions"><button class="button primary" type="button" data-guard-extension>Ver extensión Gmail ↓</button><a class="button secondary" href="#/products/guard">Ver estado de Guard →</a></div>':product.code==='partners'?'<button class="button primary" type="button" data-open-partner-product>Abrir producto →</button>':`<a class="button primary" href="${E(destinations[product.code])}" ${['verify','academy'].includes(product.code)?'target="_blank" rel="noopener"':''}>Abrir producto →</a>`}</div><p>${E(product.description)}</p><div class="ent-detail-grid"><div><h3>Disponibilidad</h3>${chip(product.enabled?'Activo':'Desactivado',product.enabled)}<p>Se combina con el plan de cada suscriptor.</p></div><div><h3>Incluido en</h3><div class="ent-pills">${included.map(p=>chip(p.name)).join('')||'Ningún plan'}</div><p>${data.subscribers.filter(s=>s.products.includes(product.code)).length} suscriptores habilitados</p></div></div><h3>Configuración del producto</h3><p>${({guard:'Guard analiza solo el correo que la persona elige. Se bloquea mientras existe una campaña activa en la misma organización.',verify:'La cantidad de consultas y su ventana se configuran por plan. Los visitantes sin sesión reciben únicamente Gratis.',simulation:'El plan habilita el producto. Cada campaña conserva sus aprobaciones, calendario y controles de envío.',academy:'El acceso requiere sesión y plan. El progreso personal queda vinculado a la identidad autenticada.',metrics:'El plan habilita resultados e informes; se mantienen los permisos de lectura de la organización.',partners:'El plan Clientes habilita la operación. Los permisos y vínculos de clientes siguen limitando el alcance.'})[product.code]}</p><form><label class="ent-switch"><input type="checkbox" name="enabled" ${product.enabled?'checked':''}>Producto disponible globalmente</label><p class="ent-muted">Desactivarlo revoca el acceso para todos los planes que lo incluyen.</p>${reason}<button class="button primary" type="submit">Guardar configuración</button></form></article>`;
     if(product.code==='guard'){content.querySelector('form').outerHTML='<p>La disponibilidad de Guard se administra desde el plan de cada empresa.</p><a class="button secondary" href="#/administration/plans/plans">Gestionar planes →</a>';}
     else bindForm(content.querySelector('form'),f=>save('/products/'+product.code,{revision:product.revision,enabled:f.has('enabled'),reason:f.get('reason')}));
     const partner=content.querySelector('[data-open-partner-product]');
     if(partner)partner.onclick=()=>openPartner();
     const extension=content.querySelector('[data-guard-extension]');
     if(extension)extension.onclick=async()=>{
       extension.disabled=true;
       try{
         const response=await api(base+'/guard-extension'),blob=await response.blob(),url=URL.createObjectURL(blob);
         const download=document.createElement('a');download.href=url;download.download='hooklight-guard-gmail.zip';
         document.body.append(download);download.click();download.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
         message('Extensión original de extensions/gmail descargada. Su instalación se realiza desde el navegador.');
       }catch(error){message(error.message,true);}finally{if(extension.isConnected)extension.disabled=false;}
     };

   }else{
     content.innerHTML=`<div class="ent-row ent-section-heading"><div><h2>Productos</h2><p>Lo que ofrece Hooklight. Abrí una ficha para configurar su disponibilidad.</p></div><span class="ent-muted">6 productos independientes</span></div><div class="ent-product-grid">${data.products.map(p=>`<a class="ent-product-card" href="${href}/products/${p.code}"><div class="ent-row"><span class="ent-product-icon">${icons[p.code]}</span>${chip(p.enabled?'Activo':'Desactivado',p.enabled)}</div><h3>${E(p.name)}</h3><p>${E(p.description)}</p><div class="ent-card-footer"><span>${data.plans.filter(plan=>plan.products.includes(p.code)).map(plan=>E(plan.name)).join(' · ')||'Sin planes'}</span><b>Abrir ficha →</b></div></a>`).join('')}</div><p class="ent-footnote">Verify y Guard son productos distintos. El plan determina quién puede usar cada uno.</p>`;
   }
 }else if(route.entitlementTab==='plans'){
   content.innerHTML=`<div class="ent-section-heading"><h2>Planes</h2><p>Los planes de la landing, conectados a productos y suscriptores.</p></div><div class="ent-plan-grid">${data.plans.map(p=>`<article class="ent-plan ${p.code==='pro'?'featured':''}"><div class="ent-row"><h3>${E(p.name)}</h3>${chip(kind[p.audience],false)}</div><strong class="ent-price">${price(p)}</strong><p class="ent-muted">${E(p.billing_note)}</p><div class="ent-quota"><b>${p.verify_limit}</b> consultas / ${p.verify_window_hours===168?'semana':p.verify_window_hours===24?'24 horas':p.verify_window_hours+' horas'}</div><ul>${data.products.map(product=>`<li class="${p.products.includes(product.code)?'included':'excluded'}"><span aria-hidden="true">${p.products.includes(product.code)?'✓':'—'}</span>${E(product.name)}</li>`).join('')}</ul><button type="button" class="button ${p.code==='pro'?'primary':'secondary'}" data-plan="${p.code}">Editar plan</button></article>`).join('')}</div><aside class="ent-note">Cambiar los productos de un plan actualiza el acceso de sus suscriptores. El precio es una referencia comercial; esta pantalla no realiza cobros.</aside>`;
   content.querySelectorAll('[data-plan]').forEach(button=>button.onclick=()=>planEditor(data.plans.find(p=>p.code===button.dataset.plan)));
 }else{
   content.innerHTML=`<div class="ent-row ent-section-heading"><div><h2>Suscriptores</h2><p>Personas, empresas y partners en un mismo lugar.</p></div><button class="button primary" data-enroll>Vincular suscriptor</button></div><div class="ent-filters"><label>Buscar<input type="search" data-search placeholder="Nombre del suscriptor"></label><label>Tipo<select data-kind><option value="">Todos</option>${Object.entries(kind).map(([key,label])=>`<option value="${key}">${label}</option>`).join('')}</select></label><label>Plan<select data-plan-filter><option value="">Todos</option>${data.plans.map(p=>`<option value="${p.code}">${E(p.name)}</option>`).join('')}<option value="none">Sin plan</option></select></label></div><p class="ent-muted" data-count></p><div class="ent-subscriber-list"></div><p class="ent-footnote">Sin plan o suspendido: productos deshabilitados. Vincular no crea una cuenta ni cambia sus roles.</p>`;
   if(data.migration){const counts=data.migration.automatic_assignments;content.querySelector('.ent-section-heading').insertAdjacentHTML('afterend',`<aside class="ent-note" data-plan-migration>Asignación automática de migración: ${counts.company} empresas con Pro, ${counts.person} personas con Plus y ${counts.partner} partners con Clientes. Podés cambiar estos planes cuando quieras.</aside>`);}
   function renderRows(){
     const search=content.querySelector('[data-search]').value.toLocaleLowerCase('es'),type=content.querySelector('[data-kind]').value,plan=content.querySelector('[data-plan-filter]').value;
     const list=data.subscribers.filter(s=>(!search||s.name.toLocaleLowerCase('es').includes(search))&&(!type||s.kind===type)&&(!plan||(plan==='none'?!s.plan_code:s.plan_code===plan)));
     content.querySelector('[data-count]').textContent=`${list.length} de ${data.subscribers.length} suscriptores`;
     content.querySelector('.ent-subscriber-list').innerHTML=list.length?list.map(s=>`<article class="ent-subscriber"><div class="ent-subscriber-name"><span class="ent-avatar">${E(s.name.slice(0,1).toLocaleUpperCase('es'))}</span><div><h3>${E(s.name)}</h3><span class="ent-muted">${kind[s.kind]}</span></div></div><div>${chip(planName(s.plan_code),s.active&&!!s.plan_code)}${!s.active?chip('Suspendido',false):''}</div><div class="ent-subscriber-products">${data.products.map(p=>`<span title="${E(p.name)}" class="${s.products.includes(p.code)?'included':'excluded'}">${s.products.includes(p.code)?'✓':'—'} ${E(p.name)}</span>`).join('')}</div><button type="button" class="button secondary" data-subscriber="${s.id}">Cambiar plan</button></article>`).join(''):'<div class="ent-empty">No hay suscriptores para estos filtros.</div>';
     content.querySelectorAll('[data-subscriber]').forEach(button=>button.onclick=()=>{
       const s=data.subscribers.find(x=>x.id===button.dataset.subscriber);
       editor(s.name,'Al guardar, el plan habilita o deshabilita sus productos. El historial y los roles se conservan.',`<div class="ent-fields"><label>Plan<select name="plan_code"><option value="">Sin plan</option>${data.plans.filter(p=>p.audience===s.kind).map(p=>`<option value="${p.code}" ${s.plan_code===p.code?'selected':''}>${E(p.name)}</option>`).join('')}</select></label><label class="ent-switch"><input type="checkbox" name="active" ${s.active?'checked':''}>Suscripción activa</label></div>`,f=>save('/subscribers/'+s.id,{revision:s.revision,plan_code:f.get('plan_code')||null,active:f.has('active'),reason:f.get('reason')}));
     });
   }
   for(const selector of ['[data-search]','[data-kind]','[data-plan-filter]'])content.querySelector(selector).oninput=renderRows;
   renderRows();
   content.querySelector('[data-enroll]').onclick=()=>{
     editor('Vincular suscriptor','Elegí una identidad existente y su plan inicial.',`<div class="ent-fields"><label>Tipo<select name="kind">${Object.entries(kind).map(([key,label])=>`<option value="${key}">${label}</option>`).join('')}</select></label><label>Identidad<select name="identity" required></select></label><label>Plan<select name="plan_code"></select></label></div>`,async f=>save('/subscribers',{kind:f.get('kind'),[f.get('kind')==='person'?'user_id':'organization_id']:f.get('identity'),plan_code:f.get('plan_code')||null,reason:f.get('reason')},'POST'));
     const form=content.querySelector('.ent-editor form');
     function options(){const k=form.elements.kind.value;form.elements.identity.innerHTML='<option value="">Elegí una identidad</option>'+data.identities.filter(i=>i.kind===(k==='person'?'person':'company')&&!data.subscribers.some(s=>s.user_id===i.id||s.organization_id===i.id)).map(i=>`<option value="${i.id}">${E(i.name)}</option>`).join('');form.elements.plan_code.innerHTML='<option value="">Sin plan</option>'+data.plans.filter(p=>p.audience===k).map(p=>`<option value="${p.code}">${E(p.name)}</option>`).join('');}
     form.elements.kind.onchange=options;options();
   };
 }
}};
