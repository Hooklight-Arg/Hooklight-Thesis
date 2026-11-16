/* Invitaciones de empresas (B2). Mismo componente en el operativo y en Partner.
   El operativo puede ver las de los partners con el filtro Origen, en solo lectura. */
function createCompanyInvitations({api, endpoint, escapeHtml:E, originFilter=false}) {
  let host, dialog, opener, version = 0, origin = 'own', offset = 0;
  const pageSize = 25;
  const date = new Intl.DateTimeFormat('es-AR', {dateStyle:'short',timeZone:'America/Argentina/Buenos_Aires'});
  const states = {
    draft:['Borrador','neutral'], created:['Sin enviar','neutral'], sent:['Enviada','accent'],
    expired:['Vencida','warning'], revoked:['Anulada','neutral'], form_received:['Formulario recibido','accent'],
    in_review:['En revisión','accent'], correction_requested:['Corrección pedida','warning'],
    rejected:['Rechazada','error'], company_created:['Empresa creada','success'],
  };
  const origins = [['own','Hooklight'],['partners','Partners'],['all','Todas']];
  const chip = status => { const [label, tone] = states[status] || ['Sin estado','neutral']; return '<span class="state-chip '+tone+'">'+E(label)+'</span>'; };
  const when = value => value ? E(date.format(new Date(value))) : '—';
  function reset() {
    version++;
    if (dialog?.open) dialog.close();
    dialog?.remove();
    host?.remove();
    host = dialog = opener = null;
  }
  function confirmStep({title, text, action, tone='primary'}) {
    return new Promise(resolve => {
      const box = document.createElement('dialog');
      box.className = 'company-invitation-dialog';
      box.setAttribute('aria-label', title);
      box.innerHTML = '<form method="dialog" class="stack-form"><h2></h2><p></p><div class="form-actions">'+
        '<button value="cancel" class="button quiet">Cancelar</button><button value="ok" class="button '+tone+'"></button></div></form>';
      box.querySelector('h2').textContent = title;
      box.querySelector('p').textContent = text;
      box.querySelector('[value=ok]').textContent = action;
      box.addEventListener('close', () => { resolve(box.returnValue === 'ok'); box.remove(); });
      document.body.append(box);
      box.showModal();
    });
  }
  function showLink(result, title, intro) {
    if (result?.url && typeof HooklightLinkModal !== 'undefined') {
      HooklightLinkModal.open({title, intro, url:result.url, expiresAt:result.expires_at, sentTo:result.sent_to, emailed:result.emailed});
    }
  }
  async function draw(at = offset) {
    const ticket = ++version, target = host;
    offset = at;
    const filter = originFilter ? '<label class="invitation-origin">Origen<select data-invite-origin>'+
      origins.map(([value,label]) => '<option value="'+value+'"'+(value===origin?' selected':'')+'>'+label+'</option>').join('')+'</select></label>' : '';
    target.innerHTML = '<div class="section-heading"><h2>Invitaciones</h2>'+filter+'</div><p role="status">Cargando…</p>';
    target.querySelector('[data-invite-origin]')?.addEventListener('change', event => { origin = event.target.value; draw(0); });
    try {
      const data = await api(endpoint+'?offset='+at+(originFilter ? '&origin='+origin : ''));
      if (ticket !== version || !target.isConnected) return;
      const partnerColumn = originFilter && origin !== 'own';
      const rows = data.items.map(row => {
        const readOnly = originFilter && row.portfolio_id;
        const actions = readOnly ? '<span class="help-copy">Solo lectura</span>' :
          (row.request_id && ['form_received','in_review','correction_requested'].includes(row.status) ?
            '<a class="button quiet compact" href="#/requests/'+E(row.request_id)+'">Revisar</a>' : '')+
          (row.can_resend ? '<button type="button" class="button quiet compact" data-invite-resend="'+E(row.id)+'">'+(row.status==='draft'?'Enviar':'Reenviar')+'</button>' : '')+
          (row.can_revoke ? '<button type="button" class="button quiet compact" data-invite-revoke="'+E(row.id)+'">Anular</button>' : '');
        return '<tr><th scope="row">'+E(row.company_name || 'Sin nombre')+'<small class="invitation-contact">'+E(row.contact_email)+'</small></th>'+
          (partnerColumn ? '<td>'+E(row.partner_name || 'Hooklight')+'</td>' : '')+
          '<td>'+when(row.sent_at)+'</td><td>'+(['created','sent','expired'].includes(row.status) ? when(row.expires_at) : '—')+'</td>'+
          '<td>'+chip(row.status)+'</td><td class="invitation-actions">'+actions+'</td></tr>';
      }).join('');
      target.innerHTML = '<div class="section-heading"><h2>Invitaciones</h2>'+filter+'</div>'+
        (rows ? '<div class="table-wrap org-table-wrap" tabindex="0" role="region" aria-label="Invitaciones">'+
          '<table class="org-table"><thead><tr><th scope="col">Empresa</th>'+(partnerColumn ? '<th scope="col">Partner</th>' : '')+
          '<th scope="col">Enviada</th><th scope="col">Vence</th><th scope="col">Estado</th><th scope="col"><span class="sr-only">Acciones</span></th></tr></thead><tbody>'+rows+'</tbody></table></div>'
          : '<p>'+(origin==='own' ? 'Todavía no enviaste invitaciones. Usá «Invitar empresa» para mandar el formulario.' : 'No hay invitaciones para mostrar.')+'</p>')+
        '<p class="invitation-message" role="status" aria-live="polite"></p>'+
        '<div class="org-pagination">'+(at ? '<button type="button" class="button quiet" data-invite-prev>Anterior</button>' : '')+
        (data.next_offset != null ? '<button type="button" class="button quiet" data-invite-next>Siguiente</button>' : '')+'</div>';
      const message = target.querySelector('.invitation-message');
      target.querySelector('[data-invite-origin]')?.addEventListener('change', event => { origin = event.target.value; draw(0); });
      target.querySelector('[data-invite-prev]')?.addEventListener('click',()=>draw(Math.max(0,at-pageSize)));
      target.querySelector('[data-invite-next]')?.addEventListener('click',()=>draw(data.next_offset));
      target.querySelectorAll('[data-invite-resend]').forEach(button => button.onclick = async () => {
        const first = button.textContent === 'Enviar';
        if (!first && !await confirmStep({title:'Reenviar invitación', action:'Reenviar',
          text:'Se envía un enlace nuevo por correo y el anterior deja de funcionar.'})) return;
        button.disabled = true; message.textContent = 'Enviando…';
        try {
          const result = await api(endpoint+'/'+encodeURIComponent(button.dataset.inviteResend)+'/resend', {method:'POST'});
          if (ticket !== version) return;
          message.textContent = result.emailed ? 'Invitación enviada.' : 'No se pudo enviar el correo: compartí el enlace a mano.';
          showLink(result, first ? 'Invitación enviada' : 'Invitación reenviada', 'Este es el enlace privado del formulario. Compartilo solo con el responsable de la empresa.');
          await draw(at);
        } catch (error) { if (ticket === version) { message.textContent = error.message; button.disabled = false; } }
      });
      target.querySelectorAll('[data-invite-revoke]').forEach(button => button.onclick = async () => {
        if (!await confirmStep({title:'Anular invitación', action:'Anular', tone:'danger',
          text:'El enlace deja de funcionar. Si la empresa todavía no envió el formulario, ya no va a poder hacerlo con esta invitación.'})) return;
        button.disabled = true; message.textContent = 'Anulando…';
        try {
          await api(endpoint+'/'+encodeURIComponent(button.dataset.inviteRevoke)+'/revoke', {method:'POST'});
          if (ticket === version) await draw(at);
        } catch (error) { if (ticket === version) { message.textContent = error.message; button.disabled = false; } }
      });
    } catch (error) {
      if (ticket !== version || !target.isConnected) return;
      target.querySelector('[role=status]').textContent = error.message;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'button secondary';
      retry.textContent = 'Reintentar';
      retry.onclick = () => draw(at);
      target.append(retry);
    }
  }
  function mount(directory) {
    reset();
    host = document.createElement('section');
    host.className = 'panel detail-panel company-invitations';
    directory.after(host);
    return draw(0);
  }
  function open(button) {
    if (!host?.isConnected || dialog?.open) return;
    opener = button;
    dialog = document.createElement('dialog');
    dialog.className = 'company-invitation-dialog';
    dialog.setAttribute('aria-label','Invitar empresa');
    dialog.innerHTML = '<form class="stack-form"><h2>Invitar empresa</h2>'+
      '<p>Le enviamos al responsable un correo con un enlace privado al formulario de autorización. El enlace vence a los 7 días y sirve una sola vez.</p>'+
      '<label>Nombre de la empresa<input name="company_name" maxlength="200" autocomplete="organization"></label>'+
      '<label>Correo del responsable<input type="email" name="contact_email" maxlength="254" required autocomplete="email"></label>'+
      '<label>Mensaje para la empresa (opcional)<textarea name="message" maxlength="2000" rows="3"></textarea></label>'+
      '<p role="status"></p><div class="form-actions">'+
      '<button type="button" class="button quiet" data-cancel-invitation>Cancelar</button>'+
      '<button type="submit" class="button primary">Enviar invitación</button></div></form>';
    const current = dialog, form = dialog.querySelector('form'), submit = form.querySelector('[type=submit]');
    current.addEventListener('cancel',event=>{if(submit.disabled)event.preventDefault();});
    current.addEventListener('close',()=>{
      current.remove();
      if (dialog === current) { dialog = null; opener?.focus(); }
    });
    form.querySelector('[data-cancel-invitation]').onclick = () => {if (!submit.disabled) current.close();};
    form.onsubmit = async event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      submit.disabled = true;
      const status = form.querySelector('[role=status]');
      status.textContent = 'Enviando…';
      try {
        const result = await api(endpoint,{method:'POST',body:JSON.stringify(Object.fromEntries(new FormData(form)))});
        if (dialog !== current) return;
        current.close();
        if (result?.url) showLink(result, 'Invitación enviada', 'Este es el enlace privado del formulario. Compartilo solo con el responsable de la empresa.');
        origin = 'own';
        await draw(0);
      } catch (error) {
        if (dialog === current) status.textContent = error.message;
      } finally { submit.disabled = false; }
    };
    document.body.append(dialog);
    current.showModal();
  }
  return {mount,open,reset};
}

