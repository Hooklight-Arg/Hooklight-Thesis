'use strict';
/* Approved organization workspace. All business state comes from authenticated
 * HTTP reads; successful commands always reload PostgreSQL projections. */
function organizationDetailLayout({title,subtitle='',icon='▦',actions='',notices='',tabs=[],selected,content,dialog=''}) {
  const navigation=tabs.length ? `<nav class="tabs" role="tablist" aria-label="Secciones de organización">${tabs.map(([id,label,badge])=>
    `<button type="button" id="od-tab-${id}" role="tab" aria-selected="${id===selected}" aria-controls="od-pane" tabindex="${id===selected?0:-1}" class="${id===selected?'on':''}" data-od-tab="${id}">${label}${badge||''}</button>`).join('')}</nav>` : '';
  return `<header class="dhead"><div class="ic" aria-hidden="true">${icon}</div><div class="tt"><h1>${title}</h1><p class="sub">${subtitle}</p></div>${actions}</header>${notices}${navigation}<div id="od-pane" ${navigation?'role="tabpanel" aria-labelledby="od-tab-'+selected+'"':''}>${content}</div>${dialog}`;
}

function organizationRenewalControl(availability, canIssue, buttonClass='button secondary', action='') {
  if (availability==='running') return '<span class="state-chip warning">Simulación en curso</span>';
  if (!canIssue || !availability) return '';
  if (availability==='awaiting_first_completion') {
    return '<span><button class="'+buttonClass+'" type="button" disabled aria-describedby="od-renewal-note">Enviar formulario de nueva simulación</button> <small id="od-renewal-note">Disponible cuando termine la primera simulación</small></span>';
  }
  if (action) {
    return '<button class="'+buttonClass+'" type="button" '+action+'>Enviar formulario de nueva simulación</button>';
  }
  return '<span class="state-chip success">Primera simulación finalizada</span>';
}

