/* Product navigation is presentation only. API authorization remains authoritative. */
(function(root){
  if(typeof document!=='undefined'){
    const shortcut=()=>document.querySelectorAll('[data-os-shortcut]').forEach(node=>{node.textContent=/Mac|iPhone|iPad/.test(navigator.userAgentData?.platform||navigator.platform)?'(⌘ K)':'(Ctrl + K)';});
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',shortcut,{once:true});else shortcut();
  }
  const products={
    simulation:{name:'Simulator',icon:'simulator',start:'#/global',description:'Creá campañas y seguí quién abre, hace clic o reporta.'},
    guard:{name:'Guard',icon:'guard',start:'#/products/guard',open:'https://mail.google.com/mail/u/0/',description:'Mirá cómo la extensión de Gmail analiza y marca el riesgo.',menu:[['overview','Resumen'],['configuration','Configuración'],['emails','Correos analizados']]},
    verify:{name:'Verify',icon:'verify',start:'#/products/verify',open:'/soluciones/verify.html',description:'Revisá mensajes y enlaces sospechosos y lo que consulta el equipo.',menu:[['overview','Resumen'],['consultations','Consultas'],['quota','Configuración del producto']]},
    academy:{name:'Academy',icon:'academy',start:'#/products/academy',open:'/soluciones/academy.html',description:'Seguí la práctica y el avance de formación de cada persona.',menu:[['overview','Resumen'],['progress','Progreso'],['configuration','Configuración del producto']]},
    partner:{name:'Partner',icon:'partner',start:'#/products/partner',open:'/partner/',description:'Gestioná revendedores y las organizaciones a cargo de cada uno.',menu:[['overview','Resumen'],['configuration','Configuración del producto']]}
  };
  const administration={
    partners:{name:'Partners',icon:'partner',description:'Gobierno del programa: accesos, derechos y suspensión. La operación ocurre en la plataforma partner.'},
    catalog:{name:'Catálogo de marcas',icon:'tag',description:'Marcas, identidad visual y referencias para revisión.'},
    data:{name:'Datos del sistema',icon:'database',description:'Consulta de la información del sistema, en solo lectura.'},
    users:{name:'Usuarios y roles',icon:'users',description:'Equipo Hooklight: puestos de plataforma y alcance de clientes.'},
    configuration:{name:'Configuración del sistema',icon:'settings',description:'Operación segura, integraciones, seguridad y automatización.'},
    plans:{name:'Planes y productos',icon:'package',description:'Productos, planes y suscriptores: personas, empresas y partners.'},
    audit:{name:'Auditoría',icon:'history',description:'Trazabilidad de las operaciones: quién hizo qué y cuándo.'}
  };
  const paths={pause:'M9 5v14M15 5v14',simulator:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 12h.01',guard:'m12 3 7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3 M9 12l2 2 4-4',verify:'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M16 16l5 5',academy:'m3 8 9-4 9 4-9 4-9-4 M7 10v5c0 3 10 3 10 0v-5',partner:'M8 5a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M2 20c0-7 12-7 12 0 M16 6a3 3 0 0 1 0 6 M16 15c4 0 6 2 6 5',tag:'M3 3h7l11 11-7 7L3 10Z M7 7h.01',database:'M4 6c0-5 16-5 16 0s-16 5-16 0v12c0 5 16 5 16 0V6 M4 12c0 5 16 5 16 0',users:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M18 4a4 4 0 0 1 0 7 M22 21v-2a4 4 0 0 0-3-4',settings:'M4 6h16 M4 12h16 M4 18h16 M8 3v6 M16 9v6 M10 15v6',package:'m3 7 9-5 9 5v10l-9 5-9-5V7 m0 0 9 5 9-5 M12 12v10 M7 4l10 6',history:'M3 11a9 9 0 1 1 2 7 M3 3v8h8 M12 7v5l3 2'};
  paths.metrics='M3 19h18M6 15v-4m6 4V7m6 8V4';
  const icon=name=>`<svg viewBox="0 0 24 24" width="23" height="23" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]||paths.settings}"/></svg>`;
  function route(hash){
    if(!hash||hash==='#'||hash==='#/'||hash==='#/home')return {view:'hub'};
    const path=hash.replace(/^#/,'').split('?')[0],parts=path.split('/').filter(Boolean);
    if(parts[0]==='products'&&parts[1]==='simulation'&&parts[2]==='configuration'&&parts.length===3)return {view:'product',product:'simulation',section:'configuration'};
    if(parts[0]==='account'&&parts.length===1)return {view:'account'};
    if(parts[0]==='products'){
      const p=products[parts[1]],section=parts[2]||'overview';
      if(!p?.menu||parts.length>3||!p.menu.some(([key])=>key===section))throw new Error('Ruta inválida');
      return {view:'product',product:parts[1],section};
    }
    if(parts[0]==='administration'&&parts[1]==='plans'){
      if(parts.length>4||parts[2]&&!['products','plans','subscribers'].includes(parts[2])||parts[3]&&(parts[2]!=='products'||!['verify','guard','simulation','academy','metrics','partners'].includes(parts[3])))throw new Error('Ruta inválida');
      return {view:'administration',section:'plans',entitlementTab:parts[2]||'products',productCode:parts[3]||null};
    }
    if(parts[0]==='administration'){
      if(parts.length>2 && !(parts.length===3&&parts[1]==='catalog'&&parts[2]==='pending') || parts[1]&&!administration[parts[1]])throw new Error('Ruta inválida');
      if(parts[2])return {view:'administration',section:'catalog',subsection:'pending'};
      return {view:'administration',section:parts[1]||'home'};
    }
    return null;
  }
  function productForRoute(r,previous='simulation'){
    return r.view==='product'?r.product:r.view==='administration'?'administration':['hub','account'].includes(r.view)?'hub':'simulation';
  }
  function surface(product){
    const target=products[product].open;
    // Same LOCAL website origin already used by local-home.html; hosted paths stay relative.
    const local=typeof location!=='undefined'&&['localhost','127.0.0.1'].includes(location.hostname);
    return local&&location.port==='8010'&&['verify','academy'].includes(product)?`http://${location.hostname}:8765${target}`:target;
  }
  function switcher(){return '';}
  function hub(user={role:"platform_admin"},entitlements=null){return `<div class="product-hub-grid">${Object.entries(products).filter(([key,p])=>!p.hidden&&(key!=='guard'||['platform_admin','campaign_manager'].includes(user.role))).map(([key,p])=>{const blocked=entitlements&&!entitlements.products.includes(key);return `<a class="product-tile${blocked?' product-unavailable':''}" data-product="${key}" href="${blocked?'#/products/'+key+'/'+(key==='verify'?'quota':'configuration'):p.start}"><div class="product-tile-top"><span class="product-tile-icon">${icon(p.icon)}</span><h2>${p.name}</h2><p>${p.description}</p></div><span class="product-enter"><span aria-hidden="true">↗</span>${blocked?'Ver disponibilidad':'Entrar'}</span></a>`;}).join('')}</div>`;}
  function adminLink(admin,r,navIcon){return false?`<div class="transversal-navigation"><a class="nav-item${r.view==='administration'?' active':''}" ${r.view==='administration'?'aria-current="page"':''} href="#/administration">${navIcon('administration')}<span>Administración</span></a></div>`:'';}
  const subscriberHref=(product,filters={})=>'#/administration/plans/subscribers?'+new URLSearchParams({product,...filters});
  const menuIcons={overview:'activity',consultations:'list',emails:'list',progress:'activity',configuration:'gear',quota:'gear'};
  function sidebar(product,r,admin,navIcon,role='platform_admin'){const p=products[product];return `<div class="sidebar-links"><p class="nav-group">${p.name}</p>${p.menu.filter(([key])=>!(product==='academy'&&role==='analyst'&&key==='progress')).map(([key,label])=>`<a class="nav-item${r.view==='product'&&r.section===key?' active':''}" ${r.view==='product'&&r.section===key?'aria-current="page"':''} href="#/products/${product}${key==='overview'?'':'/'+key}">${navIcon(menuIcons[key]||'activity')}<span>${label}</span></a>`).join('')}${adminLink(admin,r,navIcon)}</div>`;}
  function attentionRank(row,product){
    if(!row.active||row.kind==='partner'||!row.products.includes(product))return 0;
    if(row.product_attention!=null)return row.product_attention;
    if(product==='verify'&&row.quota_level==='full')return 1;
    if(product==='verify'&&row.quota_level==='near')return 2;
    return row.usage[product]===0&&(product!=='academy'||!row.academy_active)?3:0;
  }
  function attentionLabel(rank,product){
    if(rank===1)return 'Cuota agotada';
    if(rank===2)return 'Cerca del límite de Verify';
    if(rank===4)return 'Baja tasa de finalización';
    return product==='academy'?'Sin actividad registrada en el período':'Sin uso en el período';
  }
  function openPartner(token,portfolio){
    if(!token)return;
    const url=new URL('/partner/',location.origin);
    if(portfolio)url.searchParams.set('portfolio_id',portfolio);
    sessionStorage.setItem('hooklight_partner_token',token);
    const opened=window.open(url,'_blank');
    if(opened)opened.opener=null;
  }
  const api={products,administration,route,productForRoute,surface,switcher,hub,sidebar,adminLink,icon,openPartner,subscriberHref,attentionRank,attentionLabel};
  root.HooklightProducts=api;if(typeof module!=='undefined')module.exports=api;
})(typeof globalThis!=='undefined'?globalThis:this);

function createProductWorkspace({api,state,escapeHtml:E,context,current,allOrganizations,legacyAdministration,activityHistory}){
  const P=HooklightProducts,el=id=>document.getElementById(id);
  const openPartner=portfolio=>P.openPartner(state.token,portfolio);
  const panel=(title,description)=>`<article class="product-shell-card"><h2>${E(title)}</h2><p>${E(description)}</p></article>`;
  function heading(title,description,kind){
    el('navigation-title').textContent=title;el('navigation-description').textContent=description;
    el('navigation-kind').textContent=kind;el('navigation-icon').innerHTML=P.icon('settings');
    el('navigation-actions').replaceChildren();el('navigation-count').textContent='';
    el('breadcrumbs').hidden=true;el('navigation-back').hidden=true;
  }
  const platformAdministration=createPlatformAdministration({api,state,escapeHtml:E,current});
  async function administration(route,version){
    if(state.user?.role!=='platform_admin')throw new Error('Sección no disponible.');
    const section=route.section||'home',host=el('navigation-results'),definition=P.administration[section];
    el('navigation-panel').dataset.kind='administration';
    if(section==='home'){
      heading('Administración','Centro de control del sistema. Elegí una sección para entrar.','TRANSVERSAL · SOLO ADMINISTRACIÓN');
      host.innerHTML=`<div class="administration-grid">${['users','plans','partners','catalog','data','configuration','audit'].map(key=>[key,P.administration[key]]).map(([key,d])=>`<a class="administration-card" href="#/administration/${key}"><span class="administration-card-icon">${P.icon(d.icon)}</span><h2>${d.name}</h2><p>${d.description}</p><span class="administration-card-open">Abrir sección <span aria-hidden="true">→</span></span></a>`).join('')}</div>`;
      return;
    }
    heading(definition.name,definition.description,'ADMINISTRACIÓN');el('navigation-icon').innerHTML=P.icon(definition.icon);
    el('navigation-back').hidden=false;el('navigation-back').href='#/administration';el('navigation-back').textContent='← Administración';
    if(section==='partners'){
      const portfolios=await api('/v1/partner/portfolios');
      if(!current(version))return;
      host.innerHTML=`<article class="product-shell-card"><h2>Carteras Partner</h2>${portfolios.length?`<label>Cartera<select data-partner-portfolio>${portfolios.map(p=>`<option value="${E(p.id)}">${E(p.name)}</option>`).join('')}</select></label><button type="button" class="button primary" data-open-partner>Abrir Partner</button>`:'<p>No hay carteras disponibles.</p>'}</article><div data-partner-enrollment></div><div data-partner-governance></div>`;
      const button=host.querySelector('[data-open-partner]');
      if(button)button.onclick=()=>openPartner(host.querySelector('[data-partner-portfolio]').value);
      // B4 · inscripción de partners por invitación (invitar, revisar, aprobar).
      if(window.HooklightPartnerEnrollment)HooklightPartnerEnrollment.mount({host:host.querySelector('[data-partner-enrollment]'),api,E,current:()=>current(version),openPartner});
      const governance=host.querySelector('[data-partner-governance]');
      try{await HooklightOrder.partners({host:governance,api,E,current:()=>current(version),openPartner});}
      catch(error){if(current(version))governance.textContent='Los controles de gobierno del programa no están disponibles.';}
      return;
    }
    if(section==='plans'){await HooklightEntitlements.mount({host,api,state,E,current,version,route,openPartner});return;}
    if(section==='configuration'){await mountConfiguration({host,api,E,current:()=>current(version)});return;}
    if(section==='data'){await mountSystemData({host,api,E,current:()=>current(version)});return;}
    if(section==='users'){await platformAdministration.users(host,version);return;}
    if(section==='audit'){await platformAdministration.audit(host,version);return;}
    if(section==='catalog'){await createBrandCatalog({api,state,escapeHtml:E,current}).render(route,version);return;}
    host.innerHTML=panel(definition.name,({catalog:'Espacio para consultar marcas y revisar referencias. La nueva gestión del catálogo se incorporará en la próxima etapa.',data:'La consulta y los filtros de datos se incorporarán en la próxima etapa.',users:'La gestión de accesos y permisos se incorporará en la próxima etapa.',plans:'La nueva organización de productos, planes y suscriptores se incorporará en la próxima etapa.',audit:'La vista completa de auditoría se incorporará en la próxima etapa.'})[section]);
    if(section==='catalog')el('administration-tools').hidden=false;
    if(section==='configuration'||section==='data'){
      const health=await api('/health/ready');if(!current(version))return;
      host.insertAdjacentHTML('beforeend',`<article class="product-shell-card"><h2>Estado actual del sistema</h2><dl class="product-facts"><div><dt>Entorno</dt><dd>${E(health.environment||'Sin confirmar')}</dd></div><div><dt>Transporte de correo</dt><dd>${E(health.email_transport||'Sin confirmar')}</dd></div></dl><p class="help-copy">Consultado en el servicio actual. Solo lectura.</p></article>`);
    }
    if(section==='audit')host.insertAdjacentHTML('beforeend','<a class="button secondary" href="#/activity">Consultar actividad existente →</a>');
  }
  async function product(route,version){
    if(state.user.role==='platform_admin'&&['guard','verify','academy'].includes(route.product)&&
       ['overview','emails','consultations','progress'].includes(route.section)){
      const p=P.products[route.product];
      heading(p.name,`Uso de ${p.name} en todas las organizaciones.`,p.name);
      el('navigation-icon').innerHTML=P.icon(p.icon);
      el('navigation-panel').dataset.kind='product';
      addSubscriberLink(route.product);
      el('navigation-actions').insertAdjacentHTML('beforeend',`<a class="button primary" href="${P.surface(route.product)}" target="_blank" rel="noopener">Abrir ${p.name} ↗</a>`);
      await HooklightProductSummary.mount({host:el('navigation-results'),api,E,product:route.product,section:route.section,current:()=>current(version)});
      return;
    }
    if(route.product==='partner'){
      const host=el('navigation-results');heading('Partner','Gestioná revendedores y las organizaciones a cargo de cada uno.','Partner');
      el('navigation-icon').innerHTML=P.icon('partner');
      el('navigation-actions').innerHTML='<button class="button primary" data-partner-open>Abrir Partner</button>';
      el('navigation-actions').querySelector('button').onclick=()=>openPartner();
      if(state.user.role!=='platform_admin'){host.innerHTML='<article class="product-shell-card"><p>La gestión del programa Partner está reservada a Administración.</p></article>';return;}
      const summary=await api('/v1/operator/partner-summary');if(!current(version))return;
      host.innerHTML=`<dl class="product-facts product-overview-facts">${[['Partners activos',summary.partners],['Empresas cliente',summary.clients],['Campañas activas',summary.running],['Inscripciones para revisar',summary.pending]].map(([label,n])=>`<div><dd>${E(n)}</dd><dt>${label}</dt></div>`).join('')}</dl>${state.user.role==='platform_admin'?'<a class="button secondary" href="#/administration/partners">Administración → Partners</a>':''}`;return;
    }
    if(route.product==='guard'&&route.section==='overview'){await guardDashboard(version);return;}
    if (route.section==='configuration'||route.section==='quota'||route.product==='academy'&&state.user.role==='analyst'){
      await HooklightOrder.productConfiguration({host:el('navigation-results'),api,state,E,context,allOrganizations,current:()=>current(version),version,product:route.product,heading});
      return;
    }
    const p=P.products[route.product],title=p.menu.find(([key])=>key===route.section)[1],host=el('navigation-results');
    heading(route.section==='overview'?p.name:title,'',p.name);
    el('navigation-icon').innerHTML=P.icon(p.icon);
    el('navigation-panel').dataset.kind='product';
    el('navigation-actions').innerHTML=`<a class="button primary" href="${P.surface(route.product)}" target="_blank" rel="noopener">Abrir ${p.name}</a>`;
    if(state.user.role==='platform_admin'&&route.section==='overview'){
      addSubscriberLink(route.product);
      const container=document.createElement('div');
      host.replaceChildren(container);
      await usageSummary(container,route.product,version);
      if(!current(version))return;
      if(route.product==='academy')return;
      if(route.product==='verify'){
        const detail=document.createElement('div');
        host.append(detail);
        await verifyActivity(detail,route.section,version);
        return;
      }
    }
    if (route.product==='verify'){
      await verifyActivity(host,route.section,version);
      return;
    }
    const labels=({guard:['Analizados','Riesgo medio','Alto / crítico'],academy:['Ejercicios','Completado','Participantes'],partner:['Partners','Clientes','Campañas activas']})[route.product];
    const facts=`<dl class="product-facts product-overview-facts">${labels.map(label=>`<div><dd aria-label="Sin datos">—</dd><dt>${label}</dt></div>`).join('')}</dl><p class="product-data-note">${route.product==='guard'?'Guard se usa desde la extensión instalada en Gmail. ':''}Sin datos</p>`;
    const copy={configuration:'Espacio para la configuración de Guard. Los controles detallados se incorporarán en la próxima etapa.',emails:'El listado de correos analizados se incorporará en la próxima etapa.',consultations:'El historial de consultas se incorporará en la próxima etapa.',quota:'La consulta de cuotas y planes se incorporará en la próxima etapa.'};
    host.innerHTML=panel(p.name,copy[route.section]||'Consultá la información disponible por organización.');
    if(route.product==='partner'){host.innerHTML=route.section==='configuration'?panel('Configuración de Partner','La gestión de clientes y equipo está disponible en la superficie actual de Partner, desde Abrir Partner.'):facts;return;}
    if(route.section==='overview')host.innerHTML=facts;
    if(route.product==='guard'&&route.section!=='overview')return;
    const organizations=state.user.role==='platform_admin'?await allOrganizations(version):[{id:state.user.organization_id,name:state.user.organization_name||'Mi organización'}];
    if(!current(version))return;
    host.insertAdjacentHTML('beforeend',`<article class="product-shell-card"><label class="product-organization">Organización<select data-product-organization><option value="">Elegí una organización</option>${organizations.map(org=>`<option value="${E(org.id)}">${E(org.name)}</option>`).join('')}</select></label><div data-product-content class="product-read-content"><p>Seleccioná una organización para consultar sus datos actuales.</p></div></article>`);
    const select=host.querySelector('select'),content=host.querySelector('[data-product-content]');
    select.onchange=async()=>{
      if(!select.value){content.textContent='Seleccioná una organización para consultar sus datos actuales.';return;}
      select.disabled=true;content.textContent='Consultando…';
      try{
        await context(select.value,version);if(!current(version))return;
        const data=await api(route.product==='guard'?'/v1/guard/status':'/v1/academy/organization/overview');if(!current(version))return;
        if(route.product==='guard')content.innerHTML=`<dl class="product-facts"><div><dt>Permiso de Guard</dt><dd>${data.permission_enabled?'Habilitado':'Deshabilitado'}</dd></div><div><dt>Campaña activa</dt><dd>${data.campaign_active?'Sí':'No'}</dd></div><div><dt>Disponibilidad</dt><dd>${data.available?'Disponible':'No disponible'}</dd></div></dl>${data.blocked_reason?`<p>${E(data.blocked_reason)}</p>`:''}<p class="help-copy">Estado actual consultado en Guard.</p>`;
        else if(route.section==='progress')content.innerHTML=`<dl class="product-facts">${[['active_learners','Participantes con progreso'],['completed_exercises','Ejercicios completados'],['attempted_exercises','Ejercicios intentados']].map(([key,label])=>`<div><dt>${label}</dt><dd>${E(String(data[key]??'Sin datos'))}</dd></div>`).join('')}</dl><p class="help-copy">${E(data.privacy_notice||'Datos agregados por organización.')}</p>`;
        else content.innerHTML=`<div class="product-lessons">${(data.recommendations||[]).map(item=>`<article><h3>${E(({'verificar-remitente':'Comprobar quién escribe','verificar-enlaces':'Revisar enlaces sin abrirlos','proteger-datos':'Proteger datos y credenciales','pausa-ante-urgencia':'Frenar la urgencia','adjuntos-seguros':'Tratar adjuntos con cuidado','casillas-compartidas':'Decidir en casillas compartidas'})[item.lesson_slug]||'Contenido recomendado')}</h3><p>${E(item.reason||'Recomendación de Academy')}</p></article>`).join('')||'<p>No hay recomendaciones registradas para esta organización.</p>'}</div>`;
      }catch(error){if(current(version))content.textContent=error.message;}
      finally{if(current(version))select.disabled=false;}
    };
  }
  function addSubscriberLink(product){
    el('navigation-actions').insertAdjacentHTML('beforeend',`<a class="button secondary" href="${P.subscriberHref(product)}">Ver suscriptores de ${P.products[product].name} →</a>`);
  }
  let usageChart,chartTheme;
  function resetUsageChart(){
    window.HooklightProductSummary?.destroy();
    chartTheme?.disconnect();
    usageChart?.destroy();
    chartTheme=usageChart=null;
  }
  function drawUsageChart(canvas,days){
    if(!canvas||!window.Chart)return;
    const color=()=>getComputedStyle(canvas);
    const palette=color();
    const chart=new window.Chart(canvas,{
      type:'bar',
      data:{
        labels:days.map(day=>day.date.slice(5).split('-').reverse().join('/')),
        datasets:[
          {label:'Propios',data:days.map(day=>day.direct),backgroundColor:palette.getPropertyValue('--usage-color').trim()},
          {label:'Vía partners',data:days.map(day=>day.partner),backgroundColor:palette.getPropertyValue('--usage-partner-color').trim()}
        ]
      },
      options:{
        locale:'es-AR',responsive:true,maintainAspectRatio:false,animation:false,
        interaction:{mode:'index',intersect:false},
        plugins:{legend:{position:'bottom',labels:{color:palette.getPropertyValue('--text').trim()}},
          tooltip:{callbacks:{label:item=>item.formattedValue+' '+item.dataset.label.toLocaleLowerCase('es-AR')}}},
        scales:{
          x:{stacked:true,ticks:{autoSkip:false,maxRotation:0,color:palette.getPropertyValue('--muted').trim(),
            callback:function(value,index,ticks){
              const last=ticks.length-1;
              const step=Math.max(1,Math.ceil(last/(canvas.clientWidth<500?5:10)));
              return index===0||index===last||index%step===0&&index+step/2<last?this.getLabelForValue(value):'';
            }
          },grid:{display:false}},
          y:{stacked:true,beginAtZero:true,ticks:{precision:0,color:palette.getPropertyValue('--muted').trim()},grid:{color:palette.getPropertyValue('--line').trim()}}
        }
      }
    });
    usageChart=chart;
    chartTheme=new MutationObserver(()=>{
      const theme=color();
      chart.options.scales.x.ticks.color=theme.getPropertyValue('--muted').trim();
      chart.options.scales.y.ticks.color=theme.getPropertyValue('--muted').trim();
      chart.options.scales.y.grid.color=theme.getPropertyValue('--line').trim();
      chart.options.plugins.legend.labels.color=theme.getPropertyValue('--text').trim();
      chart.data.datasets[1].backgroundColor=theme.getPropertyValue('--usage-partner-color').trim();
      chart.update('none');
    });
    chartTheme.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  }
  async function usageSummary(host,product,version){
    const title={guard:'Análisis de correos',verify:'Consultas',academy:'Ejercicios completados'}[product];
    host.innerHTML=`<section class="ent-usage-panel" data-product="${product}"><h2>Resumen de uso</h2>
      <form class="ent-filters"><label>Período<select name="days"><option value="7">Últimos 7 días</option><option value="30" selected>Últimos 30 días</option><option value="90">Últimos 90 días</option></select></label>
      <label>Origen<select name="origin"><option value="">Todos</option><option value="direct">Nuestros clientes</option><option value="partner">Vía partners</option></select></label></form>
      <div data-usage-results aria-live="polite"></div></section>`;
    const form=host.querySelector('form'),target=host.querySelector('[data-usage-results]');
    let ticket=0;
    const number=new Intl.NumberFormat('es-AR');
    const draw=async()=>{
      const turn=++ticket;
      resetUsageChart();
      target.textContent='Cargando uso…';
      try{
        const data=await api('/v1/administration/entitlements/subscriber-usage?days='+form.elements.days.value);
        if(!current(version)||ticket!==turn)return;
        const origin=form.elements.origin.value;
        const rows=data.subscribers.filter(r=>r.active&&r.kind!=='partner'&&r.products.includes(product)&&
          (!origin||(origin==='partner')===Boolean(r.partner_names.length)));
        const known=rows.filter(r=>r.usage[product]!=null);
        const total=known.reduce((sum,r)=>sum+r.usage[product],0);
        const users=known.filter(r=>r.usage[product]>0||product==='academy'&&r.academy_active>0);
        const attention=rows.map(row=>({row,rank:P.attentionRank(row,product)})).filter(item=>item.rank)
          .sort((a,b)=>a.rank-b.rank);
        const participants=rows.reduce((sum,r)=>sum+(r.academy_active||0),0);
        const indicators=[[title,known.length?number.format(total):'Sin datos'],['Suscriptores con actividad',users.length],['Para atender',attention.length]];
        if(product==='academy')indicators.push(['Personas con progreso',participants?number.format(participants):'Sin datos']);
        const end=Date.parse(data.period_end+'T00:00:00Z');
        const daily=Array.from({length:data.days},(_,index)=>{
          const date=new Date(end-(data.days-1-index)*86400000).toISOString().slice(0,10);
          const groups=data.daily[product]?.[date];
          return {date,direct:origin==='partner'?0:groups?.direct||0,partner:origin==='direct'?0:groups?.partner||0};
        });
        const hasUsage=daily.some(day=>day.direct||day.partner);
        const empty=product==='verify'?`Sin consultas en los últimos ${data.days} días`:'Sin datos diarios.';
        const values=day=>`${number.format(day.direct)} propios · ${number.format(day.partner)} vía partners`;
        const chart=hasUsage?`<div class="ent-usage-chart"><canvas role="img" aria-label="${title} por día, por origen"></canvas></div>
          <p class="ent-usage-caption">Último día · ${daily.at(-1).date.split('-').reverse().join('/')} · ${values(daily.at(-1))}</p>
          <details class="ent-usage-breakdown"><summary>Ver valores por día</summary>
          <table><thead><tr><th scope="col">Día</th><th scope="col">Propios</th><th scope="col">Vía partners</th></tr></thead>
          <tbody>${daily.map(day=>`<tr><th scope="row"><time datetime="${day.date}">${day.date.split('-').reverse().join('/')}</time></th><td>${number.format(day.direct)}</td><td>${number.format(day.partner)}</td></tr>`).join('')}</tbody></table></details>`:`<p>${empty}</p>`;
        const list=items=>items.length?`<ul class="ent-usage-list">${items.slice(0,5).map(({row,detail,rank})=>`<li><a href="${E(P.subscriberHref(product,{subscriber:row.id}))}">${E(row.name)}</a><span data-attention-rank="${rank||0}">${E(detail)}</span></li>`).join('')}</ul>`:'<p>Sin datos</p>';
        const ranked=[...users].sort((a,b)=>b.usage[product]-a.usage[product]);
        const attentionHref=P.subscriberHref(product,{attention:'1',days:data.days,origin});
        target.innerHTML=`<div class="ent-usage-stats">${indicators.map(([label,value])=>`<article><span>${label}</span><strong>${E(value)}</strong></article>`).join('')}</div>
          <section class="ent-usage-trend"><h3>${title} por día</h3>${chart}</section>
          <div class="ent-detail-grid ent-usage-directory">
          <article><h3>Quién más usa ${P.products[product].name}</h3>${list(ranked.map(row=>({row,detail:number.format(row.usage[product])})))}</article>
          <article><h3>Para atender</h3>${list(attention.map(({row,rank})=>({row,rank,detail:P.attentionLabel(rank,product)})))}
          ${attention.length?`<a class="ent-usage-more" href="${E(attentionHref)}">${attention.length===1?'Ver el caso':`Ver los ${number.format(attention.length)}`} →</a>`:''}</article></div>`;
        drawUsageChart(target.querySelector('canvas'),daily);
      }catch(error){if(current(version)&&ticket===turn)target.textContent=error.message;}
    };
    form.onsubmit=e=>e.preventDefault();
    form.onchange=draw;
    await draw();
  }
  async function verifyActivity(host,section,version){
    const organizations=state.user.role==='platform_admin'?await allOrganizations(version):[];
    if (!current(version)) return;
    const organization=state.user.organization_id;
    const choices=organizations.length?'<label>Organización <select data-product-organization><option value="" disabled>Mi contexto actual</option>'+organizations.map(row=>
      '<option value="'+E(row.id)+'">'+E(row.name)+'</option>').join('')+'</select></label>':'';
    host.innerHTML='<article class="product-shell-card">'+choices+'<p class="help-copy">Últimos 30 días</p><div data-verify-activity aria-live="polite"></div></article>';
    const select=host.querySelector('select'),content=host.querySelector('[data-verify-activity]');
    const load=async()=>{
      if(select)select.disabled=true;
      content.textContent='Consultando actividad…';
      try{
        const selected=select?.value;
        const options={};
        if(selected&&selected!==state.user.organization_id){
          const scoped=await api('/v1/auth/organization',{method:'POST',body:JSON.stringify({organization_id:selected})});
          options.authorizationToken=scoped.access_token;
        }
        if(!current(version))return;
        const data=await api('/v1/operator/verify/activity',options);
        if(!current(version))return;
        if(!data.consultations){
          content.textContent='Sin consultas en los últimos 30 días';
          return;
        }
        const facts=section==='overview'?
          [['Consultas',data.consultations],['Riesgo alto o crítico',data.high_risk],['Plan actual',data.plan||'Sin plan de Verify']]:
          Object.entries(data.distribution);
        content.innerHTML=facts.length?'<dl class="product-facts product-overview-facts">'+facts.map(([label,value])=>
          '<div><dt>'+E(label==='Critico'?'Crítico':label)+'</dt><dd>'+E(value)+'</dd></div>').join('')+
          '</dl>':'<p>Sin consultas en los últimos 30 días</p>';
      }catch(error){if(current(version))content.textContent=error.message;}
      finally{if(select&&current(version))select.disabled=false;}
    };
    if(select){
      if(organizations.some(row=>row.id===organization))select.value=organization;
      select.onchange=load;
    }
    await load();
  }
  async function guardDashboard(version){
    const host=el('navigation-results');heading('Guard','Revisá las señales y entendé cada resultado.','Guard');
    el('navigation-panel').dataset.kind='product';el('navigation-icon').innerHTML=P.icon('guard');
    el('navigation-actions').replaceChildren();
    const orgs=state.user.role==='platform_admin'?await allOrganizations(version):[{id:state.user.organization_id,name:state.user.organization_name||'Mi organización'}];
    if(!current(version))return;
    host.innerHTML='<section class="analysis-guard"><div class="analysis-pause-slot" role="status"></div><header class="analysis-hero"><div><span class="analysis-eyebrow">GUARD · ACTIVIDAD</span><h2>Una señal. Una explicación.</h2><p>Análisis de los últimos 180 días, con el motivo de cada puntaje.</p></div><label class="product-organization">Organización<select data-product-organization><option value="">Elegí una organización</option>'+orgs.map(o=>'<option value="'+E(o.id)+'">'+E(o.name)+'</option>').join('')+'</select></label></header><div data-guard-dashboard><p>Sin datos · Elegí una organización para consultar su actividad.</p></div></section>';
    if(state.user.role==='platform_admin'){
      addSubscriberLink('guard');
      const summary=document.createElement('div');
      host.prepend(summary);
      await usageSummary(summary,'guard',version);
      if(!current(version))return;
    }
    const select=host.querySelector('select'),content=host.querySelector('[data-guard-dashboard]'),notice=host.querySelector('.analysis-pause-slot');let request=0;
    select.onchange=async()=>{const turn=++request;notice.replaceChildren();if(!select.value){content.textContent='Sin datos';return;}select.disabled=true;content.textContent='Consultando…';try{
      await context(select.value,version);const data=await api('/v1/guard/status');if(!current(version)||turn!==request)return;
      const a=data.activity||{},facts=[['analyzed','Analizados'],['medium','Riesgo medio'],['high_critical','Alto / crítico'],['catalog_impersonations','Posible suplantación']];
      const paused = data.permission_enabled && data.campaign_active;
      if (paused) {
        notice.innerHTML = `<div class="analysis-pause">
          <span class="analysis-pause-icon">${P.icon('pause')}</span>
          <div><strong>Guard está en pausa</strong><p>Simulator tiene una campaña en curso. Guard vuelve solo cuando termine, para no alterar la medición.</p></div>
        </div>`;
      }
      const statusText = data.available ? '● Disponible según el plan' : !data.permission_enabled
        ? 'Guard no está disponible con tu plan.' : data.blocked_reason || 'No disponible';
      const statusClass = data.available ? 'analysis-status' : 'analysis-status analysis-status-unavailable';
      const status = paused ? '' : `<div class="${statusClass}">${E(statusText)}</div>`;
      content.innerHTML=status+'<div class="analysis-stats">'+facts.map(([key,label])=>'<article><span>'+label+'</span><strong>'+E(String(a[key]??'Sin datos'))+'</strong>'+(key==='catalog_impersonations'?'<small>Marcas del catálogo</small>':'')+'</article>').join('')+'</div><div class="analysis-section-title"><h3>Actividad reciente</h3><span>Solo evidencia técnica · sin contenido del correo</span></div><div class="analysis-entries">'+(a.recent||[]).map(row=>'<details class="analysis-entry"><summary><span class="analysis-risk">'+E(row.risk_level==='Critico'?'Crítico':row.risk_level)+'</span><strong>'+row.risk_score+'/100</strong><span>'+E(new Date(row.created_at).toLocaleString('es-AR'))+'</span><span>Ver señales +</span></summary><ul>'+row.reasons.map(r=>'<li><strong>+'+r.weight+'</strong> '+E(r.description||r.code)+(r.evidence?.brand_name?'<small>Catálogo: '+E(r.evidence.brand_name)+' · '+E(r.evidence.observed_domain||'Sin datos')+'</small>':'')+'</li>').join('')+'</ul></details>').join('')+(a.has_data?'':'<p class="analysis-empty">Sin datos · Los análisis aparecerán acá después de usar Guard.</p>')+'</div><p class="analysis-footnote">'+E(a.notice||'Sin datos')+'</p>';
    }catch(e){if(current(version))content.textContent=e.message;}finally{if(current(version))select.disabled=false;}};
    if(orgs.length===1){select.value=orgs[0].id;await select.onchange();}
  }
  return {administration,product,resetUsageChart};
}