/* Explicit filters and selection; no lifecycle command runs without a preview. */
function createOrganizationDirectory({api,context,escapeHtml,onError,onSuccess=()=>{},portfolio=null}) {
  const E=escapeHtml,defaults={search:'',country:'',province:'',department:'',locality:'',statuses:['current'],industries:[],provinces:[],campaign_states:[],needs_attention:false,sort:'name'};
  const states={draft:'Borrador',approved:'Aprobada',scheduled:'Programada',running:'En curso',completed:'Finalizada',cancelled:'Cancelada',none:'Sin campañas'};
  const orgStates={current:'Disponibles',archived:'Archivadas'};
  const stages=[['preparation','En preparación',['draft','approved','scheduled']],['running','En curso',['running']],['closed','Cerradas',['completed','cancelled']]];
  const actions={archive:'Archivar',restore:'Restaurar'};
  const pageSizes=[10,15,30,50],savedViews=new Map();
  let epoch=0,ticket=0,host=null,options={...defaults},limit=15,offset=0,data=null,selected=new Set(),excluded=new Set(),all=false,filterTimer=null,selectionMode=false,filtersOpen=false;
  let previewValue=null,pending=null,opener=null,dialog=null,identity='',previewTicket=0;
  let campaignDialog=null,campaignOpener=null,campaignTicket=0;
  let columnPopover=null,columnOpener=null,pointerToggle=null;
  const filterIcon='<svg aria-hidden="true" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5h18l-7 8v6l-4 2v-8z"/></svg>';
  const calendarIcon='<svg aria-hidden="true" viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18"/></svg>';
  const columnFilters={industries:{label:'Sector',choices:()=>data.industries.map(value=>[value,value])},statuses:{label:'Estado',choices:()=>Object.entries(orgStates)},campaign_states:{label:'Campañas',choices:()=>Object.entries(states)}};
  const orderChoices={organization:[['name','Nombre A–Z','A↓Z'],['name_desc','Nombre Z–A','Z↓A'],['newest','Más recientes','↓'],['oldest','Más antiguas','↑'],['recipients_asc','Destinatarios cargados · menor a mayor','↑'],['recipients_desc','Destinatarios cargados · mayor a menor','↓']],campaign:[['campaigns_desc','Mayor cantidad','↓'],['campaigns_asc','Menor cantidad','↑']]};
  if(portfolio)orderChoices.organization=orderChoices.organization.filter(([key])=>!key.startsWith('recipients_'));
  function saveView(){
    if(!identity)return;
    const view={version:3,options,limit,offset};savedViews.set(identity,JSON.stringify(view));
    try{sessionStorage.setItem(identity,JSON.stringify(view));}catch(_){}
  }
  function restoreView(){
    options={...defaults};limit=15;offset=0;
    let stored=savedViews.get(identity)||'null';
    try{stored=sessionStorage.getItem(identity)||stored;}catch(_){}
    try{
      const value=JSON.parse(stored);
      if(![1,2,3].includes(value?.version)||!value.options||typeof value.options!=='object')return;
      const source={...value.options},allowed={statuses:Object.keys(orgStates),campaign_states:Object.keys(states)};
      if(Array.isArray(source.statuses))source.statuses=[...new Set(source.statuses.map(value=>value==='trash'?'archived':value))];
      for(const key of ['statuses','campaign_states','industries','provinces']){
        const maximum=allowed[key]?.length||100,items=source[key];
        if(Array.isArray(items)&&items.length<=maximum&&items.every(item=>typeof item==='string'&&item.length<=240&&(!allowed[key]||allowed[key].includes(item))))options[key]=[...new Set(items)];
      }
      // Upgrade the old implicit all-states view; preserve explicit archived filters.
      if(value.version<3&&!options.statuses.length)options.statuses=['current'];
      if(typeof source.search==='string'&&source.search.length<=160)options.search=source.search;
      for(const key of ['country','province','department','locality'])if(typeof source[key]==='string'&&source[key].length<=240)options[key]=source[key];
      if(!options.province&&options.provinces.length===1)options.province=options.provinces[0];
      options.provinces=[];
      const savedSort={employees_asc:'recipients_asc',employees_desc:'recipients_desc'}[source.sort]||source.sort;
      if(Object.values(orderChoices).flat().some(([key])=>key===savedSort))options.sort=savedSort;
      if(typeof source.needs_attention==='boolean')options.needs_attention=source.needs_attention;
      if(pageSizes.includes(value.limit))limit=value.limit;
      if(Number.isInteger(value.offset)&&value.offset>=0&&value.offset<=100000)offset=Math.floor(value.offset/limit)*limit;
    }catch(_){}
  }
  const changed=key=>JSON.stringify(options[key])!==JSON.stringify(defaults[key]);
  const checkedValues=(root,name)=>Array.from(root.querySelectorAll('input[name="'+name+'"]:checked'),input=>input.value);
  function checks(key,choices,values){return choices.map(([value,label])=>`<label class="org-filter-choice"><input type="checkbox" name="${key}" value="${E(value)}" ${values.includes(value)?'checked':''}><span>${E(label)}</span></label>`).join('');}
  function closeColumnFilter(){if(columnPopover?.matches(':popover-open'))columnPopover.hidePopover();columnOpener?.setAttribute('aria-expanded','false');}
  function positionColumnFilter(){
    if(!columnPopover?.matches(':popover-open')||!columnOpener?.isConnected)return;
    const rect=columnOpener.getBoundingClientRect(),bounds=columnPopover.getBoundingClientRect();
    columnPopover.style.left=Math.max(8,Math.min(rect.left,innerWidth-bounds.width-8))+'px';
    columnPopover.style.top=(rect.bottom+bounds.height+8<=innerHeight?rect.bottom+6:Math.max(8,rect.top-bounds.height-6))+'px';
  }
  function reloadOptions(next,focusSelector=null){
    if(Array.isArray(next.statuses)&&!next.statuses.length)next={...next,statuses:['current']};
    clearTimeout(filterTimer);ticket++;options={...options,search:host?.querySelector('[name=search]')?.value??options.search,...next};offset=0;clearSelection();closeColumnFilter();
    const version=epoch,owner=context().token;
    load().then(()=>{if(version===epoch&&owner===context().token&&focusSelector)host?.querySelector(focusSelector)?.focus({preventScroll:true});}).catch(showError);
  }
  function openColumnFilter(button){
    const closing=columnOpener===button&&(columnPopover?.matches(':popover-open')||(pointerToggle?.button===button&&pointerToggle.open));pointerToggle=null;if(closing){closeColumnFilter();return;}
    closeColumnFilter();
    if(!columnPopover){columnPopover=document.createElement('div');columnPopover.id='organization-column-filter';columnPopover.className='org-column-popover';columnPopover.setAttribute('popover','auto');columnPopover.setAttribute('role','dialog');document.body.append(columnPopover);new ResizeObserver(positionColumnFilter).observe(columnPopover);document.addEventListener('pointerdown',event=>{const opener=event.target.closest('[data-column-filter],[data-sort-menu]');pointerToggle=opener?{button:opener,open:columnPopover.matches(':popover-open')}:null;},true);columnPopover.addEventListener('beforetoggle',event=>{if(event.newState==='closed')columnOpener?.setAttribute('aria-expanded','false');});window.addEventListener('resize',positionColumnFilter);window.addEventListener('scroll',positionColumnFilter,{passive:true});}
    columnOpener=button;
    const sortKind=button.dataset.sortMenu,key=button.dataset.columnFilter,config=columnFilters[key];
    columnPopover.classList.toggle('is-campaign-filter',key==='campaign_states');
    if(sortKind){
      columnPopover.setAttribute('aria-label','Ordenar '+(sortKind==='organization'?'organizaciones':'por cantidad de campañas'));
      columnPopover.innerHTML=`<fieldset><legend>Ordenar ${sortKind==='organization'?'organizaciones':'campañas'}</legend>${orderChoices[sortKind].map(([value,label,symbol])=>`<label class="org-filter-choice"><input type="radio" name="sort" value="${value}" ${options.sort===value?'checked':''}><span class="org-sort-option-symbol" aria-hidden="true">${['newest','oldest'].includes(value)?calendarIcon:''}${symbol}</span><span>${label}</span></label>`).join('')}</fieldset>`;
      columnPopover.querySelectorAll('[name=sort]').forEach(input=>input.onchange=()=>reloadOptions({sort:input.value},'[data-sort-menu="'+sortKind+'"]'));
    }else{
      columnPopover.setAttribute('aria-label','Filtrar '+config.label);
      const choices=key==='campaign_states'?`<p class="org-filter-help">Organizaciones con al menos una campaña en cualquiera de los estados elegidos.</p>${stages.map(([stage,label,values])=>values.length===1?`<fieldset class="org-stage-group"><legend>${checks(key,[[values[0],label]],options[key])}</legend></fieldset>`:`<details class="org-stage-collapse"><summary>${label}<span>${options[key].filter(value=>values.includes(value)).length}/${values.length}</span></summary><fieldset class="org-stage-group"><legend class="sr-only">${label}</legend><label class="org-filter-choice"><input type="checkbox" data-stage="${stage}"><span>Toda la etapa</span></label><div>${checks(key,values.map(value=>[value,states[value]]),options[key])}</div></fieldset></details>`).join('')}<div class="org-filter-none">${checks(key,[['none','Sin campañas']],options[key])}</div>`:`<details class="org-stage-collapse"><summary>${config.label}<span>${options[key].length||'Todos'}</span></summary><fieldset class="org-stage-group"><legend class="sr-only">${config.label}</legend>${checks(key,config.choices(),options[key])}</fieldset></details>`;
      columnPopover.innerHTML=`<form>${choices}<p class="org-filter-help">${key==='statuses'?'Sin opciones marcadas: Disponibles.':'Sin opciones marcadas: todos.'}</p><div class="org-popover-actions"><button type="submit" class="button primary">Aplicar filtros</button><button type="button" class="text-button" data-clear-column>Limpiar este filtro</button></div></form>`;
      const updateGroups=()=>{const chosen=checkedValues(columnPopover,key);for(const [stage,,values] of stages){const input=columnPopover.querySelector('[data-stage="'+stage+'"]');if(input){input.checked=values.every(value=>chosen.includes(value));input.indeterminate=!input.checked&&values.some(value=>chosen.includes(value));}}};
      columnPopover.querySelectorAll('[data-stage]').forEach(input=>input.onchange=()=>{const values=stages.find(([stage])=>stage===input.dataset.stage)[2];columnPopover.querySelectorAll('[name=campaign_states]').forEach(child=>{if(values.includes(child.value))child.checked=input.checked;});updateGroups();});
      columnPopover.querySelectorAll('[name=campaign_states]').forEach(input=>input.onchange=updateGroups);updateGroups();
      columnPopover.querySelector('form').onsubmit=event=>{event.preventDefault();reloadOptions({[key]:checkedValues(columnPopover,key)},'[data-column-filter="'+key+'"]');};
      columnPopover.querySelector('[data-clear-column]').onclick=()=>reloadOptions({[key]:[...defaults[key]]},'[data-column-filter="'+key+'"]');
    }
    columnPopover.showPopover();button.setAttribute('aria-expanded','true');positionColumnFilter();
    columnPopover.querySelector('input,button')?.focus({preventScroll:true});
  }
  function columnHeading(key,iconOnly=false){const config=columnFilters[key],active=changed(key);return `<button type="button" class="org-column-filter ${active?'is-filtered':''}" data-column-filter="${key}" aria-label="Filtrar ${config.label}${active?', filtro activo':''}" aria-expanded="false" aria-haspopup="dialog" aria-controls="organization-column-filter">${iconOnly?'':`<span>${config.label}</span>`}${filterIcon}</button>`;}
  function sortHeading(kind){const choice=orderChoices[kind].find(([value])=>value===options.sort),isDate=choice&&['newest','oldest'].includes(choice[0]);return `<button type="button" class="org-column-sort ${choice?'is-sorted':''}" data-sort-menu="${kind}" aria-label="Ordenar ${kind==='organization'?'organizaciones':'campañas'}${choice?': '+choice[1]:''}" aria-expanded="false" aria-haspopup="dialog" aria-controls="organization-column-filter"><span aria-hidden="true">${isDate?calendarIcon:''}${choice?choice[2]:kind==='organization'?'A↕Z':'↕'}</span></button>`;}
  function sortDirection(kind){return orderChoices[kind].some(([value])=>value===options.sort)?(['name','oldest','campaigns_asc','recipients_asc'].includes(options.sort)?'ascending':'descending'):'none';}
  function ensureDialog(){
    if(dialog)return;
    dialog=document.createElement('dialog');dialog.id='organization-bulk-dialog';dialog.className='organization-bulk-dialog';dialog.setAttribute('aria-labelledby','organization-bulk-title');
    document.body.append(dialog);
    dialog.addEventListener('close',()=>{previewTicket++;previewValue=null;opener?.focus({preventScroll:true});});
    dialog.addEventListener('cancel',e=>{if(pending)e.preventDefault();});
  }
  function reset(){saveView();epoch++;ticket++;previewTicket++;campaignTicket++;if(campaignDialog?.open)campaignDialog.close();clearTimeout(filterTimer);closeColumnFilter();host=null;clearSelection();selectionMode=false;filtersOpen=false;data=null;pending=null;previewValue=null;if(dialog?.open)dialog.close();}
  const count=()=>all?Math.max(0,(data?.matched_total||0)-excluded.size):selected.size;
  const isSelected=id=>all?!excluded.has(id):selected.has(id);
  function clearSelection(){all=false;selected.clear();excluded.clear();}
  const caption=r=>portfolio ? r.status_label : (r.archived?'Archivada':'Disponible');
  const link=r=>portfolio ? '#/clients/'+encodeURIComponent(r.id) : '#/organizations/'+encodeURIComponent(r.id);
  function avatar(r){
    const initials=String(r.name||'').trim().split(/\s+/).slice(0,2).map(word=>Array.from(word)[0]||'').join('').toLocaleUpperCase('es-AR');
    const valid=typeof r.logo_data_url==='string'&&r.logo_data_url.length<=96000&&/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(r.logo_data_url);
    const colors=['#286b52','#7842a9','#a94129','#9b6b1d','#2a637f','#624b94'];
    const color=colors[Array.from(String(r.id||r.name||'')).reduce((sum,char)=>sum+char.codePointAt(0),0)%colors.length];
    return `<span class="organization-avatar" style="--org-avatar-color:${color}" aria-hidden="true"><span>${E(initials||'O')}</span>${valid?`<img src="${E(r.logo_data_url)}" alt="" loading="lazy" decoding="async">`:''}</span>`;
  }
  function locationControls(){
    const keys=['country','province','department','locality'],labels=['País','Provincia','Departamento','Localidad'];
    return keys.map((key,index)=>{
      const places=(data.locations||[]).filter(site=>keys.slice(0,index).every(parent=>!options[parent]||site[parent]===options[parent]));
      const choices=[...new Set(places.map(site=>site[key]).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'es'));
      if(options[key]&&!choices.includes(options[key]))choices.push(options[key]);
      return `<label>${labels[index]}<select name="${key}" ${index>0&&!options[keys[index-1]]?'disabled':''}><option value="">${index===0?'Todos los países':index===1?'Todas las provincias':index===2?'Todos los departamentos':'Todas las localidades'}</option>${choices.map(value=>`<option value="${E(value)}" ${options[key]===value?'selected':''}>${E(value)}</option>`).join('')}</select></label>`;
    }).join('');
  }
  function filters(){
    const definitions=[['industries','Sector',{}],['campaign_states','Campañas',states],['statuses','Estado',orgStates]];
    const active=definitions.filter(([key])=>changed(key)),geo=['country','province','department','locality'].filter(changed),anyChange=Object.keys(defaults).some(changed);
    return `<form class="org-filters" aria-label="Filtros de organizaciones"><div class="org-filter-main"><label class="org-name-search">Buscar ${portfolio?'empresa':'organización'}<input name="search" type="search" autocomplete="off" maxlength="160" value="${E(options.search)}" placeholder="${portfolio?'Nombre de la empresa':'Nombre de la organización'}"></label>${data.can_view_pending!==false?`<label class="org-pending-toggle"><input name="needs_attention" type="checkbox" ${options.needs_attention?'checked':''}><span>Ver pendientes</span></label>`:''}<button ${portfolio?'hidden':''} class="button secondary" type="button" data-filter-toggle aria-expanded="${filtersOpen}" aria-controls="organization-filter-options">${filterIcon}Ubicación${geo.length?`<span class="org-filter-count">${geo.length}</span>`:''}</button><label>Ordenar por<select name="sort">${Object.values(orderChoices).flat().map(([value,label])=>`<option value="${value}" ${options.sort===value?'selected':''}>${label}</option>`).join('')}</select></label><button class="text-button org-clear-filters" type="button" data-clear-filters ${anyChange?'':'hidden'}>Limpiar todo</button></div><div id="organization-filter-options" class="org-geography" ${filtersOpen?'':'hidden'}>${locationControls()}</div>${active.length?`<div class="org-filter-chips" aria-label="Filtros activos">${active.map(([key,label,names])=>`<button type="button" data-remove-filter="${key}">${label}: ${E(options[key].map(value=>names[value]||value).join(', '))} ×</button>`).join('')}</div>`:''}</form>`;
  }
  function selectionBar(){
    if(!data.can_manage||!selectionMode)return '';
    const amount=count(),pageAll=data.items.length>0&&data.items.every(r=>isSelected(r.id));
    return `<div class="org-selection"><label class="org-check"><input type="checkbox" data-select-page ${pageAll?'checked':''} ${!data.items.length?'disabled':''}> Seleccionar esta página</label><span data-selection-count>${amount} seleccionadas</span><button class="text-button" type="button" data-select-all ${!data.matched_total?'disabled':''}>Seleccionar los ${data.matched_total} resultados</button><button class="text-button" type="button" data-select-none ${!amount?'disabled':''}>Deseleccionar todo</button><div class="org-bulk-actions">${Object.entries(actions).map(([key,name])=>`<button class="button secondary" type="button" data-bulk="${key}" ${!amount?'disabled':''}>${name}</button>`).join('')}</div></div>`;
  }
  function campaignCell(r){
    const parts=[[r.running_campaigns,'running','en curso'],[r.preparation_campaigns,'preparation','en prep.'],[r.completed_campaigns,'completed',r.completed_campaigns===1?'finalizada':'finalizadas'],[r.cancelled_campaigns,'cancelled',r.cancelled_campaigns===1?'cancelada':'canceladas']].filter(([count])=>count>0);
    return `<strong class="${r.campaigns?'':'is-zero'}">${r.campaigns}</strong>${parts.length?`<small class="org-campaign-breakdown">${parts.map(([count,tone,label])=>`<button type="button" class="org-stage-count ${tone}" data-campaign-stage="${tone}" data-campaign-organization="${E(r.id)}" aria-label="Ver ${count} ${label} de ${E(r.name)}" ${r.deleted_at?'disabled title="Restaurá la organización para abrir sus campañas"':''}>${count} ${label}</button>`).join('<span class="org-stage-separator" aria-hidden="true">·</span>')}</small>`:''}`;
  }
  function creationDate(r){const date=r.created_at?new Date(r.created_at):null;return date&&Number.isFinite(date.getTime())?`<small class="org-created">Creada el <time datetime="${E(r.created_at)}">${E(date.toLocaleDateString('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}))}</time>${r.province?` · ${E(r.province)}`:''}</small>`:'';}
  function table(){
    const selecting=data.can_manage&&selectionMode,hasActions=data.can_manage&&data.items.some(r=>r.archived);
    return `<p class="org-table-hint">Deslizá para ver todas las columnas →</p><div class="org-table-wrap" role="region" aria-label="Organizaciones" tabindex="0"><table class="org-table ${selecting?'is-selecting':''} ${hasActions?'has-actions':''}"><caption class="sr-only">Organizaciones y sus campañas</caption>
      <colgroup>${selecting?'<col class="org-col-select">':''}<col class="org-col-identity"><col class="org-col-sector"><col class="org-col-campaigns"><col class="org-col-state">${hasActions?'<col class="org-col-actions">':''}<col class="org-col-open"></colgroup>
      <thead><tr>${selecting?'<th scope="col" class="org-select-column"><span class="sr-only">Selección</span></th>':''}<th scope="col" class="org-table-identity-heading" aria-sort="${options.sort.startsWith('recipients_')?'none':sortDirection('organization')}"><span class="org-column-heading">${portfolio?'Empresa':'Organización'} ${sortHeading('organization')}</span></th><th scope="col">${columnHeading('industries')}</th><th scope="col" class="org-table-number" aria-sort="${sortDirection('campaign')}"><span class="org-column-heading">Campañas ${columnHeading('campaign_states',true)} ${sortHeading('campaign')}</span></th><th scope="col" class="org-table-state">${portfolio?'Estado':columnHeading('statuses')}</th>${hasActions?'<th scope="col">Acciones</th>':''}<th scope="col" class="org-table-open"><span class="sr-only">Abrir</span></th></tr></thead>
      <tbody>${data.items.map(r=>`<tr class="organization-row resource-row ${isSelected(r.id)?'selected':''} ${r.archived?'is-inactive':''}">
        ${selecting?`<td class="org-select-column"><input type="checkbox" data-org-id="${E(r.id)}" ${isSelected(r.id)?'checked':''} aria-label="Seleccionar ${E(r.name)}"></td>`:''}
        <th scope="row" class="org-table-identity"><a class="org-table-link" href="${link(r)}" ${selecting?`role="button" aria-pressed="${isSelected(r.id)}" aria-label="Seleccionar ${E(r.name)}"`:''}>${avatar(r)}<span class="org-table-name"><strong>${E(r.name)}</strong>${creationDate(r)}</span></a></th>
        <td class="org-table-sector">${E(r.industry||'Sin sector informado')}</td>
        <td class="org-table-number org-campaign-cell">${campaignCell(r)}</td>
        <td class="org-table-state"><span class="org-status state-chip ${r.archived?'archived neutral':'success'}">${caption(r)}</span></td>
        ${hasActions?`<td class="org-row-actions">${r.archived?`<button type="button" class="button org-restore" data-quick-restore="${E(r.id)}">Restaurar</button>`:''}</td>`:''}<td class="org-table-open"><a class="org-open-link" href="${link(r)}" aria-label="Abrir organización ${E(r.name)}"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m9 5 7 7-7 7"/></svg></a></td>
      </tr>`).join('')||`<tr><td colspan="${6+Number(selecting)+Number(hasActions)}" class="organization-empty">No hay organizaciones con estos filtros. Probá otra búsqueda o usá Limpiar todo.</td></tr>`}</tbody></table></div>`;
  }
  function draw(focusName=null,caret=null,preserveScroll=false){
    if(!host?.isConnected)return;
    closeColumnFilter();
    const oldWrap=host.querySelector('.org-table-wrap'),scroll=preserveScroll&&oldWrap?{top:oldWrap.scrollTop,left:oldWrap.scrollLeft,x:scrollX,y:scrollY}:null;
    const shown=data.items.length,first=shown?offset+1:0,last=offset+shown;
    host.innerHTML=`${filters()}<div class="org-directory-summary"><strong role="status">${data.matched_total} ${data.matched_total===1?'resultado':'resultados'}</strong>${data.can_manage?`<button class="button secondary" type="button" data-selection-mode aria-pressed="${selectionMode}">Seleccionar</button>`:''}</div>${selectionBar()}${table()}<div class="org-pagination"><p>Mostrando ${first}–${last} de ${data.matched_total} resultados</p><label>Por página<select data-page-size>${pageSizes.map(n=>`<option ${n===limit?'selected':''}>${n}</option>`).join('')}</select></label><span>Página ${Math.floor(offset/limit)+1} de ${Math.max(1,Math.ceil(data.matched_total/limit))}</span><button class="button quiet" type="button" data-previous ${offset===0?'disabled':''}>Anterior</button><button class="button quiet" type="button" data-next ${offset+shown>=data.matched_total?'disabled':''}>Siguiente</button></div>`;
    host.querySelector('[data-selection-mode]')?.addEventListener('click',()=>{selectionMode=!selectionMode;clearSelection();draw(null,null,true);host.querySelector('[data-selection-mode]').focus({preventScroll:true});});
    host.querySelectorAll('[data-column-filter]').forEach(button=>button.onclick=()=>openColumnFilter(button));
    host.querySelector('.org-table-wrap').onscroll=positionColumnFilter;
    const form=host.querySelector('.org-filters');
    host.querySelector('[data-filter-toggle]').onclick=event=>{filtersOpen=!filtersOpen;host.querySelector('#organization-filter-options').hidden=!filtersOpen;event.currentTarget.setAttribute('aria-expanded',String(filtersOpen));};
    host.querySelectorAll('[data-sort-menu]').forEach(button=>button.onclick=()=>openColumnFilter(button));
    host.querySelectorAll('[data-remove-filter]').forEach(button=>button.onclick=()=>reloadOptions({[button.dataset.removeFilter]:defaults[button.dataset.removeFilter]},'[name=search]'));
    form.onsubmit=event=>{event.preventDefault();changeFilters();};
    form.onchange=event=>{
      const {name,value}=event.target;
      if(name==='needs_attention'){reloadOptions({needs_attention:event.target.checked,search:form.elements.search.value},'[name=needs_attention]');return;}
      const keys=['country','province','department','locality'],index=keys.indexOf(name);
      if(index>=0){const next={search:form.elements.search.value,[name]:value,provinces:[]};for(const child of keys.slice(index+1))next[child]='';reloadOptions(next,'[name="'+name+'"]');}
      else if(name==='sort')reloadOptions({sort:value},'[name=sort]');
    };
    form.elements.search.oninput=()=>{clearTimeout(filterTimer);ticket++;clearSelection();host.querySelectorAll('[data-selection-mode],[data-bulk],[data-select-page],[data-select-all],[data-select-none],[data-org-id],[data-page-size],[data-next],[data-previous]').forEach(button=>button.disabled=true);host.querySelector('[data-selection-count]')?.replaceChildren(document.createTextNode('0 seleccionadas'));filterTimer=setTimeout(changeFilters,300);};
    function changeFilters(){clearTimeout(filterTimer);const caret=form.elements.search.selectionStart;options={...options,search:form.elements.search.value};offset=0;clearSelection();load('search',caret).catch(showError);}
    host.querySelector('[data-clear-filters]').onclick=()=>reloadOptions({...defaults},'[name=search]');
    host.querySelector('[data-page-size]').onchange=e=>{limit=Number(e.target.value);offset=0;load().catch(showError);};
    host.querySelector('[data-previous]').onclick=()=>{offset=Math.max(0,offset-limit);load().catch(showError);};
    host.querySelector('[data-next]').onclick=()=>{offset+=limit;load().catch(showError);};
    host.querySelector('[data-select-page]')?.addEventListener('change',e=>{for(const r of data.items){if(all)e.target.checked?excluded.delete(r.id):excluded.add(r.id);else e.target.checked?selected.add(r.id):selected.delete(r.id);}draw(null,null,true);host.querySelector('[data-select-page]').focus({preventScroll:true});});
    const pageCheck=host.querySelector('[data-select-page]');if(pageCheck)pageCheck.indeterminate=data.items.some(r=>isSelected(r.id))&&!data.items.every(r=>isSelected(r.id));
    host.querySelector('[data-select-all]')?.addEventListener('click',()=>{all=true;selected.clear();excluded.clear();draw(null,null,true);});
    host.querySelector('[data-select-none]')?.addEventListener('click',()=>{clearSelection();draw(null,null,true);});
    host.querySelectorAll('[data-org-id]').forEach(input=>input.onchange=()=>{const id=input.dataset.orgId;if(all)input.checked?excluded.delete(id):excluded.add(id);else input.checked?selected.add(id):selected.delete(id);draw(null,null,true);host.querySelector('[data-org-id="'+id+'"]').focus({preventScroll:true});});
    host.querySelectorAll('.organization-row').forEach(row=>row.onclick=event=>{
      if(event.target.closest('a,button,input,label'))return;
      if(selectionMode)row.querySelector('[data-org-id]')?.click();else row.querySelector('a').click();
    });
    if(selectionMode)host.querySelectorAll('.org-table-link').forEach(anchor=>{
      anchor.onclick=event=>{event.preventDefault();anchor.closest('.organization-row').querySelector('[data-org-id]')?.click();};
      anchor.onkeydown=event=>{if(event.key===' '){event.preventDefault();anchor.click();}};
    });
    host.querySelectorAll('[data-campaign-stage]').forEach(button=>button.onclick=()=>openCampaigns(button));
    host.querySelectorAll('[data-quick-restore]').forEach(button=>button.onclick=()=>openPreview('restore',button,{mode:'ids',ids:[button.dataset.quickRestore]}).catch(showError));
    if(scroll){const wrap=host.querySelector('.org-table-wrap');wrap.scrollTop=scroll.top;wrap.scrollLeft=scroll.left;window.scrollTo(scroll.x,scroll.y);}
    host.querySelectorAll('[data-bulk]').forEach(button=>button.onclick=()=>openPreview(button.dataset.bulk,button).catch(showError));
    if(focusName){const input=form.elements[focusName];input?.focus({preventScroll:true});if(caret!==null&&input?.type==='search')input.setSelectionRange(caret,caret);}
  }
  function showError(error){if(error.name==='AbortError'||!host?.isConnected)return;onError(error);host.querySelectorAll('[data-bulk]').forEach(b=>b.disabled=true);}
  async function load(focusName=null,caret=null){
    saveView();const version=epoch,current=++ticket,owner=context().token,target=host;
    target.setAttribute('aria-busy','true');
    target.querySelectorAll('[data-selection-mode],[data-bulk],[data-select-page],[data-select-all],[data-select-none],[data-org-id],[data-page-size],[data-next],[data-previous]').forEach(n=>n.disabled=true);
    try{const query=new URLSearchParams({status:options.statuses.length?'all':'current',limit,offset});for(const [key,value] of Object.entries(options)){if(Array.isArray(value))value.forEach(item=>query.append(key,item));else query.set(key,value);}const response=await (portfolio?portfolio(query):api('/v1/operator/organization-directory?'+query));if(version!==epoch||current!==ticket||owner!==context().token||host!==target)return;data=response;if(offset>=data.matched_total&&offset>0){offset=Math.max(0,Math.ceil(data.matched_total/limit)-1)*limit;return load(focusName,caret);}draw(focusName,caret);}
    finally{if(version===epoch&&current===ticket&&host===target)target.setAttribute('aria-busy','false');}
  }
  function openCampaigns(button){
    if(portfolio){location.hash='#/clients/'+encodeURIComponent(button.dataset.campaignOrganization)+'/campaigns';return;}
    closeColumnFilter();
    const organization=data.items.find(row=>row.id===button.dataset.campaignOrganization),stage=button.dataset.campaignStage;
    if(!organization)return;
    if(!campaignDialog){campaignDialog=document.createElement('dialog');campaignDialog.className='org-campaign-dialog';campaignDialog.setAttribute('aria-labelledby','org-campaign-dialog-title');document.body.append(campaignDialog);campaignDialog.addEventListener('close',()=>{campaignTicket++;campaignOpener?.focus({preventScroll:true});});}
    campaignOpener=button;const current=++campaignTicket,version=epoch,owner=context().token;
    let rows=[],offset=0,total=0,more=false;
    const active=()=>current===campaignTicket&&version===epoch&&owner===context().token&&campaignDialog.open;
    const label={preparation:'En preparación',running:'En curso',completed:'Finalizadas',cancelled:'Canceladas'}[stage];
    const head=()=>`<header><div><h2 id="org-campaign-dialog-title">${label}</h2><p>${E(organization.name)}</p></div><button type="button" class="org-dialog-close" aria-label="Cerrar campañas">×</button></header>`;
    function render(message=''){
      const top=campaignDialog.scrollTop;
      campaignDialog.innerHTML=head()+`<p class="org-campaign-count" role="status">${message||`${total} ${total===1?'campaña':'campañas'}`}</p><div class="org-campaign-list">${rows.map(row=>`<a href="#/campaigns/${encodeURIComponent(row.id)}"><span><strong>${E(window.HooklightNavigation?.human({kind:'campaign',...row})||row.name)}</strong><small>${E(states[row.state]||row.state)}</small></span><span aria-hidden="true">›</span></a>`).join('')}</div>${!message&&!rows.length?'<p class="org-filter-help">No hay campañas en esta etapa.</p>':''}${more?'<button type="button" class="button secondary" data-more-campaigns>Ver más</button>':''}`;
      campaignDialog.querySelector('.org-dialog-close').onclick=()=>campaignDialog.close();
      campaignDialog.querySelectorAll('a').forEach(anchor=>anchor.onclick=()=>campaignDialog.close());
      campaignDialog.querySelector('[data-more-campaigns]')?.addEventListener('click',loadPage);
      campaignDialog.scrollTop=top;
    }
    async function loadPage(){
      campaignDialog.querySelector('[data-more-campaigns]')?.setAttribute('disabled','');
      try{
        const result=await api('/v1/operator/organization-directory/'+encodeURIComponent(organization.id)+'/campaigns?'+new URLSearchParams({stage,limit:20,offset}));
        if(!active())return;
        rows.push(...result.items);offset+=result.items.length;total=result.total;more=result.has_more;render();
      }catch(error){if(!active()||error.name==='AbortError')return;render('No se pudieron cargar las campañas.');const retry=document.createElement('button');retry.type='button';retry.className='button secondary';retry.textContent='Reintentar';retry.onclick=()=>{retry.remove();loadPage();};campaignDialog.append(retry);}
    }
    render('Cargando campañas…');campaignDialog.showModal();campaignDialog.querySelector('.org-dialog-close').focus({preventScroll:true});loadPage();
  }
  async function openPreview(action,button,explicitSelection=null){
    clearTimeout(filterTimer);ensureDialog();opener=button;const version=epoch,owner=context().token,current=++previewTicket;
    const selection=explicitSelection||(all?{mode:'all',filters:{status:'all',...options},excluded_ids:[...excluded]}:{mode:'ids',ids:[...selected]});
    const result=await api('/v1/operator/organization-directory/preview',{method:'POST',body:JSON.stringify({action,selection})});
    if(version!==epoch||owner!==context().token||current!==previewTicket)return;
    previewValue=result;pending=null;
    dialog.innerHTML=`<h2 id="organization-bulk-title">${actions[action]} · ${result.count} organizaciones</h2><p>${action==='archive'?'Quedarán en solo lectura. Conservan sus campañas e historial y se pueden restaurar.':'Volverán a estar disponibles en el directorio.'}</p><ul class="org-preview-list">${result.items.map(r=>`<li><strong>${E(r.name)}</strong>${r.blockers.map(b=>`<p class="org-blocker">${E(b)}</p>`).join('')}</li>`).join('')}</ul>${!result.can_execute?'<p class="org-blocker">No se aplicó ningún cambio. Ajustá la selección para resolver estos bloqueos.</p>':'<label class="org-reason">Motivo<textarea data-reason required minlength="10" maxlength="1000" rows="3"></textarea></label><label class="org-check"><input data-confirm type="checkbox">Confirmo esta acción sobre las organizaciones listadas.</label>'}<p data-bulk-message role="status"></p><div class="org-dialog-actions"><button class="button quiet" type="button" data-close>Volver</button>${result.can_execute?`<button class="button ${action==='restore'?'approve':'primary'}" type="button" data-execute>${actions[action]}</button>`:''}</div>`;
    dialog.querySelector('[data-close]').onclick=()=>dialog.close();
    dialog.querySelector('[data-execute]')?.addEventListener('click',confirm);
    if(!dialog.open)dialog.showModal();
  }
  async function confirm(){
    const message=dialog.querySelector('[data-bulk-message]'),button=dialog.querySelector('[data-execute]'),close=dialog.querySelector('[data-close]');
    if(!pending){const reason=dialog.querySelector('[data-reason]');if(!reason.reportValidity()||!dialog.querySelector('[data-confirm]').checked){message.textContent='Escribí un motivo y confirmá la selección.';return;}pending={preview_token:previewValue.preview_token,idempotency_key:crypto.randomUUID(),reason:reason.value,confirmation:'CONFIRMAR'};}
    const version=epoch,owner=context().token;button.disabled=true;close.disabled=true;dialog.querySelector('[data-reason]').disabled=true;dialog.querySelector('[data-confirm]').disabled=true;message.textContent='Aplicando la acción…';
    try{const result=await api('/v1/operator/organization-directory/execute',{method:'POST',body:JSON.stringify(pending)});if(version!==epoch||owner!==context().token)return;pending=null;dialog.close();clearSelection();await load();onSuccess(`${result.count} organizaciones actualizadas.`);}
    catch(error){if(version!==epoch||owner!==context().token||error.name==='AbortError')return;message.textContent=error.message;if(error.status&&error.status<500&&![408,429].includes(error.status)){pending=null;button.hidden=true;message.textContent+=' Cerrá esta vista y revisá una nueva selección.';}else{button.textContent='Reintentar confirmación';message.textContent+=' El reintento conserva la misma operación.';}}
    finally{if(version===epoch){button.disabled=false;close.disabled=false;}}
  }
  async function mount(target){const user=context().user,who=(portfolio?'hooklight_partner_directory:v1:':'hooklight_org_directory:v1:')+JSON.stringify([user.id||user.email,user.role,user.organization_id||null]);if(identity!==who){saveView();identity=who;restoreView();}host=target;host.innerHTML='<p>Cargando organizaciones…</p>';await load();}
  function information(target,organization){
    const panel=document.createElement('details');panel.className='organization-info auxiliary-tools';
    panel.innerHTML='<summary>Información de la organización</summary><div data-organization-information></div>';target.append(panel);
    const version=epoch,owner=context().token,current=()=>version===epoch&&owner===context().token&&panel.isConnected;
    let loading=false,loaded=false;
    async function loadInformation(){
      if(loading||loaded||!current())return;
      loading=true;const content=panel.querySelector('[data-organization-information]');content.textContent='Consultando información…';
      try{
        // This existing, authorized directory supplies the immutable creation date.
        // Match the resolved identity, never infer it from the organization name.
        let offset=0,found=null;
        while(current()){
          const page=await api('/v1/operator/organization-directory?'+new URLSearchParams({search:String(organization.name||'').slice(0,160),status:'all',limit:100,offset}));
          if(!current())return;
          found=page.items.find(row=>row.id===organization.id);offset+=page.items.length;
          if(found||!page.items.length||offset>=page.matched_total)break;
        }
        const timestamp=found?.created_at,date=timestamp?new Date(timestamp):null;
        content.innerHTML=date&&Number.isFinite(date.getTime())?`<p>Fecha de creación: <time datetime="${E(timestamp)}">${E(date.toLocaleDateString('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}))}</time></p>`:'<p>Fecha de creación no disponible.</p>';
        loaded=true;
      }catch(error){if(current()&&error.name!=='AbortError'){content.innerHTML='<p>No se pudo consultar la fecha de creación.</p><button type="button" class="button secondary">Reintentar</button>';content.querySelector('button').onclick=loadInformation;}}
      finally{loading=false;}
    }
    panel.ontoggle=()=>{if(panel.open)loadInformation();};
  }
  return {mount,reset,information};
}
