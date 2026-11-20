'use strict';
/* Approved Campaign UI. Every durable command uses the authenticated API.
 * Only navigation, pagination and an unsaved form live in this controller. */
function createCampaignDetail({api,context,onError,onNewEmail,onEmail,ask,partner}) {
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const tabs=[['summary','Resumen'],['content','Contenido (correos)'],['recipients','Destinatarios'],['schedule','Programación'],['review','Revisión'],['results','Resultados e informe']];
  const groupNames={corporate:'Individuales · dominio corporativo',personal:'Correos personales',shared:'Casillas de área'};
  const states={prep:['En preparación','prep'],run:['En curso','run'],done:['Terminada','done']};
  let root,resource,state,evaluation,data,batch,batchReadError=null,activeTab='summary',epoch=0,month,year,group=null,personPage=0,personSearch='',exceptionsOnly=false,message='',searchEpoch=0,searchTimer;
  const $=s=>root?.querySelector(s),$$=s=>[...(root?.querySelectorAll(s)||[])];
  const base=()=>'/v1/operator/campaigns/'+encodeURIComponent(resource.id);
  const dateLabel=s=>s?new Date(s+'T12:00:00').toLocaleDateString('es-AR',{day:'2-digit',month:'2-digit'}):'Por definir';
  const pretty=s=>new Date(s+'T12:00:00').toLocaleDateString('es-AR',{day:'numeric',month:'long',year:'numeric'});
  const chip=(text,tone='')=>`<span class="chip ${tone}">${esc(text)}</span>`;
  const editable=()=>!!data?.editable;
  const canApprove=()=>!!data?.can_approve;
  const button=(text,action,style='',disabled=false)=>`<button type="button" class="btn ${style}" data-action="${esc(action)}" ${disabled?'disabled':''}>${text}</button>`;
  const editButton=(...args)=>editable()?button(...args):'';
  const fact=(key,value,large=false)=>`<div class="b-line"><span class="lk">${key}</span><span class="v ${large?'big':''}">${value}</span></div>`;
  const approvedCount=()=>state.emails.filter(e=>e.approved).length;
  const counts=()=>data.recipient_counts;
  const post=(path,body,method='POST')=>api(base()+path,{method,body:JSON.stringify(body)});
  const current=(v)=>v===epoch&&root?.isConnected;
  function reset(){epoch++;searchEpoch++;clearTimeout(searchTimer);if(root){root.querySelector('dialog')?.close();root.remove();}root=null;data=null;}
  async function mount(host,value,tab='') {
    reset();resource=value;group=null;personPage=0;personSearch='';exceptionsOnly=false;message='';month=undefined;
    activeTab=({'': 'summary',overview:'summary',drafts:'content',monitoring:'results'}[tab]||tab);
    if(!tabs.some(t=>t[0]===activeTab))activeTab='summary';
    root=document.createElement('section');root.className='campaign-detail';root.setAttribute('aria-label','Detalle de campaña');
    host.replaceChildren(root);root.innerHTML='<p role="status">Cargando campaña…</p>';
    const v=epoch;
    try {await refresh(v);return true;}catch(error){if(!current(v))return true;if(error.status===404&&error.message.includes('todavía no está instalado')){reset();return false;}throw error;}
  }
  async function refresh(v=epoch) {
    const next=await (partner ? partner.load(resource) : api(base()+'/detail'));if(!current(v))return;
    let nextBatch=null,batchError=null;
    if(next.status!=='Terminada'&&(next.editable||next.can_approve)){
      try{nextBatch=await api(base()+'/batch-review/preview');}catch(error){if(error.name==='AbortError')throw error;batchError=error;}
    }
    if(!current(v))return;data=next;batch=nextBatch;batchReadError=batchError;
    const c=data.campaign,p=data.preferences,dates=data.dates;
    if(c.id&&c.id!==resource.id){
      resource={...resource,id:c.id};
      history.replaceState(history.state||{},'',(partner ? partner.href(resource) : '#/campaigns/'+encodeURIComponent(c.id))+(location.hash.includes('?')?'?'+location.hash.split('?')[1]:''));
    }
    const window=[p?.preferred_start||data.company_preferences.preferred_send_start||'09:00',p?.preferred_end||data.company_preferences.preferred_send_end||'18:00'].map(s=>s.slice(0,5));
    state={today:data.today,emails:(data.emails||[]).map(e=>({...e,id:e.id,brand:e.scenario||'Sin escenario',audience:e.recipients+' destinatarios'})),campaign:{...c,organization:data.organization.name,state:({'En preparación':'prep','En curso':'run','Terminada':'done'})[data.status],start:dates.start_date,end:dates.end_date,window,schedule_approved:data.schedule.approved}};
    const validations={},exceptions=new Set((batch?.exceptions||[]).map(e=>e.email_id));
    state.emails.forEach(e=>{const item=batch?.exceptions.find(x=>x.email_id===e.id);validations[e.id]={status:!batch?'unavailable':exceptions.has(e.id)?'needs_review':'ready_for_batch_approval',warnings:item?[item.reason]:[]};});
    const blockers=[];
    if(!state.emails.length||approvedCount()!==state.emails.length)blockers.push('Aprobá el contenido vigente.');
    if(!counts().enabled||counts().enabled!==counts().confirmed)blockers.push('Confirmá los destinatarios habilitados.');
    if(!data.schedule.approved)blockers.push('Guardá y aprobá la programación.');
    evaluation={batch:{validated:batch?.eligible.length||0,exceptions:batch?.exceptions.length||0,approved:approvedCount(),total:state.emails.length,exception_ids:[...exceptions],recommendation:batch?.eligible.length?(batch.exceptions.length?'Revisar solo excepciones':'Aprobar lote completo'):'Revisar el lote'},validations,blockers,holidays:data.holidays,
      plan:(data.schedule.deliveries.length||data.schedule.approved)?{deliveries:data.schedule.deliveries,closes_at:dates.results_close_at,warnings:[]}:null};
    if(month===undefined){const at=new Date((dates.start_date||data.today)+'T12:00:00');month=at.getMonth();year=at.getFullYear();}
    render();
  }
  function navigate(tab){group=null;personPage=0;personSearch='';activeTab=tab;const routeTab=tab==='summary'?'':tab==='results'?'monitoring':tab;
    const route=partner ? partner.href(resource) : '#/campaigns/'+encodeURIComponent(resource.id);
    history.replaceState(history.state||{},'',route+(routeTab?'?tab='+routeTab:''));render();}
  function render(){if(!data||!root)return;
    root.innerHTML=`<header class="dhead"><div class="ic" aria-hidden="true">⚑</div><div class="tt"><h1>${esc(state.campaign.name)}</h1><p>${chip(...states[state.campaign.state])}</p></div>${partner?'':`<div class="menu"><button type="button" class="kebab" id="campaign-more" title="Más acciones" aria-label="Más acciones" aria-expanded="false" aria-controls="campaign-menu">⋯</button><div class="menu-pop" id="campaign-menu" hidden>${editable()?'<button data-action="edit-campaign">Editar</button><button data-action="finish">Terminar</button><button class="danger" data-action="delete">Eliminar</button>':''}<button data-action="audit">Ver auditoría</button></div></div>`}</header>
    <nav class="tabs" role="tablist" aria-label="Secciones de campaña">${tabs.map(([id,label])=>`<button type="button" id="campaign-tab-${id}" role="tab" aria-selected="${activeTab===id}" aria-controls="campaign-pane" tabindex="${activeTab===id?0:-1}" class="${activeTab===id?'on':''}" data-tab="${id}">${label}</button>`).join('')}</nav>
    <p class="live-message" role="status">${esc(message)}</p><div id="campaign-pane" role="tabpanel" aria-labelledby="campaign-tab-${activeTab}">${(partner ? {summary:summaryView,content:partnerContent,recipients:partnerRecipients,schedule:scheduleView,review:partnerReview,results:partnerResults} : {summary:summaryView,content:contentView,recipients:recipientsView,schedule:scheduleView,review:reviewView,results:resultsView})[activeTab]()}</div>
    <dialog aria-labelledby="campaign-dialog-title"><div class="dialog-head"><h2 id="campaign-dialog-title"></h2>${button('×','cancel','ghost')}</div><div id="campaign-dialog-body"></div></dialog>`;
    root.onclick=event=>{const tab=event.target.closest('[data-tab]');if(tab){navigate(tab.dataset.tab);return;}const target=event.target.closest('[data-action]');if(target&&!target.disabled)act(target.dataset.action,target).catch(error=>fail(error));};
    if (!partner) $('#campaign-more').onclick=()=>{const menu=$('#campaign-menu');menu.hidden=!menu.hidden;$('#campaign-more').setAttribute('aria-expanded',String(!menu.hidden));};
    $('.tabs').onkeydown=event=>{const items=$$('[role=tab]'),i=items.indexOf(document.activeElement);if(i<0)return;let j;if(event.key==='ArrowRight')j=(i+1)%items.length;if(event.key==='ArrowLeft')j=(i+items.length-1)%items.length;if(event.key==='Home')j=0;if(event.key==='End')j=items.length-1;if(j!==undefined){event.preventDefault();const tab=items[j].dataset.tab;navigate(tab);$('#campaign-tab-'+tab).focus();}};
    if(partner&&activeTab==='review'&&partner.actions){const box=$('[data-partner-actions]');if(box)partner.actions(box,resource,()=>refresh());}
    if(activeTab==='results'&&data.status==='Terminada'){
      const role=partner ? partner.role?.() : context?.()?.user?.role;
      if(role&&individualReportRole(role, Boolean(partner))){
        const path=base()+'/individual-reports';
        const owner=resource.organization_id;
        mountIndividualReport($('#campaign-pane'),{request:partner ? partner.individualReport(resource) : async ({includePeople,body}={})=>{
          const params=new URLSearchParams();
          if(owner)params.set('organization_id',owner);
          if(includePeople)params.set('include_people','true');
          return api(path+'?'+params,body ? {method:'POST',body:JSON.stringify(body)} : {});
        }});
      }
    }
    if(activeTab==='schedule'&&!partner)wireCalendar();if(activeTab==='recipients'&&group)wirePeopleSearch();
    if(batchReadError){
      const warning=document.createElement('div'),v=epoch,error=batchReadError;let first=true;
      root.querySelector('.live-message').after(warning);
      HooklightNavigation.panelRead(warning,'Revisión de correos',()=>{if(first){first=false;throw error;}return refresh(v);},()=>current(v));
    }
  }
  function summaryView(){const c=state.campaign,n=counts(),days=c.start&&c.end?Math.round((new Date(c.end)-new Date(c.start))/864e5)+1:null;
    const identities=`<div class="card"><h2>Identidad</h2>${fact('Organización',esc(c.organization))}${fact('Sector',esc(data.organization.industry||'Sin especificar'))}${fact('Sedes',esc(data.sites.map(s=>s.name).join(' · ')||'Sin sedes registradas'))}${fact('Destinatarios',(n.enabled??'—')+' <span class="date-sub">habilitados</span>',true)}</div>`;
    const campaign=`<div class="card"><h2>Campaña</h2>${fact('Dificultad',esc(({baja:'Baja',media:'Media',alta:'Alta'})[c.difficulty]||'Por definir'))}${fact('Período',dateLabel(c.start)+' → '+dateLabel(c.end)+(days?' <span class="date-sub">· '+days+' días</span>':''))}${fact('Cierre de resultados',dateLabel(data.dates.results_close_at)+' <span class="date-sub">· +'+(state.campaign.results_grace_hours??72)+' hs</span>')}${fact('Contenido',(data.content_counts?.total??state.emails.length)+' <span class="date-sub">correos · '+(data.content_counts?.approved??approvedCount())+' aprobados</span>',true)}</div>`;
    let progress='';if(c.state==='run'&&days){const elapsed=Math.max(0,Math.min(days,Math.floor((new Date(data.today)-new Date(c.start))/864e5)+1)),pct=Math.round(elapsed/days*100);
      progress=`<div class="card progress-card"><div class="headrow"><h2>La campaña está en curso</h2><span class="date-sub">Hoy, ${dateLabel(data.today)}</span></div><div class="progress-copy"><b>Día ${elapsed} de ${days}</b><span>${pct}% del tiempo transcurrido</span></div><div class="pbar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="Tiempo transcurrido"><div class="done" data-ui-width="${pct}"></div><span class="cir" data-ui-left="${pct}"></span></div><div class="progress-copy"><span>Inicio ${dateLabel(c.start)}</span><b>Faltan ${days-elapsed} días</b><span>Fin ${dateLabel(c.end)}</span></div></div>`;}
    if (partner) return `<div class="sum2">${identities}${campaign}</div>${progress}`+partner.noteForm(data,resource);
    const stage=c.state==='done'?6:c.state==='run'?4:!state.emails.length||approvedCount()<state.emails.length?0:!n.enabled||n.enabled!==n.confirmed?1:!c.schedule_approved?2:3;
    const journey=[['content','Contenido'],['recipients','Destinatarios'],['schedule','Programación'],['review','Revisión'],['results','En curso'],['results','Resultados']];
    const next=[['Revisá el contenido de los correos','Prepará los correos y registrá la revisión humana de su contenido.','Ir a Contenido','content'],['Confirmá los destinatarios','Revisá personas y casillas de área antes de continuar.','Ir a Destinatarios','recipients'],['Revisá y aprobá la programación','Definí fechas, correos y franja horaria.','Ir a Programación','schedule'],['Todo listo para la revisión final','Repasá las secciones antes de aprobar e iniciar.','Ir a Revisión','review'],['Seguí la evolución de la campaña','El informe se habilita cuando termina la ventana de resultados.','Ver resultados','results'],null,[data.report_available?'La campaña terminó':'La campaña terminó; el cierre de resultados sigue pendiente',data.report_available?'Consultá el diagnóstico y descargá el informe.':'Consultá los resultados registrados.','Ver resultados e informe','results']][stage];
    return `<div class="sum2">${identities}${campaign}</div>${progress}<div class="card"><h2>Recorrido de la campaña</h2><div class="stepper steps-click">${journey.map(([tab,label],i)=>`<button class="step ${i<stage?'done':i===stage?'cur':''}" data-tab="${tab}"><span class="dot">${i<stage?'✓':i+1}</span><span class="lb">${label}</span></button>`).join('')}</div></div><div class="nextstep"><span class="tag">PRÓXIMO PASO</span><h3>${esc(next[0])}</h3><p>${esc(next[1])}</p>${button(next[2],'go:'+next[3],'primary')}</div>`;
  }
  function partnerContent(){
    const {total,approved}=data.content_counts;
    return `<div class="card"><h2>Contenido de campaña</h2>${fact('Correos preparados',total)}${fact('Correos aprobados',approved)}</div>`;
  }
  function partnerRecipients(){
    return `<div class="card"><h2>Destinatarios</h2>${fact('Destinatarios habilitados',counts().enabled??'—')}${fact('Participantes únicos',data.aggregate.participants??'—')}</div>`;
  }
  function partnerReview(){
    return `<div class="card"><h2>Revisión de campaña</h2>${fact('Contenido',data.content_counts.approved+' / '+data.content_counts.total+' aprobados')}${fact('Programación',data.schedule.approved?'Aprobada':'Pendiente')}</div><div data-partner-actions></div>`;
  }
  function areaResults(){
    const areas = data.area_segments || [];
    if (!areas.length) return '';
    const formatPercent = new Intl.NumberFormat('es-AR', {style:'percent', maximumFractionDigits:1});
    return `<section class="card" aria-labelledby="campaign-area-title"><h2 id="campaign-area-title">Clic por área</h2>
      ${areas.map(area => {
        const name = esc(area.label);
        if (area.unavailable_reason) return fact(name, esc(area.unavailable_reason));
        const rate = area.click_users / area.sent_users;
        return `<div class="bar-row"><span>${name}</span><div class="bar-track" aria-hidden="true"><div class="bar-fill" data-ui-width="${rate * 100}"></div></div><b>${formatPercent.format(rate)}</b></div>`;
      }).join('')}
      <p class="note">Personas con clic sobre las personas con envío registrado en cada área.</p>
    </section>`;
  }
  function partnerResults(){
    const {participants,click_rate,median,exposure_score}=data.aggregate;
    const fmt=value=>value==null?'—':Number(value).toLocaleString('es-AR',{maximumFractionDigits:1});
    const metrics=[['Participantes únicos',fmt(participants)],['Tasa de clic',click_rate==null?'—':fmt(click_rate)+' %'],
      ['Mediana apertura → clic',median==null?'—':fmt(median/60)+' min'],['Índice de exposición',exposure_score==null?'—':fmt(exposure_score)+'/100']];
    return `<div class="metric-grid">${metrics.map(([key,value])=>`<div class="metric"><span>${key}</span><b>${value}</b></div>`).join('')}</div>
      ${areaResults()}<div class="card report-row"><div><h3>Informe de campaña</h3><p>${data.report_available?'El informe de resultados agregados está disponible.':'Disponible con resultados cerrados y una muestra suficiente.'}</p></div><div class="actions">${button('↓ Informe Hooklight','download-report','primary',!data.report_available)}${button('↓ Informe con marca Partner','download-partner-report','',!data.report_available)}</div></div>`;
  }
  function contentView(){const b=evaluation.batch,visible=exceptionsOnly?state.emails.filter(e=>b.exception_ids.includes(e.id)):state.emails;
    return `${state.campaign.state!=='done'?`<div class="card batch"><h2>Revisión en lote</h2><div class="batch-top"><div class="batch-stat"><strong>${b.validated}</strong> validados pendientes</div><div class="batch-stat exception"><strong>${b.exceptions}</strong> excepciones</div><span class="small muted">${b.approved} de ${b.total} ya aprobados</span></div><p class="recommend">${esc(b.recommendation)}</p><p class="small muted">La aprobación en lote incluye solo validados. Las excepciones se revisan una por una.</p><div class="actions">${canApprove()?button('Aprobar lote','batch','primary',!b.validated):''}${button('Revisar excepciones','exceptions','',!b.exceptions)}</div></div>`:''}
    <div class="card"><div class="headrow"><h2>Contenido · ${state.emails.length} correos</h2>${editButton('+ Nuevo correo','new-email','primary sm')}</div>${exceptionsOnly?button('Ver todos','all-emails','sm ghost'):''}
    ${visible.map(e=>{const v=evaluation.validations[e.id];return `<div class="row"><div><p class="n">${esc(e.name)}</p><p class="m">${esc(e.brand)} · ${esc(e.audience)}<br><span data-ui-color="var(--${e.approved?'green':'amber'})">${e.approved?'✓ Aprobado':v.status==='unavailable'?'Validación no disponible':v.status==='needs_review'?'Revisión individual · excepción':'Validado · por aprobar'}</span>${!e.approved&&v.warnings.length?' · '+esc(v.warnings[0]):''}</p></div>${button(e.approved||state.campaign.state==='done'?'Ver':'Revisar','email:'+e.id,'sm '+(e.approved?'ghost':''))}<span class="chev">›</span></div>`;}).join('')||'<p class="note">Todavía no hay correos. Agregá el primero para preparar el contenido.</p>'}</div>
    ${data.drafts.length?`<div class="card"><h2>Borradores anteriores · ${data.drafts.length}</h2>${data.drafts.map(d=>`<div class="row"><div><p class="n">${esc(d.subject)}</p><p class="m">${esc(d.scenario)} · ${d.approval_status==='approved'?'Aprobado':'Pendiente'}</p></div>${button(d.approval_status==='approved'||state.campaign.state==='done'?'Ver':'Revisar','draft:'+d.id,'sm')}</div>`).join('')}</div>`:''}`;
  }
  function recipientsView(){if(group)return `<div class="subview-back">${button('‹ Volver a grupos','groups','sm ghost')}</div><div class="card"><div class="headrow"><h2>${groupNames[group]}</h2><div class="actions">${editButton('+ Agregar destinatario','new-person','sm')}${editButton('Aprobar grupo','approve-people:'+group,'primary sm')}</div></div><div class="searchline"><input type="search" autocomplete="off" name="buscar-destinatarios" class="inp" id="person-search" value="${esc(personSearch)}" placeholder="Buscar por nombre, correo o área…" aria-label="Buscar destinatario"></div><div id="person-rows" aria-live="polite"></div></div>`;
    return `<div class="card"><div class="headrow"><h2>Destinatarios · ${counts().enabled} habilitados</h2><div class="actions">${editButton('+ Agregar destinatario','new-person','sm')}${editButton('Aprobar todos','approve-people:all','primary sm',!counts().enabled||counts().enabled===counts().confirmed)}</div></div><p class="group-stats">${counts().total-counts().enabled} deshabilitados · conservan su historial</p>${Object.entries(groupNames).map(([key,label])=>{const g=data.groups.find(g=>g.recipient_group===key)||{enabled:0,confirmed:0,total:0},ready=g.enabled===g.confirmed;return `<div class="grp"><div class="gn"><p class="n">${label}</p><p class="m">${g.enabled} ${key==='shared'?'casillas de área':'personas'} · ${g.enabled-g.confirmed} por confirmar · ${g.total-g.enabled} deshabilitados</p></div>${editButton(ready?'✓ Aprobado':'Aprobar grupo','approve-people:'+key,'sm '+(ready?'ok':''),ready)}${button('Ver detalle ›','group:'+key,'sm ghost')}</div>`;}).join('')}</div>`;
  }
  async function loadPeople(){const v=epoch,s=++searchEpoch,query=new URLSearchParams({group:group||'',search:personSearch,limit:25,offset:personPage*25});const result=await api(base()+'/detail/recipients?'+query);if(!current(v)||s!==searchEpoch||activeTab!=='recipients'||!group)return;
    $('#person-rows').innerHTML=result.items.map(p=>`<div class="row multi ${!p.enabled?'recipient-inactive':''}"><div><p class="n">${esc([p.first_name,p.last_name].filter(Boolean).join(' ')||p.name||p.shared_mailbox_label||p.email)}</p><p class="m">${esc(p.email)} · ${esc(p.area)}<br>${!p.enabled?'Deshabilitado · historial conservado':p.confirmed?'✓ Confirmado':'Por confirmar'}</p></div><div class="actions">${editable()?(p.enabled?button(p.confirmed?'✓ Aprobado':'Aprobar','approve-person:'+p.participant_id,'sm',p.confirmed)+button('Editar','edit-person:'+p.participant_id,'sm ghost')+button('Deshabilitar','toggle-person:'+p.participant_id,'sm ghost'):button('Reactivar','toggle-person:'+p.participant_id,'sm')):''}</div></div>`).join('')+(result.total?'':'<p class="empty">No hay destinatarios que coincidan.</p>')+`<div class="pagination"><span>${result.total?personPage*25+1:0}–${Math.min((personPage+1)*25,result.total)} de ${result.total}</span>${button('Anterior','person-prev','sm ghost',personPage===0)}<span>${personPage+1} / ${Math.max(1,Math.ceil(result.total/25))}</span>${button('Siguiente','person-next','sm',((personPage+1)*25>=result.total))}</div>`;
    root.peoplePage=result.items;
  }
  function wirePeopleSearch(){const input=$('#person-search');input.oninput=()=>{personSearch=input.value;personPage=0;clearTimeout(searchTimer);searchTimer=setTimeout(()=>loadPeople().catch(fail),180);};input.onsearch=input.oninput;loadPeople().catch(fail);}
  function scheduleView(){
  const c=state.campaign,plan=evaluation.plan;
  const title=new Date(year,month,1).toLocaleDateString('es-AR',{month:'long',year:'numeric'});
  const monthStart=new Date(Date.UTC(year,month,1)),offset=(monthStart.getUTCDay()+6)%7;
  const cells=Array.from({length:42},(_,i)=>{const d=new Date(Date.UTC(year,month,1-offset+i)),iso=d.toISOString().slice(0,10),rows=plan?.deliveries.filter(x=>x.date===iso)||[],holiday=evaluation.holidays[iso],close=data.dates.results_close_at;return `<button class="day ${iso>=c.start&&iso<=c.end?'inp':''} ${iso===c.start?'start':''} ${iso===c.end?'end':''} ${iso===close?'close':''} ${holiday?'holiday':''} ${iso===state.today?'today':''} ${d.getUTCMonth()!==month?'outside':''}" data-day="${iso}" aria-label="${pretty(iso)}${holiday?' · '+esc(holiday.name):''}${partner?'':' · '+rows.length+' envíos'}"><span class="date">${d.getUTCDate()}${holiday?' ★':''}</span><span class="day-label ${iso===c.start?'start-label':iso===c.end?'end-label':iso===close?'close-label':''}">${iso===c.start?'Inicio':iso===c.end?'Fin':iso===close?'Cierre':''}</span><span class="count">${rows.length?rows.length+' envíos'+(rows.every(r=>r.sent)?' ✓':''):''}</span></button>`;});
  return `<div class="card calendar-card"><div class="headrow"><h2>Programación</h2><div class="actions">${editButton('Editar programación','edit-schedule','sm')}${editButton(c.schedule_approved?'✓ Programación aprobada':'Aprobar programación','approve-schedule','primary sm',c.schedule_approved||!data.preferences?.programming_draft)}</div></div>${partner?'':'<p class="note">La franja marca la duración. Elegí un día para ver horas, correos y destinatarios.</p>'}${evaluation.schedule_error?`<p class="warning-box">${esc(evaluation.schedule_error)}</p>`:''}<div class="cal-top">${button('‹','month-prev','cal-nav')}<div class="mlabel">${title.charAt(0).toUpperCase()+title.slice(1)}</div>${button('›','month-next','cal-nav')}</div><div class="cal-wrap"><div class="cal"><div class="dow">LUN</div><div class="dow">MAR</div><div class="dow">MIÉ</div><div class="dow">JUE</div><div class="dow">VIE</div><div class="dow">SÁB</div><div class="dow">DOM</div>${cells.join('')}</div></div><div class="cal-legend"><span><i style="background:var(--green)"></i>Inicio</span><span><i style="background:var(--accent)"></i>Duración / envíos</span><span><i style="background:var(--red)"></i>Fin</span><span><i style="background:var(--blue)"></i>Cierre +${state.campaign.results_grace_hours??72} hs</span><span><i style="background:#a78bfa"></i>★ Feriado</span><span><i style="background:#eab308"></i>Hoy</span><span>✓ Enviado</span></div><div class="cal-info"><span><b>${dateLabel(c.start)} → ${dateLabel(c.end)}</b></span>${partner?'':`<span>Franja preferida <b>${c.window.join('–')}</b></span><span><b>${plan?.deliveries.length??'—'}</b> envíos previstos</span>`}<span>Hora de Argentina</span></div>${plan?.warnings?.length?`<p class="warning-box">${esc(plan.warnings[0])}</p>`:''}</div><div class="cal-pop" id="day-pop" role="region" aria-label="Detalle del día"></div>`;
}
function wireCalendar(){
  const pop=$('#day-pop');
  function show(target){const iso=target.dataset.day,rows=evaluation.plan?.deliveries.filter(d=>d.date===iso)||[],h=evaluation.holidays[iso];pop.innerHTML=`<button class="x" aria-label="Cerrar detalle del día" data-action="close-day">×</button><h4>${pretty(iso)}</h4>${h?`<p class="small" style="color:#a78bfa">★ ${esc(h.name)}</p><p class="note">Bancos y ARCA respetan su calendario de feriados. Las marcas digitales pueden enviar.</p>`:''}${rows.length?rows.map(r=>`<div class="s"><span class="t">${r.time}</span><div><b>${esc(r.subject)}</b><small>${esc(r.brand)} · ${esc(r.name)}</small><small>${esc(r.recipient)}</small></div><span class="ck">${r.sent?'✓':''}</span></div>`).join(''):'<p class="note">Sin envíos programados para este día.</p>'}`;pop.style.display='block';const box=target.getBoundingClientRect(),width=pop.offsetWidth,height=pop.offsetHeight;pop.style.left=Math.max(14,Math.min(innerWidth-width-14,box.left+box.width/2-width/2))+'px';pop.style.top=Math.max(12,Math.min(innerHeight-height-14,box.top-height-10))+'px';}
  $$('[data-day]').forEach(el=>{el.onclick=()=>{pop.dataset.pinned='true';show(el);};el.onmouseenter=()=>{if(pop.dataset.pinned!=='true')show(el);};el.onfocus=()=>{if(pop.dataset.pinned!=='true')show(el);};});
  $('#campaign-pane').onmouseleave=()=>{if(pop.dataset.pinned!=='true'&&!pop.matches(':hover'))pop.style.display='none';};
}

  function reviewView(){const c=state.campaign,n=counts(),checks=[['Datos de la campaña',!!c.name,`Nombre: ${esc(c.name)} · Dificultad: ${esc(c.difficulty||'Por definir')}`,'edit-campaign'],['Contenido',state.emails.length>0&&approvedCount()===state.emails.length,`${state.emails.length} correos · ${approvedCount()} aprobados`,'go:content'],['Destinatarios',n.enabled>0&&n.enabled===n.confirmed,`${n.enabled} habilitados · ${n.confirmed} confirmados`,'go:recipients'],['Programación',c.schedule_approved,`${dateLabel(c.start)} → ${dateLabel(c.end)} · ${c.window.join('–')} · cierre +${state.campaign.results_grace_hours??72} hs`,'go:schedule']];
    return `<div class="card"><h2>Revisión final · antes de enviar</h2><p class="note">Repasá las secciones antes de iniciar la campaña.</p>${checks.map(([title,ready,detail,action])=>`<div class="revsec ${ready?'':'pending'}"><div class="rh"><h4>${title}</h4>${chip(ready?'✓ Listo':'Pendiente',ready?'run':'prep')}${title==='Datos de la campaña'?editButton('Editar',action,'sm ghost'):button(editable()&&!ready?'Ir a corregir':'Ver',action,'sm ghost')}</div><div class="rb">${detail}</div></div>`).join('')}${canApprove()&&c.state==='prep'?`<div class="deci">${button('Aprobar e iniciar','start','primary',evaluation.blockers.length>0)}<span class="note">Se habilita con contenido aprobado, destinatarios confirmados y programación lista.</span></div>${evaluation.blockers.length?'<ul class="checks">'+evaluation.blockers.map(x=>'<li>○ '+esc(x)+'</li>').join('')+'</ul>':''}`:''}</div>`;
  }
  function resultsView(){if(state.campaign.state==='prep')return '<div class="card empty"><div class="empty-icon">▥</div><h3>Los resultados aparecen al iniciar</h3><p>Completá el contenido, los destinatarios y la programación. El informe se habilita cuando la campaña termina.</p></div>';
    const total=data.metrics?.total,rate=metric=>total?.rates.find(r=>r.population==='accepted'&&r.unit==='deliveries'&&r.metric===metric),open=rate('opened_unique'),click=rate('clicked_unique'),sent=open?.denominator??total?.accepted_deliveries??0;
    const rows=[['Enviados',sent],['Abiertos',open?.numerator??0],['Clics',click?.numerator??0]],weeks=new Map();
    for(const d of data.schedule.deliveries.filter(d=>d.sent)){const date=new Date(d.sent_at),day=(date.getUTCDay()+6)%7;date.setUTCDate(date.getUTCDate()-day);const key=date.toISOString().slice(0,10);weeks.set(key,(weeks.get(key)||0)+1);}
    const max=Math.max(1,...weeks.values());
    return `<div class="metric-grid">${[...rows,['Tasa de clic',click?.percent==null?'N/D':Number(click.percent).toLocaleString('es-AR')+'%']].map(([key,val])=>`<div class="metric"><span>${key}</span><b>${val}</b></div>`).join('')}</div><div class="chart-grid"><div class="card"><h2>Interacción con los correos</h2>${rows.map(([key,val])=>`<div class="bar-row"><span>${key}</span><div class="bar-track"><div class="bar-fill" data-ui-width="${sent?val/sent*100:0}"></div></div><b>${val}</b></div>`).join('')}<p class="note">Cohorte enviada · aperturas registradas o inferidas por clic.</p></div><div class="card"><h2>Envíos por semana</h2>${weeks.size?`<div class="weekly-bars">${[...weeks].sort().map(([key,n])=>`<div class="week-bar" data-ui-height="${n/max*95}"><b>${n}</b><span>${dateLabel(key)}</span></div>`).join('')}</div>`:'<p class="chart-empty">Todavía no hay envíos registrados.</p>'}</div></div>${areaResults()}<div class="card report-row"><div><h3>Informe de campaña</h3><p>${data.report_available?'El cierre de resultados está registrado. El informe está disponible.':'Disponible al finalizar la campaña y su ventana de resultados.'}</p></div>${button('↓ Descargar informe','download-report','primary',!data.report_available)}</div>`;
  }
  function dialog(title,body){$('#campaign-dialog-title').textContent=title;$('#campaign-dialog-body').innerHTML=body;$('dialog').showModal();}
  function closeDialog(){$('dialog')?.close();}
  function fail(error){if(error.name==='AbortError')return;const target=$('dialog[open] [data-form-error]');if(target){target.textContent=error.message;return;}message=error.message;if(data)render();else onError(error);}
  async function ensurePreferences(){if(data.preferences)return;await post('/detail/preferences',{expected_version:1,preferred_start:state.campaign.window[0],preferred_end:state.campaign.window[1]},'PUT');const next=await api(base()+'/detail');data.preferences=next.preferences;}
  // Same .pa-hold gesture as Administration and Partner, for the explicit bulk/final actions.
  function holdConfirmation(title,description){
    dialog(title,`<form><p>${esc(description)}</p><label>Observaciones (opcional)<textarea name="notes" rows="4" maxlength="2000"></textarea></label><div class="dialog-actions">${button('Cancelar','cancel','ghost')}<button type="button" class="button primary pa-hold">Mantené presionado 2 segundos</button></div></form>`);
    const d=$('dialog'),form=d.querySelector('form'),b=form.querySelector('.pa-hold'),input=form.querySelector('textarea');
    // The light palette aliases --orange-dark to --orange; keep the shared bar visible.
    b.style.setProperty('--orange-dark','var(--accent2)');
    const status=document.createElement('p');status.className='pa-hold-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');b.parentElement.before(status);
    const ac=new AbortController(),options={signal:ac.signal};let pressed=false,ticket=0,frame=0,confirmed=false;
    d.returnValue='';
    function cancel(){pressed=false;ticket++;cancelAnimationFrame(frame);b.style.setProperty('--hold','0%');status.textContent='';}
    function begin(){
      if(pressed||confirmed||b.disabled||!d.open||!form.reportValidity())return;
      pressed=true;const n=++ticket,began=performance.now();status.textContent='Seguí presionando para confirmar';
      function tick(now){
        if(!pressed||ticket!==n||!d.open)return;
        const progress=Math.min(1,(now-began)/2000);b.style.setProperty('--hold',(progress*100)+'%');
        if(progress<1){frame=requestAnimationFrame(tick);return;}
        confirmed=true;pressed=false;b.disabled=true;status.textContent='Confirmado';d.close('confirmed');
      }frame=requestAnimationFrame(tick);
    }
    b.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();b.focus();b.setPointerCapture(e.pointerId);begin();},options);
    for(const type of ['pointerup','pointercancel','lostpointercapture','blur'])b.addEventListener(type,cancel,options);
    b.addEventListener('pointermove',e=>{const r=b.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)cancel();},options);
    b.addEventListener('keydown',e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();if(!e.repeat)begin();}},options);
    b.addEventListener('keyup',e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();cancel();}},options);
    form.addEventListener('input',cancel,options);form.addEventListener('submit',e=>e.preventDefault(),options);
    document.addEventListener('pointerdown',e=>{if(e.target!==b)cancel();},options);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)cancel();},options);
    window.addEventListener('blur',cancel,options);input.focus();
    return new Promise(resolve=>d.addEventListener('close',()=>{const notes=confirmed&&d.returnValue==='confirmed'?input.value.trim():null;cancel();ac.abort();resolve(notes);},{once:true}));
  }
  async function confirmation(title,description,apply,hold=false){const v=epoch;const notes=await (hold?holdConfirmation(title,description):ask({title,description,label:'Observaciones (opcional)'}));if(notes===null||!current(v))return;await apply(notes);if(current(v)){message='El cambio quedó guardado en PostgreSQL.';await refresh(v);}}
  async function peopleAll(kind){const items=[];for(let offset=0;;offset+=100){const page=await api(base()+'/detail/recipients?'+new URLSearchParams({limit:100,offset,group:kind==='all'?'':kind}));items.push(...page.items);if(offset+100>=page.total)break;}return items;}
  function peopleEditor(person){if(!editable())return;const p=person||{};dialog(person?'Editar destinatario':'Agregar destinatario',`<form id="campaign-person-form"><div class="form-grid"><label>Nombre<input name="first_name" required maxlength="100" value="${esc(p.first_name||p.name)}"></label><label>Apellido<input name="last_name" maxlength="100" value="${esc(p.last_name)}"></label><label>Correo<input name="email" type="email" required value="${esc(p.email)}"></label><label>Área<input name="area" required maxlength="120" value="${esc(p.area)}"></label><label>Cargo<input name="role" maxlength="120" value="${esc(p.role||'Integrante del equipo')}"></label><label>Sede<select name="site_id">${data.sites.map(s=>`<option value="${esc(s.id)}" ${s.id===p.site_id?'selected':''}>${esc(s.name)}</option>`).join('')}</select></label><label>Tipo<select name="recipient_type"><option value="individual">Persona</option><option value="shared_mailbox" ${p.recipient_type==='shared_mailbox'?'selected':''}>Casilla de área</option></select></label><label>Nombre de casilla de área<input name="shared_mailbox_label" value="${esc(p.shared_mailbox_label)}"></label><label>Alcance de casilla<select name="shared_mailbox_usage_scope">${[['single_area','Un área'],['multiple_areas','Varias áreas'],['organization','Toda la organización']].map(([v,l])=>`<option value="${v}" ${p.shared_mailbox_usage_scope===v?'selected':''}>${l}</option>`).join('')}</select></label><label>Usuarios estimados de casilla<input name="shared_mailbox_estimated_users" type="number" min="1" max="1000" value="${esc(p.shared_mailbox_estimated_users||1)}"></label></div><label><input name="consent_confirmed" type="checkbox" required> Confirmo que la empresa autoriza este destinatario.</label><p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cancelar','cancel','ghost')}<button type="submit" class="btn primary">Guardar destinatario</button></div></form>`);
    $('#campaign-person-form').onsubmit=async e=>{e.preventDefault();const form=e.target,submit=form.querySelector('[type=submit]');submit.disabled=true;try{const values=Object.fromEntries(new FormData(form));values.expected_version=p.version||1;values.consent_confirmed=true;values.shared_mailbox_estimated_users=Number(values.shared_mailbox_estimated_users);if(values.recipient_type==='individual'){values.shared_mailbox_label=null;values.shared_mailbox_usage_scope=null;values.shared_mailbox_estimated_users=null;}await ensurePreferences();await post('/detail/recipients'+(person?'/'+p.participant_id:''),values,person?'PUT':'POST');closeDialog();await refresh();}catch(error){fail(error);}finally{submit.disabled=false;}};
  }
  function scheduleEditor(){if(!editable())return;const c=state.campaign,draft=data.preferences?.programming_draft,selected=new Set(draft?.email_ids||state.emails.map(e=>e.id));
    dialog('Editar programación',`<form id="campaign-programming-form"><div class="form-grid"><label>Inicio<input type="date" name="allowed_start_date" required value="${esc(c.start)}"></label><label>Fin<input type="date" name="allowed_end_date" required value="${esc(c.end)}"></label><label>Desde (Argentina)<input type="time" name="preferred_start" required min="07:00" max="23:00" value="${c.window[0]}"></label><label>Hasta (Argentina)<input type="time" name="preferred_end" required min="07:00" max="23:00" value="${c.window[1]}"></label></div><p class="note">Inicio a partir de una semana desde la aprobación y al menos cinco días de lunes a viernes. La franja se recuerda para la empresa.</p><h3>Correos incluidos</h3><div class="selection-list">${state.emails.map(e=>`<label><input type="checkbox" name="email_ids" value="${e.id}" ${selected.has(e.id)?'checked':''}> ${esc(e.name)} <small>${e.approved?'Aprobado':'Revisión pendiente'}</small></label>`).join('')||'<p>Agregá contenido antes de programar.</p>'}</div><p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cancelar','cancel','ghost')}<button type="submit" class="btn primary" ${state.emails.length?'':'disabled'}>Guardar programación</button></div></form>`);
    $('#campaign-programming-form').onsubmit=async event=>{event.preventDefault();const form=event.target,fd=new FormData(form),submit=form.querySelector('[type=submit]');submit.disabled=true;try{await ensurePreferences();await post('/detail/programming',{expected_version:data.preferences.version,allowed_start_date:fd.get('allowed_start_date'),allowed_end_date:fd.get('allowed_end_date'),preferred_start:fd.get('preferred_start'),preferred_end:fd.get('preferred_end'),email_ids:fd.getAll('email_ids'),randomization_seed:resource.id+':operator'},'PUT');closeDialog();month=new Date(fd.get('allowed_start_date')+'T12:00:00').getMonth();year=new Date(fd.get('allowed_start_date')+'T12:00:00').getFullYear();message='Programación guardada. Falta revisarla y aprobarla.';await refresh();}catch(error){fail(error);}finally{submit.disabled=false;}};
  }
  async function approveSchedule(){const v=epoch;const preview=await post('/detail/programming/preview',{});if(!current(v))return;const plan=preview.preview.schedule,rows=plan.items||[];dialog('Revisar y aprobar programación',`<p>${rows.length} envíos previstos. Confirmar registra la agenda; el inicio requiere la revisión final.</p><div style="max-height:35vh;overflow:auto">${rows.map(r=>`<div class="row"><div><p class="n">${esc(state.emails.find(e=>e.id===r.email_id)?.name||'Correo')}</p><p class="m">${esc(r.local_date)} · ${esc(r.scheduled_at?.slice(11,16))} · ${esc(r.recipient?.address||r.participant_id)}</p></div></div>`).join('')}</div><p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cancelar','cancel','ghost')}${button('Aprobar programación','confirm-programming','primary')}</div>`);
    $('[data-action=confirm-programming]').onclick=async event=>{event.stopPropagation();event.target.disabled=true;try{await post('/detail/programming/approve',{expected_version:preview.version,preview_hash:preview.preview_hash,idempotency_key:crypto.randomUUID(),confirmation:'APROBAR PROGRAMACION'});closeDialog();message='Programación aprobada y persistida.';await refresh(v);}catch(error){fail(error);}finally{event.target.disabled=false;}};
  }
  async function editCampaign(){const v=epoch,s=await api(base()+'/settings');if(!current(v))return;dialog('Editar campaña',`<form id="campaign-settings-form"><label>Nombre<input name="name" maxlength="240" required value="${esc(s.name)}"></label><label>Dificultad<select name="difficulty">${['baja','media','alta'].map(d=>`<option ${s.difficulty===d?'selected':''}>${d}</option>`).join('')}</select></label><label>Objetivo<textarea name="campaign_goal" maxlength="1200">${esc(s.campaign_goal)}</textarea></label><p class="note">Para cambiar fechas y correos, usá Editar programación.</p><p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cancelar','cancel','ghost')}<button class="btn primary" type="submit">Guardar campaña</button></div></form>`);$('#campaign-settings-form').onsubmit=async event=>{event.preventDefault();const submit=event.target.querySelector('[type=submit]');submit.disabled=true;try{await post('/settings',{...Object.fromEntries(new FormData(event.target)),start_date:s.start_date,end_date:s.end_date,expected_updated_at:s.updated_at},'PUT');closeDialog();await refresh(v);}catch(error){fail(error);}finally{submit.disabled=false;}};}
  async function act(action,target){if(action.startsWith('go:')){navigate(action.slice(3));return;}if(action==='cancel'){closeDialog();return;}if(action==='audit'){location.hash='#/activity?'+new URLSearchParams({organization:resource.organization_id,campaign:resource.id});return;}
    if(action==='exceptions'||action==='all-emails'){exceptionsOnly=action==='exceptions';render();return;}
    if(action.startsWith('email:')){onEmail(state.emails.find(e=>e.id===action.slice(6)),resource);return;}
    if(action.startsWith('draft:')){await legacyDraft(action.slice(6));return;}
    if(action.startsWith('group:')){group=action.slice(6);personPage=0;personSearch='';render();return;}
    if(action==='groups'){group=null;render();return;}
    if(action==='person-prev'||action==='person-next'){personPage+=action==='person-prev'?-1:1;await loadPeople();return;}
    if(action==='month-prev'||action==='month-next'){month+=action==='month-prev'?-1:1;if(month<0){month=11;year--;}if(month>11){month=0;year++;}render();return;}
    if(action==='close-day'){$('#day-pop').style.display='none';delete $('#day-pop').dataset.pinned;return;}
    if(action==='download-partner-report'&&partner&&data.report_available)return partner.download(resource,'partner');
    if(action==='download-report'){if(!data.report_available)return;if(partner)return partner.download(resource,'hooklight');const response=await api(base()+'/report.pdf');const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='informe-campana.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);return;}
    if(action==='batch'){if(!canApprove())return;dialog('Aprobar correos validados',`<p>${batch.eligible.length} validados · ${batch.exceptions.length} excepciones que conservan revisión individual.</p><h3>Muestra del lote</h3>${batch.samples.map(s=>`<div><h4>${esc(s.name)}</h4><iframe sandbox title="Muestra de correo validado" data-batch-sample="${s.email_id}" class="email-preview"></iframe></div>`).join('')}<p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cancelar','cancel','ghost')}${button('Aprobar lote','confirm-batch','primary')}</div>`);
      for(const s of batch.samples){const frame=$(`[data-batch-sample="${s.email_id}"]`);HooklightInertPreview.mount(frame,s.artifacts[0]?.content.html_body||'');}
      $('[data-action=confirm-batch]').onclick=async event=>{event.stopPropagation();event.target.disabled=true;try{await post('/batch-review',{idempotency_key:crypto.randomUUID(),preview_hash:batch.preview_hash,confirmation:'APROBAR VALIDADOS',notes:''});closeDialog();await refresh();}catch(error){fail(error);}finally{event.target.disabled=false;}};return;}
    if(action==='start'){if(!canApprove()||evaluation.blockers.length)return;const v=epoch,preview=await post('/execution/preview',{});if(!current(v))return;await confirmation('Aprobar e iniciar','Confirma la aprobación humana y habilita la campaña según la programación vigente.',async notes=>{const payload={};for(const key of ['schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash'])payload[key]=preview[key];await post('/activate',{...payload,idempotency_key:crypto.randomUUID(),confirmation:'ACTIVAR',notes});},true);return;}
    if(!editable())return;
    if(action==='new-email'){await ensurePreferences();onNewEmail(resource);return;}if(action==='edit-campaign'){await editCampaign();return;}if(action==='edit-schedule'){scheduleEditor();return;}if(action==='approve-schedule'){await approveSchedule();return;}
    if(action==='new-person'){peopleEditor();return;}if(action.startsWith('edit-person:')){peopleEditor(root.peoplePage?.find(p=>p.participant_id===action.slice(12)));return;}
    if(action.startsWith('approve-people:')){const kind=action.slice(15);await confirmation(kind==='all'?'Aprobar todos los destinatarios':'Aprobar grupo','Confirmá que revisaste los destinatarios habilitados de este grupo.',async()=>{await ensurePreferences();const rows=(await peopleAll(kind)).filter(p=>p.enabled&&!p.confirmed);if(rows.length)await post('/detail/recipients-approval',{expected_versions:Object.fromEntries(rows.map(p=>[p.participant_id,p.version]))});},kind==='all');return;}
    if(action.startsWith('approve-person:')||action.startsWith('toggle-person:')){const id=action.split(':')[1],p=root.peoplePage.find(p=>p.participant_id===id),decision=action.startsWith('approve')?'approve':p.enabled?'disable':'reactivate';await confirmation(({approve:'Aprobar destinatario',disable:'Deshabilitar destinatario',reactivate:'Reactivar destinatario'})[decision],p.email,async()=>{await ensurePreferences();await post('/detail/recipients/'+id+'/decision',{expected_version:p.version,action:decision});});return;}
    if(action==='finish'){await confirmation('Terminar campaña','Se detendrán los envíos pendientes. El historial se conserva y el informe requiere el cierre de resultados.',notes=>post('/detail/finish',{expected_updated_at:data.campaign.updated_at,reason:notes||'Finalizada por el operador'}),true);return;}
    if(action==='delete'){const v=epoch,notes=await ask({title:'Eliminar campaña',description:'Solo se puede eliminar una campaña vacía, sin contenido ni historial.',label:'Observaciones (opcional)'});if(notes===null||!current(v))return;await post('/detail/delete',{expected_updated_at:data.campaign.updated_at});location.hash='#/campaigns';}
  }
  async function legacyDraft(id){const result=await api(base()+'/drafts'),draft=result.items.find(d=>d.id===id);if(!draft)throw Error('El borrador ya no está disponible.');dialog('Contenido del borrador',`<h3>${esc(draft.subject)}</h3><p>${esc(draft.scenario)}</p><iframe sandbox title="Correo del borrador" class="email-preview" id="legacy-mail-preview"></iframe><iframe sandbox title="Landing del borrador" class="email-preview" id="legacy-landing-preview"></iframe><p class="note">${esc((draft.validation_warnings||[]).join(' · '))}</p><p data-form-error class="error" role="alert"></p><div class="dialog-actions">${button('Cerrar','cancel','ghost')}${canApprove()&&draft.approval_status!=='approved'?button('Aprobar correo','legacy-approve','primary'):''}</div>`);HooklightInertPreview.mount($('#legacy-mail-preview'),draft.html_body);HooklightInertPreview.mount($('#legacy-landing-preview'),draft.landing_html);const approve=$('[data-action=legacy-approve]');if(approve)approve.onclick=async event=>{event.stopPropagation();approve.disabled=true;try{await post('/drafts/review',{draft_ids:[id],action:'approve',notes:'Revisión individual desde Contenido'});closeDialog();await refresh();}catch(error){fail(error);}finally{approve.disabled=false;}};}
  return {mount,reset};
}