function createOrganizationDetail({api,context,onError,onDeleted,onLifecycleChange=()=>{}}) {
  const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const groups={corporate:'Individuales · dominio corporativo',personal:'Correos personales',shared:'Casillas de área'};
  const tabs=[['overview','Resumen'],['content','Campañas'],['intakes','Solicitudes de simulación'],['receipts','Formularios y constancias']];
  const labels={active:['Activa','run'],new:['Por confirmar','prep'],archived:['Archivada','done'],pending:['Por aprobar','prep'],correction_requested:['Por revisar','prep'],approved:['Aprobada','run'],rejected:['Rechazada',''],draft:['En preparación','prep'],scheduled:['Programada','prep'],running:['En curso','run'],completed:['Terminada','done'],cancelled:['Cancelada','']};
  const chip=(text,tone='')=>`<span class="chip ${tone}">${E(text)}</span>`;
  const stateChip=s=>chip(...(labels[s]||[s,'']));
  const btn=(label,action,style='',disabled=false)=>`<button type="button" class="btn ${style}" data-od-action="${E(action)}" ${disabled?'disabled':''}>${label}</button>`;
  const fact=(label,value,wide=false)=>`<div class="field${wide?' wide':''}"><dt>${E(label)}</dt><dd>${value??'N/D'}</dd></div>`;
  const value=s=>s===null||s===undefined||s===''?'N/D':E(s);
  const date=s=>s?new Date(String(s).length===10?s+'T12:00:00':s).toLocaleDateString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',day:'2-digit',month:'2-digit',year:'numeric'}):'N/D';
  const percent=s=>s===null||s===undefined?'N/D':Number(s).toLocaleString('es-AR',{maximumFractionDigits:1})+'%';
  const orgHref=(id,tab='overview')=>'#/organizations/'+encodeURIComponent(id)+(tab==='overview'?'':'?tab='+tab);
  const requestHref=(id,kind)=>'#/'+(kind==='institutional'?'requests':'intakes')+'/'+encodeURIComponent(id);
  const campaignHref=id=>'#/campaigns/'+encodeURIComponent(id);
  let root,resource,data,request,activeTab='overview',epoch=0,formAction=null,capability;
  const $=s=>root?.querySelector(s), $$=s=>[...(root?.querySelectorAll(s)||[])];
  const current=v=>v===epoch&&root?.isConnected;
  const base=()=>'/v1/operator/organization-detail/'+encodeURIComponent(resource.organization_id||resource.id);
  const post=(suffix,body,method='POST')=>api(base()+suffix,{method,body:JSON.stringify(body)});
  function reset(){epoch++;root?.querySelector('dialog')?.close();root?.remove();root=null;data=null;request=null;}
  async function mount(host,value,tab='') {
    if(!['organization','intake','request'].includes(value.kind))return false;
    reset();const pendingEpoch=epoch;
    if(capability===undefined)capability=(await api('/v1/operator/organization-detail/capabilities')).enabled;
    if(pendingEpoch!==epoch)return true;
    if(!capability)return false;
    // Keep Administration's existing product links functional outside this view.
    if(value.kind==='organization'&&['academy','guard'].includes(tab)){location.hash='#/sections/'+tab;return true;}
    resource=value;activeTab=({'':'overview',review:'overview',recipients:'intakes'}[tab]||tab);
    if(!tabs.some(t=>t[0]===activeTab))activeTab='overview';
    root=document.createElement('section');root.className='organization-detail';root.setAttribute('aria-label','Detalle de organización');
    host.replaceChildren(root);root.innerHTML='<p role="status">Cargando organización…</p>';
    root.addEventListener('click',click);root.addEventListener('keydown',keyboard);
    const v=epoch;await refresh(v);return true;
  }
  async function refresh(v=epoch){
    const next=await api(base());if(!current(v))return;
    let detail=null;if(resource.kind!=='organization')detail=await api(base()+'/requests/'+encodeURIComponent(resource.id));
    if(!current(v))return;data=next;request=detail;render();
  }
  function render(){
    if(!root||!data)return;
    const o=data.organization,per=data.permissions;
    root.innerHTML=organizationDetailLayout({
      title:request?'Solicitud de simulación':E(o.name), subtitle:request?E(o.name):stateChip(o.state), icon:request?'◷':'▦',
      actions:request?'':`<div class="heading-actions">${organizationRenewalControl(data.renewal_availability,per.review_company,'button secondary','data-od-action="renewal-link"')}${btn('+ Nueva campaña','new-campaign','primary sm',!per.create_campaign)}<div class="menu"><button type="button" id="od-more" class="kebab" aria-label="Más acciones" aria-expanded="false" aria-controls="od-menu">⋯</button><div class="menu-pop" id="od-menu" hidden>${per.review_company?'<button type="button" data-od-action="edit-org">Editar</button>':''}${per.lifecycle?(o.state==='archived'?'<button type="button" data-od-action="restore">Restaurar<small>Volver a Organizaciones disponibles</small></button>':'<button type="button" data-od-action="archive">Archivar<small>Solo lectura · se puede restaurar</small></button>'):''}${per.permanent_delete?'<button type="button" data-od-action="permanent-delete" class="danger">Eliminar definitivamente<small>Permanente · conserva la auditoría</small></button>':''}<button type="button" data-od-action="audit">Ver auditoría</button></div></div></div>`,
      notices:`${o.state==='archived'?'<div class="readonly">Organización archivada · solo lectura. Sus datos e historial se conservan. Podés restaurarla desde Más acciones.</div>':''}${!request&&o.state==='new'?onboarding():''}`,
      tabs:request?[]:tabs.map(([id,label])=>[id,label,id==='intakes'&&data.pending_count?' <span class="badge-dot">'+data.pending_count+'</span>':'']),
      selected:activeTab, content:request?requestView():({content:campaignList,intakes:requestList,receipts:receiptsList}[activeTab]||summary)(),
      dialog:`<dialog id="od-dialog" aria-labelledby="od-dialog-title"><div class="dialog-head"><h2 id="od-dialog-title"></h2><button type="button" class="icon-btn" data-od-action="cancel" aria-label="Cerrar">×</button></div><form id="od-dialog-body"></form></dialog>`
    });
    $('#od-dialog-body').onsubmit=submit;
  }
  function receiptsList(){
    if(!data.requests.length)return '<p class="note">Sin constancia archivada</p>';
    return '<ul class="card">'+data.requests.map(item=>`<li><strong>${E(item.title)}</strong> · ${date(item.created_at)}
      ${item.receipt_available?btn('Ver / descargar PDF','receipt:'+item.id,'sm'):'<span class="note">Sin constancia archivada</span>'}</li>`).join('')+'</ul>';
  }
  function onboarding(){const o=data.organization;return `<section class="card onboarding"><h2>Empresa nueva · por confirmar</h2><p>${o.review_state==='rejected'?'Los datos fueron rechazados. Revisá y editá la información del formulario.':'Revisá que los datos del formulario estén completos y sean correctos antes de activar la empresa.'}</p>${data.permissions.review_company?`<div class="actions">${btn('Confirmar datos y activar','confirm-org','primary',o.correction_required)}${btn('Editar datos','edit-org')}${btn('Rechazar','reject-org','danger')}</div>`:'<p class="note">La confirmación de datos requiere un administrador.</p>'}</section>`;}
  function pendingNotice(){return data.pending_count?`<div class="pending-notice" data-pending-notice><span aria-hidden="true">◷</span><div><strong>${data.pending_count} ${data.pending_count===1?'solicitud pendiente':'solicitudes pendientes'} de simulación</strong><p>Revisá los datos de cada solicitud para crear su campaña.</p></div><a class="btn sm" href="${orgHref(data.organization.id,'intakes')}">Revisar solicitudes →</a></div>`:'';}
  function identity(o=data.organization){return `<dl class="details-grid">${fact('Razón social',value(o.name),true)}${fact('Sector',value(o.industry))}${fact('CUIT',value(o.tax_id))}${fact('Tamaño',o.employees?value(o.employees)+' personas':'N/D')}${fact('Ubicación',value([o.department,o.province,o.country].filter(Boolean).join(', ')))}${fact('Sedes',value(o.sites.map(s=>s.name).join(' · ')),true)}${fact('Dominio',value(o.domain),true)}</dl>`;}
  function contact(o=data.organization){return `<dl>${fact('Responsable',value(o.contact_name))}${fact('Cargo',value(o.contact_role))}${fact('Correo',value(o.contact_email))}${fact('Teléfono',value(o.contact_phone))}</dl>`;}
  function summary(){
    const s=data.summary,finished=data.campaigns.filter(c=>c.status==='completed').length,prep=data.campaigns.filter(c=>['draft','approved','scheduled'].includes(c.status)).length;
    return `${pendingNotice()}<div class="kpis"><div class="kpi"><span class="kpi-label">Campañas</span><strong class="kpi-value">${data.campaigns.length}</strong><small>${finished} terminadas · ${prep} en preparación</small></div><div class="kpi"><span class="kpi-label">Destinatarios</span><strong class="kpi-value">${s.recipients}</strong><small>Únicos en las solicitudes</small></div><div class="kpi"><span class="kpi-label">Riesgo promedio</span><strong class="kpi-value">${percent(s.click_percent)}</strong><small class="${s.trend_pp!==null&&s.trend_pp<0?'positive':''}">${s.trend_pp===null?'Sin tendencia disponible':`${s.trend_pp<0?'↘':'↗'} ${Math.abs(s.trend_pp).toLocaleString('es-AR',{maximumFractionDigits:1})} pp · última vs. anterior`}</small></div><div class="kpi"><span class="kpi-label">Última simulación</span><strong class="kpi-value date">${date(s.last_simulation)}</strong><small>${s.last_simulation?'Campaña con resultados':'Todavía sin envíos'}</small></div></div><div class="section-grid"><section class="card"><h2>Identidad</h2>${identity()}</section><section class="card"><h2>Responsable / contacto</h2>${contact()}<p class="note">Datos del formulario y correcciones administrativas guardadas.</p></section></div><section class="card"><div class="headrow"><h2>Evolución del riesgo</h2><span class="small muted">% de clic por campaña</span></div>${chart()}<p class="note">Riesgo promedio: destinatarios con clic / destinatarios con envíos aceptados, acumulados entre campañas. ${s.sent?`<b>${s.clicked} / ${s.sent} = ${percent(s.click_percent)}</b>.`:''} La tendencia compara las dos últimas campañas con resultados. Las campañas sin envíos muestran N/D.</p></section>`;
  }
  function chart(){
    const items=data.campaigns.filter(c=>c.sent&&c.start_date);
    if(!items.length)return '<div class="empty"><h3>Todavía no hay resultados</h3><p>La evolución aparecerá cuando una campaña registre envíos. El riesgo es N/D hasta entonces.</p></div>';
    const compact=matchMedia('(max-width:1000px)').matches,w=compact?360:860,min=compact?75:95,max=compact?285:765;
    const first=Date.parse(items[0].start_date),span=Date.parse(items.at(-1).start_date)-first;
    const points=items.map(c=>({c,x:span?min+(Date.parse(c.start_date)-first)*(max-min)/span:(min+max)/2,y:140-c.click_percent*1.05})),path=points.map(p=>p.x+','+p.y).join(' ');
    return `<svg class="chart" viewBox="0 0 ${w} 205" role="img" aria-label="Evolución del porcentaje de clic por campaña, ordenada por fecha">${[0,25,50,75,100].map(v=>`<line class="grid" x1="${compact?45:55}" y1="${140-v*1.05}" x2="${compact?330:810}" y2="${140-v*1.05}"/><text x="${compact?34:42}" y="${144-v*1.05}" text-anchor="end">${v}%</text>`).join('')}<polygon class="area" points="${points[0].x},140 ${path} ${points.at(-1).x},140"/><polyline class="series" points="${path}"/>${points.map((p,i)=>`<g><title>${E(p.c.name)} · ${date(p.c.start_date)} · ${percent(p.c.click_percent)}</title><circle class="dot" cx="${p.x}" cy="${p.y}" r="5"/>${items.length<=4||i===0||i===items.length-1?`<text class="point-value" x="${p.x}" y="${Math.max(18,p.y-15)}" text-anchor="middle">${percent(p.c.click_percent)}</text><text x="${p.x}" y="165" text-anchor="middle">${date(p.c.start_date)}</text>`:''}</g>`).join('')}</svg><details><summary class="small">Ver valores por campaña</summary><div class="chart-table">${items.map(c=>`<span>${E(c.name)} · ${date(c.start_date)}: <b>${c.clicked}/${c.sent}</b> (${percent(c.click_percent)})</span>`).join('')}</div></details>`;
  }
  function campaignList(){return `<div class="list-header"><div><h2>Campañas <span class="muted">${data.campaigns.length}</span></h2><p>Contenido, programación y resultados de cada simulación.</p></div></div>${data.campaigns.length?`<div class="card list-card">${[...data.campaigns].reverse().map(c=>`<a class="resource-link" href="${campaignHref(c.id)}"><span class="mini-icon">⚑</span><div><p class="n">${E(c.name)}</p><p class="m">${date(c.start_date)} → ${date(c.end_date)}</p></div><span class="row-state">${stateChip(c.status)}</span><span class="metric">${percent(c.click_percent)}<small>clic · ${c.sent} destinatarios con envíos</small></span><span class="chev">›</span></a>`).join('')}</div>`:'<div class="card empty"><h3>Sin campañas todavía</h3><p>Al aprobar una solicitud se crea su campaña en preparación.</p></div>'}`;}
  function requestList(){return `<div class="list-header"><div><h2>Solicitudes de simulación</h2><p>${data.pending_count} pendientes · La primera incluye todos los datos; las siguientes parten de la información anterior.</p></div></div>${data.requests.length?`<div class="card list-card requests">${[...data.requests].reverse().map(s=>`<a class="resource-link" href="${requestHref(s.id,s.kind)}"><span class="mini-icon">◷</span><div><p class="n">${E(s.title)}</p><p class="m">#${String(s.number).padStart(3,'0')} · ${date(s.created_at)} · ${s.selected_participant_ids?.length??s.recipient_count} destinatarios<br>${s.prefilled?'Datos precargados · revisar novedades':'Primera solicitud · datos completos'}</p></div><span class="row-state">${stateChip(s.state)}</span><span class="chev">›</span></a>`).join('')}</div>`:'<div class="card empty"><h3>Sin solicitudes disponibles</h3><p>Las solicitudes de esta organización aparecerán al recibirse el formulario.</p></div>'}`;}
  function changes(s){
    if(!s.prefilled)return '<p class="note">Incluye los datos de la empresa, responsable, destinatarios, período y marcas. La confirmación de la empresa se realiza por separado.</p>';
    const changes=Array.isArray(s.changes)?s.changes:Object.keys(s.changes||{});
    const period=s.renewal_period?.before&&s.renewal_period?.after?s.renewal_period:null;
    const diff=window.HooklightRenewalDiff?.render(changes.filter(c=>typeof c==='object'),period)||'<p class="note">Revisá los datos precargados y el nuevo período autorizado.</p>';
    return `<p class="note">Datos precargados desde la solicitud anterior. Revisá las novedades y confirmá que la información siga vigente.</p>${diff}${changes.filter(c=>typeof c==='string').map(c=>'<p class="note">'+E(c)+'</p>').join('')}${s.operator_changes?.length?`<p class="note">Edición del operador: ${E(s.operator_changes.map(k=>({start:'inicio',end:'fin',brands:'marcas',participant_ids:'destinatarios'}[k]||k)).join(', '))}.</p>`:''}`;
  }
  function people(s){return Object.entries(groups).map(([key,label])=>{const rows=s.recipients.filter(p=>p.group===key&&p.selected);return `<details class="group"><summary><strong>${label}</strong><small>${rows.length} ${key==='shared'?'casillas':'personas'} · Ver detalle</small></summary><div class="people">${rows.map(p=>`<div class="person"><span><b>${E(p.name)}</b>${p.email?'<br>'+E(p.email):''}</span><small>${value(p.area)}</small></div>`).join('')||'<p class="note">Sin destinatarios en este grupo.</p>'}</div></details>`;}).join('');}
  function requestView(){const s=request.request,o=data.organization,may=request.editable;return `<a class="backlink" href="${orgHref(o.id,'intakes')}">← Solicitudes de simulación</a><div class="request-intro"><h2>${E(s.title)} ${stateChip(s.state)}</h2><p>Solicitud #${String(s.number).padStart(3,'0')} · ${date(s.created_at)} · ${E(s.contact_name)}</p></div><section class="card ${s.prefilled?'onboarding':''}"><h2>${s.prefilled?'Solicitud precargada · revisá los cambios':'Primera solicitud · información completa'}</h2>${changes(s)}<details ${s.prefilled?'':'open'}><summary class="small">Datos de empresa y contacto incluidos</summary><div class="section-grid"><div>${identity(s.company||data.organization)}</div><div>${contact(s.company||data.organization)}</div></div></details></section><section class="card"><h2>Datos de la simulación</h2><dl class="request-metadata">${fact('Período',date(s.start)+' →<br>'+date(s.end))}${fact('Marcas',s.brands.length?'<div class="pill-group">'+s.brands.map(b=>'<span class="pill">'+E(b)+'</span>').join('')+'</div>':'N/D')}${fact('Estado',stateChip(s.state))}</dl></section><section class="card"><div class="headrow"><h2>Sus destinatarios · ${s.recipients.filter(p=>p.selected).length}</h2><span class="small muted">Agrupados por tipo de cuenta</span></div>${people(s)}<p class="note">El detalle individual respeta los permisos de privacidad de la autorización.</p></section>${s.campaign_id&&s.state==='approved'?`<div class="readonly">Solicitud aprobada · <a href="${campaignHref(s.campaign_id)}">Abrir la campaña creada →</a></div>`:may?`<div class="decision-bar">${btn('Aprobar y crear campaña','approve-request','primary',!data.permissions.create_campaign)}${btn('Editar','edit-request')}${btn('Rechazar','reject-request','danger')}</div><p class="footnote">${o.state!=='active'?'Confirmá los datos y activá la empresa antes de aprobar.':'La aprobación crea una única campaña en preparación. El contenido y la programación conservan sus revisiones.'}</p>`:s.state==='rejected'?`<div class="readonly">Solicitud rechazada · ${value(s.reason)}</div>`:''}`;}
  function input(name,label,value,type='text',required=true){return `<label>${E(label)}<input name="${name}" type="${type}" value="${E(value??'')}" ${required?'required':''}></label>`;}
  function actions(label){return `<div class="actions"><button type="submit" class="btn primary">${label}</button>${btn('Cancelar','cancel')}</div>`;}
  function modal(title,html,action){formAction=action;$('#od-dialog-title').textContent=title;$('#od-dialog-body').innerHTML=html+'<p class="dialog-message" role="alert"></p>';$('#od-dialog').showModal();}
  function click(event){
    const tab=event.target.closest('[data-od-tab]');if(tab){location.hash=orgHref(data.organization.id,tab.dataset.odTab);return;}
    const more=event.target.closest('#od-more');if(more){$('#od-menu').hidden=!$('#od-menu').hidden;more.setAttribute('aria-expanded',String(!$('#od-menu').hidden));return;}
    const button=event.target.closest('[data-od-action]');if(button){action(button.dataset.odAction).catch(onError);return;}
    if(!event.target.closest('.menu')&&$('#od-menu')){$('#od-menu').hidden=true;$('#od-more').setAttribute('aria-expanded','false');}
  }
  async function action(name){
    const o=data.organization,s=request?.request;
    if(name.startsWith('receipt:')){
      const id=name.slice('receipt:'.length);
      if(!data.requests.some(item=>String(item.id)===id&&item.receipt_available))return;
      const response=await api('/v1/operator/requests/'+encodeURIComponent(id)+'/receipt.pdf');
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement('a');link.href=url;link.download='hooklight-autorizacion.pdf';link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      return;
    }
    if(name==='cancel'){if(!$('#od-dialog').dataset.busy)$('#od-dialog').close();return;}
    if(name==='audit'){location.hash='#/activity?organization='+encodeURIComponent(o.id);return;}
    if(name==='renewal-link'&&data.permissions.review_company){
      const result=await api('/v1/operator/organizations/'+encodeURIComponent(o.id)+'/renewal-link',{method:'POST'});
      const url=new URL(result.url,location.origin).href;
      try{await navigator.clipboard.writeText(url);}catch(_){/* el enlace igual se muestra para copiar a mano */}
      modal('Formulario de nueva simulación',`<p class="note">${result.emailed?'Enviamos el correo al contacto de la empresa y copiamos el enlace.':'Enlace copiado al portapapeles.'} Es privado y vence en 7 días.</p><label>Enlace<input readonly value="${E(url)}"></label>${btn('Cerrar','cancel')}`,name);
      return;
    }
    if(name==='permanent-delete'&&data.permissions.permanent_delete){await permanentDeletion(o);return;}
    if(o.state==='archived'&&name!=='restore')return;
    if(name==='edit-org'&&data.permissions.review_company){modal('Editar datos de la organización',`${input('name','Razón social',o.name)}<div class="two-fields">${input('industry','Sector',o.industry)}${input('tax_id','CUIT',o.tax_id,'text',false)}${input('country','País',o.country)}${input('province','Provincia',o.province)}${input('department','Localidad / departamento',o.department)}${input('employees','Cantidad estimada de personas',o.employees,'number',false)}</div>${input('domain','Dominio',o.domain,'text',false)}${input('address','Domicilio',o.address,'text',false)}<div class="two-fields">${input('contact_name','Responsable',o.contact_name)}${input('contact_role','Cargo',o.contact_role)}${input('contact_email','Correo de contacto',o.contact_email,'email')}${input('contact_phone','Teléfono',o.contact_phone,'tel',false)}</div><p class="note">Estas correcciones administrativas no reescriben la autorización firmada ni sus sedes históricas.</p>${actions('Guardar datos')}`,name);return;}
    if(name==='confirm-org'){modal('Confirmar datos y activar',`<p class="note">Revisá que los datos del formulario estén completos y sean correctos.</p><div class="section-grid"><div>${identity()}</div><div>${contact()}</div></div><label class="check"><input type="checkbox" name="checked" required>Revisé identidad, ubicación y responsable del formulario.</label>${actions('Confirmar datos y activar')}`,name);return;}
    if(['reject-org','reject-request'].includes(name)){modal(name==='reject-org'?'Rechazar datos de la empresa':'Rechazar solicitud',`<label>Motivo<textarea name="reason" required minlength="10" maxlength="1000" rows="3"></textarea></label>${actions('Rechazar')}`,name);return;}
    if(name==='approve-request'&&request.editable&&data.permissions.create_campaign){modal('Aprobar y crear campaña',`<p><b>${E(s.title)}</b></p><p class="note">${s.recipients.filter(p=>p.selected).length} destinatarios · ${date(s.start)} → ${date(s.end)}<br>${E(s.brands.join(' · '))}</p><p>Se crea una única campaña en preparación para esta solicitud.</p><label class="check"><input name="checked" type="checkbox" required>Revisé destinatarios, período y marcas de esta solicitud.</label>${actions('Aprobar y crear campaña')}`,name);return;}
    if(name==='edit-request'&&request.editable){const iso=s=>s?(String(s).length===10?s:new Date(s).toLocaleDateString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'})):'';modal('Editar solicitud de simulación',`<div class="two-fields">${input('start','Inicio',iso(s.start),'date')}${input('end','Fin',iso(s.end),'date')}</div><fieldset><legend>Marcas autorizadas</legend>${s.authorized_brands.map(b=>`<label class="check"><input name="brands" type="checkbox" value="${E(b)}" ${s.brands.includes(b)?'checked':''}>${E(b)}</label>`).join('')}</fieldset><fieldset><legend>Destinatarios autorizados de esta solicitud</legend>${s.recipients.map(p=>`<label class="check"><input name="participant_ids" type="checkbox" value="${p.id}" ${p.selected?'checked':''}>${E(p.name)} · ${value(p.area)}</label>`).join('')}</fieldset><p class="note">Seleccioná dentro de la autorización firmada. Las altas, cambios de identidad o ampliaciones del período requieren una nueva solicitud del responsable.</p>${actions('Guardar solicitud')}`,name);return;}
    if(name==='new-campaign'){modal('Nueva campaña',data.requests.length?`<label>Solicitud de simulación<select name="source" required>${data.requests.filter(s=>s.state!=='rejected').map(s=>`<option value="${s.id}" ${s.state==='pending'?'selected':''}>#${s.number} · ${E(s.title)} · ${s.state==='approved'?'campaña creada':'por aprobar'}</option>`).join('')}</select></label><p class="note">Revisá y aprobá una solicitud para crear su campaña. Si ya está aprobada, se abre la campaña existente.</p>${actions('Continuar')}`:`<p>No hay solicitudes disponibles. El responsable debe completar el formulario de simulación para este período.</p>${btn('Cerrar','cancel')}`,name);return;}
    if(['archive','restore'].includes(name)&&data.permissions.lifecycle){const preview=await api(base()+'/lifecycle/preview',{method:'POST',body:JSON.stringify({action:name,selection:{mode:'ids',ids:[o.id]}})});modal(name==='archive'?'Archivar organización':'Restaurar organización',`<p>${name==='archive'?'Se conservan sus datos e historial y la organización queda en solo lectura. Podés restaurarla cuando lo necesites.':'La organización vuelve al directorio de Disponibles.'}</p>${preview.can_execute?`<label>Motivo<textarea name="reason" minlength="10" maxlength="1000" required rows="3"></textarea></label><label class="check"><input type="checkbox" name="checked" required>Confirmo la acción sobre ${E(o.name)}.</label>${actions(name==='archive'?'Archivar organización':'Restaurar organización')}`:`<ul>${preview.items.flatMap(i=>i.blockers).map(m=>'<li>'+E(m)+'</li>').join('')}</ul>${btn('Cerrar','cancel')}`}`,{name,preview_token:preview.preview_token,idempotency_key:crypto.randomUUID()});}
  }
  async function permanentDeletion(o){
    const prepare=()=>api('/v1/operator/organizations/'+encodeURIComponent(o.id)+'/permanent-deletion/prepare',{method:'POST'});
    let proof=await prepare(),timer=null,frame=null,start=0,busy=false;
    modal('Eliminar definitivamente',`<p class="deletion-warning"><b>${E(proof.organization_name)}</b></p><p>La eliminación es permanente. Para una baja reversible, usá Archivar.</p><label class="check delete-consequences"><input type="checkbox" name="consequences">Esto borra todos los datos de la organización. El rastro de auditoría se conserva.</label><p class="note" id="delete-hold-help">Marcá la casilla y mantené presionado durante 2 segundos. También podés mantener Espacio o Enter.</p><div class="actions"><button type="button" class="btn hold-delete" disabled aria-describedby="delete-hold-help" data-delete-hold>Eliminar definitivamente · mantener 2 s</button>${btn('Cancelar','cancel')}</div><p role="status" aria-live="polite" data-delete-status></p>`,'permanent-delete');
    const dialog=$('#od-dialog'),button=$('[data-delete-hold]'),check=$('[name=consequences]'),status=$('[data-delete-status]');
    function cancel(){const wasHolding=timer!==null;clearTimeout(timer);cancelAnimationFrame(frame);timer=frame=null;button.style.setProperty('--hold','0%');if(wasHolding&&!busy)status.textContent='Confirmación cancelada. Podés volver a mantener presionado.';}
    check.onchange=()=>{cancel();button.disabled=!check.checked;};
    function begin(event){
      if(busy||!check.checked||timer)return;
      if(event.type==='pointerdown'&&event.button!==0)return;
      if(event.type==='keydown'&&(![' ','Enter'].includes(event.key)||event.repeat))return;
      event.preventDefault();start=performance.now();status.textContent='Mantené presionado…';
      const paint=()=>{button.style.setProperty('--hold',Math.min(100,(performance.now()-start)/20)+'%');frame=requestAnimationFrame(paint);};paint();
      timer=setTimeout(async()=>{
        cancel();busy=true;dialog.dataset.busy='true';button.disabled=check.disabled=true;status.textContent='Eliminando organización…';
        try{
          const answer=await api('/v1/operator/organizations/'+encodeURIComponent(o.id)+'/permanent-deletion',{method:'DELETE',body:JSON.stringify({confirmation_token:proof.confirmation_token,consequences_accepted:true})});
          dialog.close();onDeleted(answer);
        }catch(error){status.textContent=error.message||'No se pudo eliminar.';try{proof=await prepare();}catch{};}
        finally{delete dialog.dataset.busy;busy=false;check.disabled=false;button.disabled=!check.checked;}
      },proof.hold_seconds*1000);
    }
    button.addEventListener('pointerdown',begin);button.addEventListener('keydown',begin);
    for(const event of ['pointerup','pointercancel','pointerleave','lostpointercapture','keyup','blur'])button.addEventListener(event,()=>{if(!busy)cancel();});
    dialog.addEventListener('close',cancel,{once:true});dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();else cancel();});
    const hide=()=>{if(document.hidden)cancel();};document.addEventListener('visibilitychange',hide);window.addEventListener('blur',cancel);dialog.addEventListener('close',()=>{document.removeEventListener('visibilitychange',hide);window.removeEventListener('blur',cancel);},{once:true});
  }

  async function submit(event){
    event.preventDefault();if(formAction==='permanent-delete')return;const dialog=$('#od-dialog'),form=event.currentTarget;if(dialog.dataset.busy)return;
    const formData=new FormData(form),f=Object.fromEntries(formData),v=epoch,action=formAction,o=data.organization,s=request?.request;
    dialog.dataset.busy='true';form.querySelectorAll('button').forEach(b=>b.disabled=true);
    try{
      if(action==='edit-org'){const body={...f,expected_version:o.version,employees:f.employees?Number(f.employees):null};for(const key of ['domain','contact_phone','tax_id','address'])body[key]=f[key]||null;await post('/profile',body,'PUT');}
      else if(action==='confirm-org'||action==='reject-org')await post('/review',{expected_version:o.review_version,expected_profile_hash:data.profile_hash,decision:action==='confirm-org'?'approved':'rejected',checked:!!f.checked,reason:f.reason||'Datos del formulario completos y correctos, confirmados por el operador.'});
      else if(action==='edit-request')await post('/requests/'+s.id,{expected_version:s.version,start:f.start,end:f.end,brands:formData.getAll('brands'),participant_ids:formData.getAll('participant_ids')},'PUT');
      else if(action==='approve-request'||action==='reject-request'){const answer=await post('/requests/'+s.id+'/decision',{expected_version:s.version,decision:action==='approve-request'?'approved':'rejected',checked:!!f.checked,reason:f.reason||'Solicitud revisada: destinatarios, período y marcas confirmados por el operador.'});if(!current(v))return;if(answer.campaign_id){dialog.close();location.hash=campaignHref(answer.campaign_id);return;}}
      else if(action==='new-campaign'){const chosen=data.requests.find(r=>r.id===f.source);if(!chosen)throw Error('Elegí una solicitud disponible.');dialog.close();location.hash=chosen.state==='approved'&&chosen.campaign_id?campaignHref(chosen.campaign_id):requestHref(chosen.id,chosen.kind);return;}
      else if(typeof action==='object'){await api(base()+'/lifecycle/execute',{method:'POST',body:JSON.stringify({preview_token:action.preview_token,idempotency_key:action.idempotency_key,reason:f.reason,confirmation:'CONFIRMAR'})});}
      if(!current(v))return;dialog.close();await refresh(v);
      if(current(v)&&typeof action==='object')onLifecycleChange();
    }catch(error){if(current(v))$('.dialog-message').textContent=error.message||'No se pudo guardar. Actualizá la vista antes de reintentar.';}
    finally{if(current(v)&&dialog.isConnected){delete dialog.dataset.busy;form.querySelectorAll('button').forEach(b=>b.disabled=false);}}
  }
  function keyboard(event){if(!event.target.matches('[role=tab]')||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const list=$$('[role=tab]'),i=list.indexOf(event.target),next=event.key==='Home'?0:event.key==='End'?list.length-1:(i+(event.key==='ArrowRight'?1:-1)+list.length)%list.length;list[next].click();}
  let resizeTimer;
  window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{const old=$('svg.chart');if(!old||!data)return;const temporary=document.createElement('div');temporary.innerHTML=chart();old.replaceWith(temporary.firstElementChild);},50);});
  return {mount,reset};
}
