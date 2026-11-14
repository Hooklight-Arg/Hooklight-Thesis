/* Comparison only. Selection/export never authorizes a campaign operation. */
const campaignStates={running:'En curso',draft:'Borrador',approved:'Aprobada',scheduled:'Programada',completed:'Terminada',cancelled:'Cancelada'};
function readOnlyStatus(value, escape){
  const label=campaignStates[value]||({pending:'Pendiente',request_pending:'Esperando aprobación',archived:'Archivada'})[value]||'Sin estado';
  const tone=value==='running'?'accent':value==='completed'?'success':'neutral';
  const stateClass=Object.hasOwn(campaignStates,value)?value:'';
  return `<span class="campaign-status state-chip ${stateClass} ${tone}">${escape(label)}</span>`;
}
if(typeof window!=='undefined')window.HooklightCampaignStatus=readOnlyStatus;
function createCampaignDirectory({api,context,escapeHtml,onError,
  read=query=>api('/v1/operator/campaign-directory?'+query),
  href=row=>'#/campaigns/'+encodeURIComponent(row.id), fixedStates=[], showOpens=true}) {
  const E=escapeHtml,defaults={search:'',organization_id:'',states:[],sort:'newest'};
  const states=campaignStates;
  const stages=[['running','En curso',['running']],['preparation','En preparación',['draft','approved','scheduled']],['closed','Cerradas',['completed','cancelled']]];
  const orders={newest:'Más recientes',oldest:'Más antiguas',clicks_desc:'Mayor % de clics / vulnerabilidad',clicks_asc:'Menor % de clics / vulnerabilidad',opens_desc:'Mayor % de aperturas',opens_asc:'Menor % de aperturas',participants_desc:'Más participantes',participants_asc:'Menos participantes'};
  if(!showOpens){delete orders.opens_desc;delete orders.opens_asc;}
  const funnel='<svg aria-hidden="true" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M3 5h18l-7 8v6l-4 2v-8z"/></svg>';
  let host=null,options={...defaults},limit=15,data=null,epoch=0,ticket=0,timer=null,identity='',selected=new Map(),popover=null,opener=null,toggleOpen=false;
  let expanded={running:true,preparation:false,closed:false},groups={},groupOffsets={running:0,preparation:0,closed:0},revealGroups=true;
  const nf=new Intl.NumberFormat('es-AR'),percent=value=>value===null?'—':nf.format(value)+'%';
  const date=value=>value?new Intl.DateTimeFormat('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}).format(new Date(value)):'—';
  function save(){try{sessionStorage.setItem(identity,JSON.stringify({options,limit}));}catch(_) {}}
  function restore(){options={...defaults,states:[]};limit=15;try{const v=JSON.parse(sessionStorage.getItem(identity));if(!v)return;
    if(typeof v.options?.search==='string'&&v.options.search.length<=160)options.search=v.options.search;
    if(typeof v.options?.organization_id==='string'&&/^(|[a-f\d-]{36})$/i.test(v.options.organization_id))options.organization_id=v.options.organization_id;
    if(Array.isArray(v.options?.states)&&v.options.states.length<=6&&v.options.states.every(s=>Object.hasOwn(states,s)))options.states=[...new Set(v.options.states)];
    if(Object.hasOwn(orders,v.options?.sort))options.sort=v.options.sort;
    if([10,15,30,50].includes(v.limit))limit=v.limit;
  }catch(_) {}}
  function closeFilter(){if(popover?.matches(':popover-open'))popover.hidePopover();opener?.setAttribute('aria-expanded','false');}
  function position(){if(!popover?.matches(':popover-open')||!opener?.isConnected)return;const a=opener.getBoundingClientRect(),b=popover.getBoundingClientRect();popover.style.left=Math.max(8,Math.min(a.left,innerWidth-b.width-8))+'px';popover.style.top=(a.bottom+b.height+8<innerHeight?a.bottom+6:Math.max(8,a.top-b.height-6))+'px';}
  function openFilter(button){
    if(toggleOpen||popover?.matches(':popover-open')){toggleOpen=false;closeFilter();return;}
    if(!popover){popover=document.createElement('div');popover.id='campaign-state-filter';popover.className='org-column-popover';popover.setAttribute('popover','auto');popover.setAttribute('role','dialog');popover.setAttribute('aria-label','Filtrar estado de campaña');document.body.append(popover);popover.addEventListener('beforetoggle',e=>{if(e.newState==='closed')opener?.setAttribute('aria-expanded','false');});window.addEventListener('resize',position);window.addEventListener('scroll',position,true);}
    opener=button;
    popover.innerHTML=`<form><fieldset><legend>Estado</legend>${stages.map(([,label,values])=>`<div class="campaign-filter-stage"><strong>${label}</strong>${values.map(value=>`<label class="org-filter-choice"><input name="states" type="checkbox" value="${value}" ${options.states.includes(value)?'checked':''}><span>${states[value]}</span></label>`).join('')}</div>`).join('')}</fieldset><p class="org-filter-help">Sin opciones marcadas: todos los estados.</p><div class="org-popover-actions"><button type="submit" class="button primary">Aplicar filtros</button><button type="button" class="text-button" data-clear-state>Limpiar este filtro</button></div></form>`;
    popover.querySelector('form').onsubmit=e=>{e.preventDefault();change({states:Array.from(popover.querySelectorAll('input:checked'),n=>n.value)});};
    popover.querySelector('[data-clear-state]').onclick=()=>change({states:[]});popover.showPopover();button.setAttribute('aria-expanded','true');position();popover.querySelector('input').focus({preventScroll:true});
  }
  function revealMatches(){revealGroups=true;host?.querySelectorAll('[data-campaign-scroll]').forEach(n=>{n.scrollTop=0;n.scrollLeft=0;});}
  function change(next){clearTimeout(timer);closeFilter();const previous=JSON.stringify([options.search,options.organization_id,options.states]);options={...options,...next};if(!Object.hasOwn(next,'sort')||previous!==JSON.stringify([options.search,options.organization_id,options.states]))revealMatches();groups={};groupOffsets={running:0,preparation:0,closed:0};selected.clear();load().catch(showError);}
  function showError(error){if(error.name==='AbortError'||!host?.isConnected)return;onError(error);host.querySelectorAll('[data-campaign-check],[data-select-campaign-page],[data-export-campaigns]').forEach(n=>n.disabled=true);const note=host.querySelector('[data-directory-error]');if(note){note.hidden=false;note.innerHTML='No se pudieron actualizar las campañas. <button class="text-button" type="button">Reintentar</button>';note.querySelector('button').onclick=()=>load().catch(showError);}}
  function heading(label,key){const active=options.sort.startsWith(key)||key==='date'&&['newest','oldest'].includes(options.sort),asc=options.sort.endsWith('_asc')||options.sort==='oldest';return `<button class="org-column-filter ${active?'is-filtered':''}" type="button" data-campaign-sort="${key}" aria-label="Ordenar por ${label.toLowerCase()}">${label} <span aria-hidden="true">${active?asc?'↑':'↓':'↕'}</span></button>`;}
  function ariaSort(key){return options.sort.startsWith(key)||key==='date'&&['newest','oldest'].includes(options.sort)?options.sort.endsWith('_asc')||options.sort==='oldest'?'ascending':'descending':'none';}

  function row(r){const url=E(href(r)),severity=r.click_rate===null?'':r.click_rate<10?'low':r.click_rate<20?'medium':'high';return `<tr class="campaign-row resource-row" data-campaign-row="${E(r.id)}">
    <td class="campaign-select"><input type="checkbox" data-campaign-check="${E(r.id)}" aria-label="Seleccionar ${E(r.name)}" ${selected.has(r.id)?'checked':''}></td>
    <th scope="row"><a class="campaign-name" href="${url}">${E(window.HooklightNavigation?.human({kind:'campaign',...r})||r.name)}</a><small class="campaign-organization">${E(r.organization_name)} · ${E(r.industry||'Sector sin informar')}</small></th>
    <td class="campaign-people"><strong>${r.participants==null?'—':nf.format(r.participants)}</strong><small>personas</small></td>
    <td>${r.click_rate===null?'<span class="campaign-no-results">—</span>':`<div class="campaign-results"><span class="campaign-clicks ${severity}"><strong>${percent(r.click_rate)}</strong><small>clics</small></span>${showOpens?`<span><strong>${percent(r.open_rate)}</strong><small>aperturas</small></span>`:''}</div>`}</td>
    <td>${readOnlyStatus(r.state,E)}</td>
    <td class="campaign-date">${r.date?`<time datetime="${E(r.date)}">${date(r.date)}</time>`:'—'}<small>${E(r.date_label)}</small></td>
    <td class="campaign-arrow"><a href="${url}" aria-label="Abrir campaña ${E(r.name)}">›</a></td></tr>`;}
  function selectionBar(){const bar=host.querySelector('[data-campaign-bulk]');bar.hidden=!selected.size;bar.querySelector('[data-campaign-selected-count]').textContent=nf.format(selected.size)+' seleccionadas';host.querySelectorAll('[data-select-campaign-page]').forEach(page=>{const items=groups[page.dataset.selectCampaignPage]?.items||[],count=items.filter(r=>selected.has(r.id)).length;page.checked=count>0&&count===items.length;page.indeterminate=count>0&&count<items.length;});}
  function exportSelected(){
    const records=[['Campaña','Organización','Sector','Participantes (personas)','Clics (%)','Aperturas (%)','Estado','Fecha','Contexto de fecha'],...[...selected.values()].map(r=>[r.name,r.organization_name,r.industry,r.participants,r.click_rate,r.open_rate,states[r.state],date(r.date),r.date_label])];
    const csv=records.map(record=>record.map(value=>'"'+String(value??'').replace(/^[=+@\-\t]/,"'$&").replaceAll('"','""')+'"').join(';')).join('\n');
    const url=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='hooklight-campanas.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function groupTable(key,label,resultKey){
    const items=groups[key]?.items||[],count=data.stage_counts[key]||0,start=groupOffsets[key];
    return `<details class="campaign-group ${key}" data-campaign-group="${key}" ${expanded[key]?'open':''}>
      <summary class="campaign-stage ${key}" aria-controls="campaign-group-${key}"><i aria-hidden="true"></i><strong>${label}</strong><span class="campaign-stage-count">${nf.format(count)}</span><svg class="campaign-stage-chevron" aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m7 10 5 5 5-5"/></svg></summary>
      <div id="campaign-group-${key}">
        <div class="org-table-wrap campaign-table-wrap" data-campaign-scroll="${key}" tabindex="0" role="region" aria-label="${label}: lista de campañas desplazable"><table class="campaign-table"><caption class="sr-only">Campañas: ${label}</caption><colgroup><col class="campaign-col-select"><col class="campaign-col-name"><col class="campaign-col-people"><col class="campaign-col-results"><col class="campaign-col-status"><col class="campaign-col-date"><col class="campaign-col-arrow"></colgroup><thead><tr><th scope="col"><input type="checkbox" data-select-campaign-page="${key}" aria-label="Seleccionar campañas de esta página de ${label.toLowerCase()}" ${items.length?'':'disabled'}></th><th scope="col">Campaña</th><th scope="col" aria-sort="${ariaSort('participants')}">${heading('Participantes','participants')}</th><th scope="col" aria-sort="${ariaSort(resultKey)}">${heading('Resultados',resultKey)}</th><th scope="col"><button class="org-column-filter ${options.states.length?'is-filtered':''}" type="button" data-campaign-state-filter aria-label="Filtrar estado${options.states.length?', filtro activo':''}" aria-expanded="false" aria-haspopup="dialog" aria-controls="campaign-state-filter">Estado ${funnel}</button></th><th scope="col" aria-sort="${ariaSort('date')}">${heading('Fecha','date')}</th><th scope="col"><span class="sr-only">Abrir</span></th></tr></thead><tbody>${items.length?items.map(row).join(''):`<tr><td colspan="7" class="empty-state">${count&&!groups[key]?.loaded?'Cargando campañas…':'No hay campañas para estos filtros.'}</td></tr>`}</tbody></table></div>
        ${count>limit?`<div class="campaign-pagination"><span>${start+1}–${Math.min(start+limit,count)} de ${nf.format(count)}</span><button type="button" class="button quiet" data-campaign-previous="${key}" ${start?'':'disabled'}>Anterior</button><button type="button" class="button quiet" data-campaign-next="${key}" ${start+limit<count?'':'disabled'}>Siguiente</button></div>`:''}
      </div></details>`;
  }
  function draw(focusSearch=false,caret=null,focusStage=null){
    const scrolls=new Map(Array.from(host.querySelectorAll('[data-campaign-scroll]'),n=>[n.dataset.campaignScroll,{top:n.scrollTop,left:n.scrollLeft}]));
    const chips=[];if(options.search)chips.push(['search',`Búsqueda: ${options.search}`]);if(options.organization_id)chips.push(['organization_id',`Organización: ${data.organizations.find(o=>o.id===options.organization_id)?.name||'Seleccionada'}`]);for(const s of options.states)chips.push(['state:'+s,states[s]]);
    const resultKey=options.sort.startsWith('opens')?'opens':'clicks';
    host.innerHTML=`<form class="org-filters campaign-filters"><div class="org-filter-main"><label class="org-name-search">Buscar campaña<input name="search" type="search" maxlength="160" value="${E(options.search)}" placeholder="Campaña, organización o sector"></label><label>Organización<select name="organization_id"><option value="">Todas las organizaciones</option>${data.organizations.map(o=>`<option value="${E(o.id)}" ${o.id===options.organization_id?'selected':''}>${E(o.name)}</option>`).join('')}</select></label><label>Ordenar por<select name="sort">${Object.entries(orders).map(([key,label])=>`<option value="${key}" ${options.sort===key?'selected':''}>${label}</option>`).join('')}</select></label></div>${chips.length?`<div class="org-filter-chips">${chips.map(([key,label])=>`<button type="button" data-remove-campaign-filter="${E(key)}" aria-label="Quitar ${E(label)}">${E(label)} <span aria-hidden="true">×</span></button>`).join('')}<button type="button" data-clear-campaign-filters>Borrar filtros</button></div>`:''}</form>
      <p data-directory-error class="campaign-load-error" role="alert" hidden></p><div class="campaign-list-meta"><p class="org-directory-summary" role="status">${nf.format(data.matched_total)} ${data.matched_total===1?'resultado':'resultados'}</p><label class="campaign-group-size">Filas por grupo <select data-campaign-page-size>${[10,15,30,50].map(n=>`<option ${n===limit?'selected':''}>${n}</option>`).join('')}</select></label></div>
      <div class="campaign-bulk" data-campaign-bulk hidden><strong data-campaign-selected-count></strong><button type="button" class="button secondary" data-export-campaigns>Exportar selección</button><button type="button" class="text-button" data-clear-campaign-selection>Deseleccionar</button></div>
      ${!data.matched_total?'<p class="empty-state" role="status">No hay campañas para estos filtros.</p>':''}<div class="campaign-groups">${stages.map(([key,label])=>groupTable(key,label,resultKey)).join('')}</div>
      <p class="campaign-metric-help campaign-footnote" title="Destinatarios únicos con clic o apertura sobre destinatarios únicos con envío confirmado, dentro del período de la campaña. Aperturas: registradas o inferidas por clic, sin duplicar destinatarios. Incluye casillas compartidas en las tasas, sin contarlas como personas. Verde: menos de 10%; amarillo: de 10% a menos de 20%; rojo: 20% o más.">Resultados: clics y aperturas sobre envíos confirmados ⓘ</p>`;
    const form=host.querySelector('form');form.onsubmit=e=>{e.preventDefault();change({search:form.elements.search.value});};
    form.elements.search.oninput=()=>{clearTimeout(timer);ticket++;selected.clear();selectionBar();host.querySelectorAll('[data-campaign-check],[data-select-campaign-page],[data-campaign-next],[data-campaign-previous]').forEach(n=>n.disabled=true);const input=form.elements.search;timer=setTimeout(()=>{options.search=input.value;revealMatches();groups={};groupOffsets={running:0,preparation:0,closed:0};load(true,input.selectionStart).catch(showError);},300);};
    for(const key of ['organization_id','sort'])form.elements[key].onchange=()=>change({[key]:form.elements[key].value,search:form.elements.search.value});
    host.querySelectorAll('[data-campaign-state-filter]').forEach(button=>{button.onpointerdown=()=>{toggleOpen=popover?.matches(':popover-open')||false;};button.onclick=e=>openFilter(e.currentTarget);});
    host.querySelectorAll('[data-remove-campaign-filter]').forEach(b=>b.onclick=()=>{const key=b.dataset.removeCampaignFilter;change(key.startsWith('state:')?{states:options.states.filter(s=>s!==key.slice(6))}:{[key]:''});});
    host.querySelector('[data-clear-campaign-filters]')?.addEventListener('click',()=>change({...defaults,states:[]}));
    host.querySelectorAll('[data-campaign-sort]').forEach(b=>b.onclick=()=>{const key=b.dataset.campaignSort,next=key==='date'?options.sort==='newest'?'oldest':'newest':options.sort===key+'_desc'?key+'_asc':key+'_desc';change({sort:next});});
    host.querySelectorAll('[data-campaign-check]').forEach(n=>n.onchange=()=>{const r=data.items.find(r=>r.id===n.dataset.campaignCheck);n.checked?selected.set(r.id,r):selected.delete(r.id);selectionBar();});
    host.querySelectorAll('[data-select-campaign-page]').forEach(input=>input.onchange=()=>{const key=input.dataset.selectCampaignPage;groups[key].items.forEach(r=>input.checked?selected.set(r.id,r):selected.delete(r.id));host.querySelectorAll(`[data-campaign-group="${key}"] [data-campaign-check]`).forEach(n=>n.checked=selected.has(n.dataset.campaignCheck));selectionBar();});
    host.querySelector('[data-clear-campaign-selection]').onclick=()=>{selected.clear();host.querySelectorAll('[data-campaign-check]').forEach(n=>n.checked=false);selectionBar();};host.querySelector('[data-export-campaigns]').onclick=exportSelected;
    host.querySelectorAll('.campaign-row').forEach(r=>r.onclick=e=>{if(!e.target.closest('a,button,input,label'))r.querySelector('a').click();});
    host.querySelector('[data-campaign-page-size]').onchange=e=>{limit=Number(e.target.value);groups={};groupOffsets={running:0,preparation:0,closed:0};load().catch(showError);};
    for(const [name,delta] of [['previous',-limit],['next',limit]])host.querySelectorAll('[data-campaign-'+name+']').forEach(button=>button.onclick=()=>{const key=button.dataset[name==='previous'?'campaignPrevious':'campaignNext'];groupOffsets[key]+=delta;delete groups[key];host.querySelector(`[data-campaign-scroll="${key}"]`).scrollTop=0;load(false,null,key).catch(showError);});
    host.querySelectorAll('[data-campaign-group]').forEach(details=>details.addEventListener('toggle',()=>{
      const key=details.dataset.campaignGroup;
      if(expanded[key]===details.open)return;
      expanded[key]=details.open;
      if(details.open&&!groups[key]?.loaded)load(false,null,key).catch(showError);
    }));
    for(const [key,scroll] of scrolls){const wrap=host.querySelector(`[data-campaign-scroll="${key}"]`);wrap.scrollTop=scroll.top;wrap.scrollLeft=scroll.left;}
    selectionBar();if(focusSearch){form.elements.search.focus({preventScroll:true});if(caret!==null)form.elements.search.setSelectionRange(caret,caret);}else if(focusStage)host.querySelector(`[data-campaign-group="${focusStage}"] summary`).focus({preventScroll:true});
  }
  async function load(focusSearch=false,caret=null,focusStage=null){
    save();closeFilter();const version=epoch,current=++ticket,owner=context().token,target=host;
    target.setAttribute('aria-busy','true');target.querySelectorAll('button,select,[type=checkbox]').forEach(n=>n.disabled=true);
    const active=()=>version===epoch&&current===ticket&&owner===context().token&&target===host;
    const queryFor=(states,extra={})=>{const query=new URLSearchParams({scope:context().user?.role==='platform_admin'?'global':'organization',search:options.search,sort:options.sort,limit,offset:0,...extra});if(options.organization_id)query.set('organization_id',options.organization_id);states.forEach(s=>query.append('states',s));fixedStates.forEach(s=>query.append('fixed_states',s));return query;};
    try{
      const metadata=await read(queryFor(options.states,{limit:1}));if(!active())return;
      if(revealGroups){const filtered=!!(options.search||options.organization_id||options.states.length);expanded=Object.fromEntries(stages.map(([key])=>[key,filtered?metadata.stage_counts[key]>0:key==='running']));revealGroups=false;}
      const fetched=await Promise.all(stages.filter(([key])=>expanded[key]&&!groups[key]?.loaded).map(async([key,,values])=>{
        const chosen=values.filter(s=>!options.states.length||options.states.includes(s));
        if(!chosen.length||!metadata.stage_counts[key])return [key,{items:[],loaded:true}];
        const count=metadata.stage_counts[key];let offset=groupOffsets[key];if(offset>=count)offset=Math.max(0,Math.ceil(count/limit)-1)*limit;
        const value=await read(queryFor(chosen,{offset}));return [key,{items:value.items,loaded:true,offset}];
      }));if(!active())return;
      for(const [key,value] of fetched){groups[key]=value;groupOffsets[key]=value.offset||0;}
      data={...metadata,items:stages.flatMap(([key])=>groups[key]?.items||[])};draw(focusSearch,caret,focusStage);
    }finally{if(active())target.setAttribute('aria-busy','false');}
  }
  function reset(){epoch++;ticket++;clearTimeout(timer);closeFilter();host=null;data=null;selected.clear();expanded={running:true,preparation:false,closed:false};groups={};groupOffsets={running:0,preparation:0,closed:0};revealGroups=true;}
  async function mount(target,initialState=''){reset();host=target;identity='hooklight_campaign_directory:'+JSON.stringify([context().user?.id||context().user?.email,context().user?.role,context().user?.organization_id,...fixedStates]);restore();if(initialState)options.states=({active:['running'],preparation:['draft','approved','scheduled'],closed:['completed','cancelled']})[initialState]||(Object.hasOwn(states,initialState)?[initialState]:[]);await load();}
  return {mount,reset};
}
