/* P3: one accessible search dialog for both panels. No data cache or query persistence. */
function createHooklightGlobalSearch({context, escapeHtml, portfolio=()=>null}) {
  const E=escapeHtml, partner=location.pathname.startsWith('/partner'), mounted=new Map();
  const fold=value=>String(value||'').normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('es');
  const labels={section:'Secciones',organization:partner?'Empresas':'Organizaciones',campaign:'Campañas',request:'Solicitudes',form:'Formularios',partner:'Partners',enrollment:'Inscripciones de partners',user:partner?'Equipo':'Usuarios',brand:'Marcas',subscriber:'Suscriptores',plan:'Planes',product:'Productos',action:'Acciones'};
  const symbols={section:'⌂',organization:'▦',campaign:'⚑',request:'▤',form:'▤',partner:'♧',enrollment:'↗',user:'♙',brand:'◇',subscriber:'◎',plan:'▥',product:'◈',action:'↗'};
  const who=()=>[context().user?.id||context().user?.email,context().user?.role,context().user?.organization_id,portfolio(),context().token].join(':');
  let generation=0,controller=null,timer=null,active=-1,opener=null,owner='',recent=[],groups=[],groupFilter=null,offset=0;
  const dialog=document.createElement('dialog');dialog.className='global-search-dialog header-search-field';dialog.setAttribute('aria-labelledby','global-search-title');
  dialog.innerHTML=`<header class="global-search-heading"><div><p>HOOKLIGHT · BUSCADOR GLOBAL</p><h2 id="global-search-title">¿A dónde querés ir?</h2></div><button type="button" class="button quiet" data-close aria-label="Cerrar buscador">Esc</button></header><form class="global-search-form"><label class="sr-only" for="global-search-query">Buscar en Hooklight</label><input id="global-search-query" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls="global-search-results" autocomplete="off" type="search" maxlength="160" placeholder="Buscar en Hooklight…"><button type="button" class="button quiet" data-clear aria-label="Limpiar búsqueda">×</button></form><p class="global-search-status" role="status" aria-live="polite"></p><div id="global-search-results" role="listbox" aria-label="Resultados de búsqueda"></div><footer><span>↑ ↓ moverse · Enter abrir</span><span>Esc cerrar</span></footer>`;
  document.body.append(dialog);
  const input=dialog.querySelector('input'),results=dialog.querySelector('[role=listbox]'),status=dialog.querySelector('[role=status]');
  function cancel(){generation++;clearTimeout(timer);controller?.abort();controller=null;}
  function close(){cancel();if(dialog.open)dialog.close();}
  dialog.querySelector('[data-close]').onclick=close;
  dialog.addEventListener('close',()=>{cancel();mounted.forEach(({input})=>input.setAttribute('aria-expanded','false'));opener?.isConnected&&opener.focus({preventScroll:true});});
  dialog.addEventListener('cancel',()=>cancel());
  dialog.addEventListener('click',event=>event.stopPropagation());
  function sections(){
    const role=context().user?.role,admin=role==='platform_admin',internal=role!=='analyst';
    const item=(title,href,aliases='')=>({kind:'section',title,href,aliases,context:partner?'Sección de Partner':'Sección de Hooklight'});
    let rows=partner?[
      item('Inicio','#/overview','resumen principal'),item('Empresas','#/clients','organizaciones clientes cartera autorizaciones productos'),item('Campañas','#/campaigns','simulator simulacion'),item('Resultados','#/results','metricas informes'),item('Métricas','#/metrics','informes analisis'),item('Datos de la empresa','#/profile','datos fiscales domicilio')
    ]:[item('Inicio','#/','principal productos'),item('Simulator','#/global','simulacion campañas'),item('Organizaciones','#/organizations','empresas clientes'),item('Campañas','#/campaigns'),item('Métricas e informes','#/metrics','resultados'),item('Mi cuenta','#/account','contraseña password perfil')];
    if(partner){
      if(context().hasPersonalAccount)rows.push(item('Mi cuenta','#/account','perfil contraseña password'));
      if(role!=='partner_analyst')rows.push(item('Solicitudes','#/requests','pendientes formularios'),item('Actividad','#/activity','historial'));
      if(context().data?.capabilities?.team)rows.push(item('Equipo','#/team','usuarios operadores'));
    }else{
      if(internal)rows.push(item('Pendientes','#/review','solicitudes formularios aprobaciones'),item('Actividad','#/activity','historial'));
      for(const [product,title,subs] of [['guard','Guard',[['overview','Resumen'],['configuration','Configuración'],['emails','Correos analizados']]],['verify','Verify',[['overview','Resumen'],['consultations','Consultas'],['quota','Configuración del producto']]],['academy','Academy',[['overview','Ejercicios'],['progress','Progreso'],['configuration','Configuración del producto']]],['partner','Partner',[['overview','Resumen'],['configuration','Configuración del producto']]]]){
        if(product==='guard'&&!['platform_admin','campaign_manager'].includes(role)||product==='partner'&&!admin)continue;
        rows.push(item(title,'#/products/'+product));
        for(const [key,label] of subs){if(product==='academy'&&key==='progress'&&!internal)continue;rows.push(item(title+' · '+label,'#/products/'+product+'/'+key));}
      }
      if(admin){
        rows.push(item('Pruebas de envío','#/local','local destinatarios'));
        rows.push(item('Administración','#/administration'));
        for(const [key,title,aliases] of [['partners','Partners','inscripción inscripciones invitaciones'],['catalog','Catálogo de marcas','referencias fuentes'],['data','Datos del sistema','tablas base'],['users','Usuarios y roles','operadores equipo permisos'],['configuration','Configuración del sistema','ajustes integraciones'],['plans','Planes y productos','suscripciones'],['audit','Auditoría','historial registro']])rows.push(item(title,'#/administration/'+key,aliases));
        rows.push(item('Suscriptores','#/administration/plans/subscribers','personas empresas suscripciones'),item('Planes','#/administration/plans/plans'),item('Productos','#/administration/plans/products'),item('Marcas pendientes','#/administration/catalog/pending','referencias revision'));
      }
    }
    return rows;
  }
  function actions(){
    const role=context().user?.role,admin=role==='platform_admin',manage=partner?Boolean(context().data?.capabilities?.manage):admin;
    const rows=[{kind:'action',title:'Cambiar tema',context:'Alternar claro / oscuro',action:'theme'},{kind:'action',title:'Cerrar sesión',context:'Salir de esta cuenta',action:'logout'}];
    if(manage)rows.unshift({kind:'action',title:'Invitar empresa',context:partner?'Incorporar una empresa a tu cartera':'Crear invitación de empresa',action:'invite-company',href:partner?'#/clients':'#/organizations'});
    if(admin&&!partner)rows.unshift({kind:'action',title:'Invitar partner',context:'Abrir la invitación de inscripción',action:'invite-partner',href:'#/administration/partners'});
    return rows;
  }
  function highlight(text,q){
    const source=String(text||''),index=fold(source).indexOf(fold(q));
    if(!q||index<0)return E(source);
    return E(source.slice(0,index))+'<mark>'+E(source.slice(index,index+q.length))+'</mark>'+E(source.slice(index+q.length));
  }
  function localGroups(q){
    return [['section',sections()],['action',actions()]].map(([kind,items])=>{const found=items.filter(r=>!q||fold(r.title+' '+(r.aliases||'')).includes(fold(q)));return {kind,total:found.length,items:found};});
  }
  function draw(){
    const previous=input.getAttribute('aria-activedescendant');active=-1;input.removeAttribute('aria-activedescendant');
    const q=input.value.trim();
    if(!q&&!groupFilter){
      status.textContent=recent.length?'Búsquedas recientes · solo durante esta sesión':'Escribí para buscar. Secciones desde 1 letra; datos desde 2.';
      results.innerHTML=(recent.length?`<div role="group" aria-label="Búsquedas recientes"><h3>↺ Búsquedas recientes</h3>${recent.map((term,i)=>`<button type="button" role="option" aria-selected="false" id="gs-recent-${i}" data-recent="${i}">${E(term)}</button>`).join('')}</div>`:'')+renderGroups(localGroups('').map(g=>({...g,items:g.items.slice(0,g.kind==='section'?4:5)})),q);
    }else{
      status.textContent=groups.some(g=>g.total)?'Resultados disponibles para tu cuenta'+(q.length===1?' · Escribí otra letra para buscar datos.':''):`Sin resultados para “${q}”`;
      results.innerHTML=(groupFilter?'<button type="button" role="option" id="gs-back" data-back>← Todos los tipos</button>':'')+renderGroups(groups,q);
    }
    const options=[...results.querySelectorAll('[role=option]')];options.forEach(n=>n.setAttribute('aria-selected','false'));
    const preserved=options.findIndex(n=>n.id===previous);if(preserved>=0)select(preserved);
  }
  function renderGroups(values,q){
    return values.filter(g=>g.items.length).map(g=>`<div role="group" aria-label="${E(labels[g.kind]||g.kind)}"><h3><span aria-hidden="true">${symbols[g.kind]||'◇'}</span> ${E(labels[g.kind]||g.kind)} <small>${g.total}</small></h3>${g.items.map((r,i)=>`<button type="button" role="option" aria-selected="false" id="gs-${g.kind}-${i}" data-kind="${E(g.kind)}" data-index="${i}"><strong>${highlight(r.title,q)}</strong><small>${highlight(r.context,q)}</small><span class="global-search-destination">${r.action?'Ejecutar acción':E(r.kind==='section'?'Ir a esta sección':'Abrir '+({organization:'empresa',campaign:'campaña',request:'solicitud',form:'formulario',partner:'Partners',enrollment:'inscripciones',user:'equipo y usuarios',brand:'Catálogo de marcas',subscriber:'Suscriptores',plan:'Planes',product:'Productos'}[r.kind]||'resultado'))} <span aria-hidden="true">↗</span></span></button>`).join('')}${!groupFilter&&g.total>5?`<button type="button" role="option" aria-selected="false" id="gs-all-${g.kind}" data-all="${E(g.kind)}" class="global-search-all">Ver todos (${g.total}) →</button>`:''}${groupFilter&&offset+g.items.length<g.total?`<button type="button" role="option" id="gs-next" data-next>Siguientes resultados →</button>`:''}${groupFilter&&offset>0?'<button type="button" role="option" id="gs-previous" data-previous>← Anteriores</button>':''}</div>`).join('');
  }
  async function run(){
    cancel();const version=generation,identity=who(),q=input.value.trim();
    if(owner!==identity){owner=identity;recent=[];}
    groups=localGroups(q).filter(g=>!groupFilter||g.kind===groupFilter).map(g=>({...g,items:g.items.slice(offset,offset+(groupFilter?20:5))}));draw();
    if(q.length<2||groupFilter&&['section','action'].includes(groupFilter))return;
    status.textContent='Buscando en los datos de tu cuenta…';controller=new AbortController();
    try{
      const response=await fetch('/v1/'+(partner?'partner':'operator')+'/global-search',{method:'POST',headers:{'Authorization':'Bearer '+context().token,'Content-Type':'application/json'},cache:'no-store',signal:controller.signal,body:JSON.stringify({query:q,group:groupFilter,offset,...(partner&&portfolio()?{portfolio_id:portfolio()}:{})})});
      if(!response.ok)throw new Error(response.status===429?'Demasiadas búsquedas. Esperá un momento.':'No se pudo buscar. Volvé a intentar.');
      const data=await response.json();if(version!==generation||identity!==who()||!dialog.open)return;
      groups.push(...data.groups);draw();
    }catch(error){if(error.name!=='AbortError'&&version===generation&&identity===who()){status.textContent=error.message;}}
  }
  function open(trigger){
    if(!context().user)return;
    opener=trigger;groupFilter=null;offset=0;input.value='';
    if(owner!==who()){owner=who();recent=[];}
    if(!dialog.open)dialog.showModal();mounted.forEach(({input})=>input.setAttribute('aria-expanded','true'));
    input.focus();run();
  }
  input.oninput=()=>{cancel();active=-1;input.removeAttribute('aria-activedescendant');groupFilter=null;offset=0;groups=[];results.replaceChildren();status.textContent='Buscando…';timer=setTimeout(run,200);};
  dialog.querySelector('[data-clear]').onclick=()=>{input.value='';groupFilter=null;offset=0;input.focus();run();};
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();results.querySelectorAll('[role=option]')[Math.max(0,active)]?.click();};
  function select(index){const choices=[...results.querySelectorAll('[role=option]')];if(!choices.length)return;active=(index+choices.length)%choices.length;choices.forEach((n,i)=>n.setAttribute('aria-selected',String(i===active)));input.setAttribute('aria-activedescendant',choices[active].id);choices[active].scrollIntoView({block:'nearest'});}
  dialog.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();close();return;}if(['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();input.focus();select(active<0?(e.key==='ArrowDown'?0:-1):active+(e.key==='ArrowDown'?1:-1));}if(e.key==='Enter'&&e.target===input){e.preventDefault();results.querySelectorAll('[role=option]')[Math.max(0,active)]?.click();}});
  function activate(row){
    const term=input.value.trim();if(term){recent=[term,...recent.filter(r=>r!==term)].slice(0,5);}
    close();
    if(row.action==='theme'){document.querySelector(partner?'#theme':'#theme-toggle')?.click();return;}
    if(row.action==='logout'){recent=[];document.querySelector(partner?'#logout':'#logout-button')?.click();return;}
    if(row.action?.startsWith('invite')){
      const selector=row.action==='invite-partner'?'.partner-enrollments [data-invite]':'[data-company-invite]';
      const click=()=>{const target=[...document.querySelectorAll(selector)].find(n=>n.getClientRects().length);if(target){target.click();return Boolean(document.querySelector('.company-invitation-dialog[open]'));}return false;};
      if(location.hash===row.href&&click())return;
      location.hash=row.href;const observer=new MutationObserver(()=>{if(click())observer.disconnect();});observer.observe(document.querySelector('#app-view'),{childList:true,subtree:true});setTimeout(()=>observer.disconnect(),8000);return;
    }
    location.hash=row.href;
  }
  results.onclick=e=>{
    const node=e.target.closest('[role=option]');if(!node)return;
    if(node.hasAttribute('data-recent')){input.value=recent[Number(node.dataset.recent)];groupFilter=null;offset=0;run();input.focus();return;}
    if(node.hasAttribute('data-all')){groupFilter=node.dataset.all;offset=0;run();return;}
    if(node.hasAttribute('data-back')){groupFilter=null;offset=0;run();return;}
    if(node.hasAttribute('data-next')||node.hasAttribute('data-previous')){offset+=node.hasAttribute('data-next')?20:-20;run();return;}
    const source=input.value.trim()||groupFilter?groups:localGroups('');const row=source.find(g=>g.kind===node.dataset.kind)?.items[Number(node.dataset.index)];if(row)activate(row);
  };
  document.addEventListener('click',e=>{const trigger=e.target.closest('#command-palette-button,#partner-go');if(!trigger)return;e.preventDefault();e.stopImmediatePropagation();open(trigger);},true);
  document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&context().user){e.preventDefault();e.stopImmediatePropagation();if(dialog.open)close();else open(document.activeElement);}},true);
  window.addEventListener('hashchange',close);
  function mount(host){
    if(!host)return;mounted.delete(host);
    host.innerHTML='<input type="search" readonly class="global-search-trigger" aria-label="Buscar en Hooklight" placeholder="Buscar en Hooklight…" aria-haspopup="dialog" aria-expanded="false">';
    const trigger=host.querySelector('input');trigger.onclick=()=>open(trigger);trigger.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open(trigger);}};mounted.set(host,{input:trigger});
  }
  return {mount,close,reset(){close();mounted.clear();if(owner!==who()){recent=[];owner='';}},focus(host){open(mounted.get(host)?.input||document.activeElement);}};
}
