/* Theme preference is presentation only, independent of the authenticated user. */
(function() {
  if(typeof document==='undefined'||document.currentScript?.hasAttribute('data-shared-navigation'))return;
  const key='hooklight_operator_theme',root=document.documentElement;
  let theme='dark';
  try {const saved=localStorage.getItem(key);if(saved==='light'||saved==='dark')theme=saved;} catch(_) {}
  function apply(value) {
    theme=value;root.dataset.theme=value;root.style.colorScheme=value;
    const button=document.getElementById('theme-toggle');
    if(!button)return;
    const label=value==='dark'?'Activar tema claro':'Activar tema oscuro';
    button.setAttribute('aria-label',label);button.title=label;
    button.querySelector('[data-theme-sun]').toggleAttribute('hidden',value!=='dark');
    button.querySelector('[data-theme-moon]').toggleAttribute('hidden',value!=='light');
  }
  apply(theme);
  document.addEventListener('DOMContentLoaded',()=>{
    const banner=document.getElementById('environment-banner');
    const header=document.querySelector('.topbar');
    if(!banner||!header)return;
    apply(theme);
    document.addEventListener('error',event=>{if(event.target.matches?.('.organization-avatar img'))event.target.hidden=true;},true);
    const measure=()=>{root.style.setProperty('--mode-bar-height','0px');root.style.setProperty('--operator-header-height',`${header.offsetHeight||56}px`);};
    new ResizeObserver(measure).observe(banner);new ResizeObserver(measure).observe(header);measure();
    let checking=false;
    async function mode(){
      if(checking)return;checking=true;
      try {
        const response=await fetch('/health/ready',{cache:'no-store',signal:AbortSignal.timeout(10000)});
        const report=await response.json();
        const transport=report.environment?report.email_transport:'unknown',local=report.environment==='local';
        banner.dataset.mode=transport==='mailgun'?(local?'local_live_test':'production'):transport==='mailpit'?'local_safe':'unknown';
        banner.innerHTML='<span class="delivery-label">Modo de envío</span><strong></strong><small>Se cambia en Administración → Configuración.</small>';
        banner.querySelector('strong').textContent=transport==='mailpit'?'Mailpit (seguro)':transport==='mailgun'?'Mailgun (envíos reales)':'Transporte sin confirmar';
      }catch(_){banner.dataset.mode='unknown';banner.textContent='Modo de envío sin confirmar — no se pudo consultar el entorno';}
      finally{checking=false;document.querySelectorAll('[data-home-transport]').forEach(node=>node.textContent=banner.dataset.mode==='local_safe'?'Envíos en Mailpit (seguro)':['local_live_test','production'].includes(banner.dataset.mode)?'Envíos reales con Mailgun':'Modo de envío sin confirmar');measure();}
    }
    mode();setInterval(mode,30000);window.addEventListener('focus',mode);
    document.getElementById('theme-toggle').addEventListener('click',()=>{
      apply(theme==='dark'?'light':'dark');
      try {localStorage.setItem(key,theme);} catch(_) {}
    });
  },{once:true});
  window.addEventListener('storage',event=>{if(event.key===key)apply(event.newValue==='light'?'light':'dark');});
})();

/* B13: one route and one authorized resolver for every entry point. */
(function(root) {
  const plural = {organization:'organizations',campaign:'campaigns',email:'emails',revision:'revisions',intake:'intakes',request:'requests'};
  const sections = new Set(['overview','intakes','drafts','schedule','monitoring','live','academy','audit','guard']);
  function route(hash) {
    const productRoute=typeof HooklightProducts!=='undefined'?HooklightProducts.route(hash):null;
    if(productRoute)return productRoute;
    const [path, query=''] = hash.replace(/^#/, '').split('?');
    const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
    const params = new URLSearchParams(query);
    const requestedTab = params.get('tab') || '';
    const tab = requestedTab === 'summary' && ((parts.length === 2 && parts[0] === 'campaigns') || (parts.length === 4 && parts[0] === 'organizations' && parts[2] === 'campaigns')) ? '' : requestedTab;
    const stage=params.get('stage');if(stage&&!['config','emails','schedule'].includes(stage))throw new Error('Ruta inválida');
    if(parts.length===2&&parts[0]==='local'&&parts[1]==='authorized-tests')return {view:'authorized-tests'};
    if (tab && !sections.has(tab) && !['content','history','recipients','review','problem'].includes(tab) && !(parts.length===2&&parts[0]==='organizations'&&tab==='receipts')) throw new Error('Ruta inválida');
    if (!parts.length) return {view:'hub'};
    if (parts[0] === 'global' && parts.length === 1) return {view:'home'};
    if (parts.length === 1 && ['organizations','campaigns','activity','review','pending','search','intakes','metrics','recipients','local','live','administration'].includes(parts[0])) return {view:parts[0],...(params.has('q')?{query:params.get('q')}:{}),...(params.has('state')?{state:params.get('state')}:{}),...(params.has('type')?{type:params.get('type')}:{}),...(params.has('reason')?{reason:params.get('reason')}:{}),...(params.has('sub')?{sub:params.get('sub')}:{}),...(params.has('correction')?{correction:params.get('correction')}:{}),...(params.has('page')?{page:params.get('page')}:{} )};
    if (parts[0] === 'sections' && parts.length === 2 && sections.has(parts[1])) return {view:'section',tab:parts[1]};
    const expected = ['organizations','campaigns','emails','revisions'];
    if (parts.length >= 4 && parts.length % 2 === 0 && parts.length <= 8 && parts.filter((_,i)=>i%2===0).every((p,i)=>p===expected[i])) {
      const kind = Object.keys(plural).find(k=>plural[k]===parts.at(-2));
      return {view:'resource',kind,id:parts.at(-1),tab,organization_id:parts[1],campaign_id:parts.length>4?parts[3]:undefined,email_id:parts.length>6?parts[5]:undefined,...(stage?{stage}:{})};
    }
    const kind = Object.keys(plural).find(k=>plural[k]===parts[0]);
    if (kind && parts.length===2) return {view:'resource',kind,id:parts[1],tab,...(params.get('create')==='campaign'?{create:true}:{}),...(stage?{stage}:{})};
    throw new Error('Ruta inválida');
  }
  function href(resource, tab='') {
    if (!plural[resource.kind] || !resource.id) throw new Error('Referencia inválida');
    return `#/${plural[resource.kind]}/${encodeURIComponent(resource.id)}${tab?'?tab='+encodeURIComponent(tab):''}`;
  }
  function human(resource) {
    const name = String(resource.name || '').trim();
    const technical = !name || /^(campaign|live|intake|qa|scenario)-[a-f\d-]{8,}/i.test(name) || /^QA-live-(?:[a-f\d-]{8,}|x{4,})$/i.test(name) || /^HOOKLIGHT LIVE TEST LOCAL\s*[·-]\s*[a-f\d-]{8,}/i.test(name) || /^[a-f\d]{8}-[a-f\d-]{27,}$/i.test(name);
    if(resource.kind==='revision') return `Versión ${resource.metadata?.number || 'anterior'}`;
    return technical ? ({organization:'Organización anterior sin nombre',campaign:'Campaña anterior sin nombre',email:'Correo anterior sin título',intake:'Solicitud'}[resource.kind]) : name;
  }
  const activityTypes={
    organization_approved:['Organización aprobada','check','success'],
    organization_correction_requested:['Corrección de organización solicitada','edit','warning'],
    organization_rejected:['Organización rechazada','reject','error'],
    organization_created:['Organización creada','organization','success'],
    organization_profile_edited:['Perfil de la organización editado','edit','info'],
    organization_archive:['Organización archivada','archive','warning'],
    organization_restore:['Organización restaurada','restore','success'],
    organization_trash:['Organización movida a la antigua Papelera','archive','warning'],
    organization_purge:['Organización oculta por la baja anterior del panel','archive','warning'],
    campaign_created:['Campaña creada','campaign','success'],
    campaign_deleted:['Campaña eliminada','trash','error'],
    campaign_preferences_updated:['Preferencias de campaña actualizadas','edit','info'],
    campaign_programming_edited:['Programación de campaña editada','calendar','info'],
    campaign_started:['Campaña iniciada','play','success'],
    campaign_completed:['Campaña finalizada','check','success'],
    campaign_automatically_prepared:['Campaña preparada para revisión','document','info'],
    campaign_automatic_draft_reused:['Campaña existente vinculada a la aprobación','campaign','info'],
    campaign_settings_updated:['Configuración de campaña actualizada','edit','info'],
    create_email:['Correo creado','email','success'],
    generate_revision:['Versión generada','document','info'],
    edit_revision:['Versión editada','edit','info'],
    approve_revision:['Versión aprobada','check','success'],
    reject_revision:['Versión rechazada','reject','error'],
    request_correction:['Cambios solicitados','edit','warning'],
    revision_reviewed:['Contenido revisado','document','warning'],
    replace_recipients:['Destinatarios actualizados','people','info'],
    select_execution:['Contenido seleccionado para envío','select','info'],
    deselect_execution:['Selección de envío retirada','select','warning'],
    confirm_schedule:['Programación confirmada','calendar','info'],
    activate_manifest_execution:['Envío de campaña habilitado','play','success'],
    campaign_activation_authorized:['Activación autorizada','play','success'],
    campaign_deactivated:['Campaña pausada','pause','warning'],
    campaign_results_closed_successfully:['Resultados cerrados','report','success'],
    'individual_report.generated':['Informes individuales generados','report','success'],
    campaign_drafts_generated:['Borradores generados','document','info'],
    campaign_drafts_approved:['Borradores aprobados','check','success'],
    campaign_drafts_rejected:['Borradores rechazados','reject','error'],
    campaign_drafts_correction_requested:['Cambios en borradores solicitados','edit','warning'],
    campaign_draft_corrected:['Borrador de correo corregido','edit','info'],
    rename_organization:['Organización renombrada','edit','info'],
    rename_campaign:['Campaña renombrada','edit','info'],
    rename_email:['Correo renombrado','edit','info'],
    intake_approved:['Solicitud aprobada','check','success'],
    intake_rejected:['Solicitud rechazada','reject','error'],
    intake_correction_requested:['Cambios en solicitud solicitados','edit','warning'],
    simulation_request_edited:['Solicitud de simulación editada','edit','info'],
    institutional_request_linked:['Solicitud vinculada a la empresa','organization','info'],
    system_approved:['Sistema aprobado','check','success'],
    system_rejected:['Sistema rechazado','reject','error'],
    system_correction_requested:['Cambios en sistema solicitados','edit','warning'],
    live_test_created_without_sending:['Prueba creada','flask','info'],
    live_test_content_approved_no_send:['Contenido de prueba aprobado','check','success'],
    live_test_client_session_opened:['Sesión de prueba abierta','flask','info'],
    live_test_single_recipient_authorized:['Destinatario de prueba autorizado','people','info'],
    live_test_send_explicitly_confirmed:['Envío de prueba confirmado','email','info'],
    local_real_execution_requested:['Envío de prueba solicitado','play','info'],
    phishing_researched:['Investigación completada','search','info'],
    brand_catalog_import:['Catálogo de sistemas importado','document','info'],
    workbook_conflict_resolved:['Versión elegida para sincronizar','select','info'],
    local_admin_bootstrap:['Cuenta de administración configurada','people','info'],
    individual_detail_viewed:['Datos de la solicitud consultados','eye','info'],
    guard_enabled:['Guard habilitado para analizar correos','shield','success'],
    guard_disabled:['Guard deshabilitado para analizar correos','shield','warning'],
  };
  function activity(item){
    const r=item.resource,action=typeof item.action==='string'?item.action:'',facts=item.event_context||{};
    // The audit target determines what changed; a campaign link can be only its parent.
    const kind=({organization:'organization',campaign:'campaign',campaign_email:'email',campaign_email_revision:'revision',campaign_draft:'draft',company_system:'system',intake_submission:'intake',campaign_execution_selection:'campaign',campaign_manifest_schedule:'campaign',guard_authorization:'guard',app_user:'account',brand_catalog:'catalog'})[item.resource_type]||r?.kind;
    let [label,icon,tone]=activityTypes[action]||[`Acción registrada${{organization:' en la organización',campaign:' en la campaña',email:' en el correo',revision:' en una versión',draft:' en un borrador',system:' en un sistema',intake:' en una solicitud',guard:' en Guard',account:' en una cuenta',catalog:' en el catálogo'}[kind]||' en el sistema'}`,({organization:'organization',campaign:'campaign',email:'email',revision:'document',draft:'document',system:'system',intake:'intake',guard:'shield',account:'people',catalog:'document'})[kind]||'document','info'];
    const organization=item.organization_name||r?.organization_name||'Empresa sin nombre disponible';
    let name=r&&kind===r.kind?(kind==='revision'?human({kind:'email',name:r.metadata?.email_name||String(r.name||'').replace(/\s*·\s*(Revisión|Versión)\s+\d+$/i,'')}):human(r)):'';
    let subject=kind==='organization'?'':name;
    let before=label+(subject?' · ':''),after='';
    const templates={
      campaign_created:['Campaña ',' creada'],create_email:['Correo ',' creado'],
      campaign_deleted:['Campaña ',' eliminada'],
      campaign_preferences_updated:['Preferencias de la campaña ',' actualizadas'],
      campaign_programming_edited:['Programación de la campaña ',' editada'],
      simulation_request_edited:['Solicitud de simulación ',' editada'],
      replace_recipients:['Destinatarios del correo ',' actualizados'],
      select_execution:kind==='email'?['Contenido del correo ',' seleccionado para envío']:['Selección de envío de la campaña ',' confirmada'],
      deselect_execution:['Selección de envío de la campaña ',' retirada'],
      confirm_schedule:['Programación de la campaña ',' confirmada'],
      activate_manifest_execution:['Envío de la campaña ',' habilitado'],
      campaign_activation_authorized:['Activación de la campaña ',' autorizada'],
      campaign_deactivated:['Campaña ',' pausada'],
      campaign_results_closed_successfully:['Resultados de la campaña ',' cerrados'],
      campaign_drafts_generated:['Borradores de la campaña ',' generados'],
      campaign_drafts_approved:['Borradores de la campaña ',' aprobados'],
      campaign_drafts_rejected:['Borradores de la campaña ',' rechazados'],
      campaign_drafts_correction_requested:['Cambios solicitados en borradores de la campaña ',''],
      rename_campaign:['Campaña ',' renombrada'],rename_email:['Correo ',' renombrado'],
      live_test_created_without_sending:['Prueba de la campaña ',' creada'],
      live_test_content_approved_no_send:['Contenido de prueba de la campaña ',' aprobado'],
      live_test_client_session_opened:['Sesión de prueba de la campaña ',' abierta'],
      live_test_single_recipient_authorized:['Destinatario de prueba de la campaña ',' autorizado'],
      live_test_send_explicitly_confirmed:['Envío de prueba de la campaña ',' confirmado'],
      local_real_execution_requested:['Envío de prueba de la campaña ',' solicitado'],
      phishing_researched:['Investigación para el correo ',' completada'],
    };
    if(subject&&templates[action]){[before,after]=templates[action];}
    if(kind==='revision'){
      const version=Number.isInteger(r?.metadata?.number)&&r.metadata.number>0?`Versión ${r.metadata.number}`:'Versión';
      const result={generate_revision:'generada',edit_revision:'editada',approve_revision:'aprobada',reject_revision:'rechazada',revision_reviewed:'revisada'}[action];
      if(result){before=subject?`${version} del correo `:`${version} ${result}`;after=subject?` ${result}`:'';}
      if(action==='request_correction'){before=`Cambios solicitados para la ${version.toLowerCase()}${subject?' del correo ':''}`;}
    }
    if(['rename_organization','rename_campaign'].includes(action)&&typeof facts.previous_name==='string'&&typeof facts.name==='string'){
      before=(action==='rename_organization'?'Organización':'Campaña')+' renombrada · ';subject=facts.previous_name+' → '+facts.name;after='';
    }
    const number=key=>Number.isInteger(facts[key])&&facts[key]>=0?facts[key]:null;
    const recipients=number('recipient_count');
    if(action==='replace_recipients'&&recipients!==null){after+=recipients===0?' · lista vacía':` · ${recipients} ${recipients===1?'destinatario':'destinatarios'}`;if(recipients===0)tone='warning';}
    const drafts=action==='campaign_drafts_generated'?number('persisted'):number('draft_count');
    if(action.startsWith('campaign_drafts_')&&drafts!==null){
      if(drafts===0){label=action==='campaign_drafts_generated'?'Generación de borradores sin cambios':'Revisión de borradores sin cambios';before=label+(subject?' · ':'');after='';tone='info';}
      else after+=` · ${drafts} ${drafts===1?'borrador':'borradores'}`;
    }
    if(action==='brand_catalog_import'&&number('systems_for_organization')!==null)after+=` · ${facts.systems_for_organization} ${facts.systems_for_organization===1?'sistema':'sistemas'}`;
    if(action==='campaign_results_closed_successfully'&&number('stopped_deliveries')>0)after+=` · ${facts.stopped_deliveries} ${facts.stopped_deliveries===1?'envío detenido':'envíos detenidos'}`;
    if(action==='workbook_conflict_resolved'&&['excel','database'].includes(facts.choice)){before=facts.choice==='excel'?'Versión de Excel elegida para sincronizar':'Versión del panel elegida para sincronizar';subject='';after='';}
    // Emphasize only authored action text; a resource name may contain these same words.
    const actionParts=text=>text.split(/(\b(?:sin cambios|lista vacía|iniciad[oa]s?|finalizad[oa]s?|preparad[oa]s?|eliminada definitivamente|eliminad[oa]s?|movida a la antigua Papelera|oculta por la baja anterior|movida a papelera|cread[oa]s?|archivad[oa]s?|restaurad[oa]s?|generad[oa]s?|editad[oa]s?|aprobad[oa]s?|rechazad[oa]s?|solicitad[oa]s?|revisad[oa]s?|actualizad[oa]s?|seleccionad[oa]s?|retirad[oa]s?|confirmad[oa]s?|habilitad[oa]s?|autorizad[oa]s?|pausad[oa]s?|cerrad[oa]s?|corregid[oa]s?|renombrad[oa]s?|vinculad[oa]s?|abiert[oa]s?|completad[oa]s?|importad[oa]s?|elegid[oa]s?|configurad[oa]s?|consultad[oa]s?|deshabilitad[oa]s?|registrad[oa]s?)\b)/gi).map((text,index)=>({type:index%2?'action':'text',text})).filter(part=>part.text);
    const parts=[...actionParts(before),...(subject?[{type:'subject',text:'«'+subject+'»'}]:[]),...actionParts(after)];
    return {label,icon,tone,subject,before,after,detail:organization,parts};
  }
  function homeAlert(items,hasMore=false){
    const uncertain=items.filter(item=>item.reason==='live_test_attention'&&['failed_or_uncertain','accepted_unconfirmed'].includes(item.state));
    if(uncertain.length)return {tone:'error',title:'Hay un envío con resultado incierto',detail:'Revisá su estado antes de continuar.'};
    if(items.length||hasMore)return {tone:'warning',title:'Hay asuntos por revisar',detail:`${items.length}${hasMore?'+':''} ${items.length===1&&!hasMore?'pendiente requiere':'pendientes requieren'} tu atención.`};
    return null;
  }
  function activityDayKey(date) {
    return Number.isFinite(date.getTime())?`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`:'';
  }
  function activityDate(value,now=new Date()) {
    const date=new Date(value);
    if(!value||!Number.isFinite(date.getTime()))return {key:'',label:'Fecha no disponible',exact:''};
    const key=activityDayKey(date);
    // Compare calendar days, including daylight-saving transitions, rather than elapsed hours.
    const calendar=d=>Date.UTC(d.getFullYear(),d.getMonth(),d.getDate());
    const days=Math.round((calendar(now)-calendar(date))/86400000);
    const full=date.toLocaleDateString('es-AR',{day:'numeric',month:'long',year:'numeric'});
    return {key,label:days===0?'Hoy':days===1?'Ayer':days>1&&days<=14?`Hace ${days} días`:full,
      full,exact:date.toLocaleString('es-AR',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',timeZoneName:'short'})};
  }
  const activityGroups={organizations:'Organizaciones',requests:'Solicitudes',content:'Campañas y contenido',reviews:'Revisiones y decisiones',execution:'Programación y envíos',access:'Accesos y administración'};
  function activityGroup(action='') {
    if(/approv|reject|correction|review/.test(action))return 'reviews';
    if(/^organization_/.test(action))return 'organizations';
    if(/intake|request_received|institutional_request/.test(action))return 'requests';
    if(/schedul|execution|send|sent|deliver|tracking|live_test|activat|pause|results_closed/.test(action))return 'execution';
    if(/campaign_created|email|revision|draft|generat/.test(action))return 'content';
    return 'access';
  }
  function reviewType(item){return ['organization','request','intake'].includes(item.kind)?'organizations':'campaigns';}
  const reviewLabels={plan:'Cambio de plan',new:'Empresa nueva',renewal:'Nueva simulación',review:'Campaña por revisar',problem:'Envío con problema'};
  function groupReview(rows,now=Date.now()) {
    const unique=new Map(),groups=new Map();
    for(const item of rows)unique.set(`${item.kind}:${item.id}:${item.reason||''}`,item);
    for(const item of unique.values()){
      const organization=['organization','intake','request'].includes(item.kind);
      const problem=item.kind==='campaign'&&item.reason==='live_test_attention';
      if(problem&&!['accepted_unconfirmed','failed_or_uncertain'].includes(item.state))continue;
      if(!organization&&!problem&&item.kind!=='revision'&&item.reason!=='campaign_schedule_review')continue;
      if(!organization&&!item.campaign_id)throw new Error('No se pudo identificar la campaña pendiente.');
      const key=organization?(['partner_campaign','partner_plan'].includes(item.metadata?.review_purpose)?`partner-request:${item.id}`:`organization:${item.organization_id||item.kind+':'+item.id}`):`campaign:${item.organization_id}:${item.campaign_id}`;
      if(!groups.has(key))groups.set(key,[]);groups.get(key).push(item);
    }
    return [...groups].map(([key,sources])=>{
      sources.sort((a,b)=>compareReview(a,b,now));
      const first=sources[0],organization=reviewType(first)==='organizations';
      const primary=organization?(sources.find(i=>i.kind==='request')||sources.find(i=>i.kind==='intake')||first):(sources.find(i=>i.reason==='live_test_attention')||first);
      const deadlines=sources.map(i=>i.review_deadline||i.metadata?.review_deadline).filter(Boolean).sort((a,b)=>Date.parse(a)-Date.parse(b));
      const waits=sources.map(i=>i.waiting_since).filter(Boolean).sort((a,b)=>Date.parse(a)-Date.parse(b));
      const subtype=organization?(sources.some(i=>i.metadata?.review_purpose==='partner_plan')?'plan':sources.some(i=>['authorization_renewal','partner_campaign'].includes(i.metadata?.review_purpose))?'renewal':'new'):(sources.some(i=>i.reason==='live_test_attention')?'problem':'review');
      return {...primary,...(!organization?{kind:'campaign',id:first.campaign_id,email_id:null,revision_id:null}:{}),
        name:organization?(first.metadata?.campaign_title||first.organization_name||first.name):(sources.find(i=>i.metadata?.campaign_name)?.metadata.campaign_name||sources.find(i=>i.kind==='campaign')?.name||'Campaña pendiente'),
        review_key:key,review_subtype:subtype,sources,review_deadline:deadlines[0]||null,waiting_since:waits[0]||null,
        correction_requested:sources.some(i=>i.state==='correction_requested'||i.metadata?.approval?.decision==='correction_requested')};
    }).sort((a,b)=>compareReview(a,b,now));
  }
  function campaignTab(r){return ({config:'',emails:'content',schedule:'schedule'})[r.stage]??r.tab;}
  function pendingHref(item){return href(item,item.kind==='organization'?'review':item.kind==='campaign'&&item.review_subtype==='problem'?'problem':'');}
  function filterReview(items,{types=[],subtypes=[],query='',correction=false,reason=''}={}){
    const normalize=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('es');
    return items.filter(item=>(!types.length||types.includes(reviewType(item)))&&(!correction||item.correction_requested)
      &&(!query||normalize(item.name+' '+(item.organization_name||'')).includes(normalize(query)))
      &&(!reason||item.sources.some(i=>i.reason===reason))
      &&(!subtypes.some(sub=>reviewType(item)===(['new','renewal','plan'].includes(sub)?'organizations':'campaigns'))||subtypes.includes(item.review_subtype)));
  }
  function reviewPriority(item,now=Date.now()) {
    const day=86400000,raw=item.review_deadline||item.metadata?.review_deadline;
    const deadline=raw?Date.parse(/^\d{4}-\d{2}-\d{2}$/.test(raw)?raw+'T23:59:59-03:00':raw):NaN;
    const remaining=Number.isFinite(deadline)?deadline-now:Infinity;
    const since=Date.parse(item.waiting_since),age=Number.isFinite(since)?Math.max(0,Math.floor((now-since)/day)):null;
    const tier=remaining<=3*day?0:age>=3?1:2;
    return {tier,remaining,age,tone:['error','warning','info'][tier],label:tier===0?(remaining<=0?'Urgente · vencido':remaining<day?`Urgente · vence en ${Math.ceil(remaining/3600000)} h`:`Urgente · vence en ${Math.ceil(remaining/day)} días`):tier===1?`Hace ${age} días`:'Sin apuro'};
  }
  function compareReview(a,b,now=Date.now()) {
    const x=reviewPriority(a,now),y=reviewPriority(b,now),type=i=>['request','intake'].includes(i.kind)?0:i.kind==='organization'?2:1;
    return x.tier-y.tier||(x.tier===0?x.remaining-y.remaining:0)||(y.age??-1)-(x.age??-1)||type(a)-type(b)||String(a.name||'').localeCompare(String(b.name||''),'es')||String(a.id).localeCompare(String(b.id));
  }
  function filterActivity(items,{action='',group='',organization='',campaign='',query='',from='',to=''}={}) {
    return items.filter(item=>{
      if(action&&item.action!==action||group&&activityGroup(item.action)!==group||organization&&(item.organization_id||item.resource?.organization_id)!==organization)return false;
      const resource=item.resource;if(campaign&&(resource?.kind==='campaign'?resource.id:resource?.campaign_id)!==campaign)return false;
      const normalize=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('es');
      if(query&&!normalize([activity(item).before,activity(item).subject,activity(item).after,item.organization_name,resource?.name].join(' ')).includes(normalize(query)))return false;
      const key=item.occurred_at?activityDayKey(new Date(item.occurred_at)):'';
      return (!from||key&&key>=from)&&(!to||key&&key<=to);
    });
  }
  function activityRow(item, {history=false, E, presentation, icon, link='', extra=''}) {
    const message=presentation.parts.map(part=>part.type==='action'? `<strong class="activity-action ${presentation.tone}">${E(part.text)}</strong>`:part.type==='subject'? `<strong class="activity-subject">${E(part.text)}</strong>`:E(part.text)).join('');
    const date=activityDate(item.occurred_at);
    const time=`<time ${date.key?`datetime="${E(item.occurred_at)}"`:''} title="${E(date.exact)}">${E(history?date.exact||date.label:relativeTime(item.occurred_at))}</time>`;
    const content=`<span class="activity-icon ${presentation.tone}" aria-hidden="true">${icon}</span><span class="activity-copy"><span>${message}</span><small>${E(presentation.detail)}</small>${history?time:''}</span>${history?'':time}${extra}`;
    const className=history?'home-activity-row resource-row activity-event':'home-activity-row';
    return link?`<a class="${className}" href="${E(link)}">${content}</a>`:`<div class="${className}">${content}</div>`;
  }
  function activityTimeline(items, render, E) {
    const groupByDate=new Map(), now=new Date();
    for(const item of items){
      const date=activityDate(item.occurred_at,now);
      if(!groupByDate.has(date.key))groupByDate.set(date.key,{date,items:[]});
      groupByDate.get(date.key).items.push(item);
    }
    return [...groupByDate.values()].map(({date,items},index)=>`<section class="activity-day" aria-labelledby="activity-day-${index}">
      <h2 id="activity-day-${index}">${date.key?`<time datetime="${date.key}" title="${E(date.full)}">${E(date.label)}</time>`:E(date.label)}</h2>
      <ul class="activity-day-list">${items.map(item=>`<li>${render(item)}</li>`).join('')}</ul></section>`).join('');
  }
  function relativeTime(value) {
    const seconds=Math.round((new Date(value)-Date.now())/1000);
    if(!Number.isFinite(seconds))return '';
    const formatter=new Intl.RelativeTimeFormat('es',{numeric:'auto'});
    const [unit,amount]=Math.abs(seconds)<60?['second',seconds]:Math.abs(seconds)<3600?['minute',Math.round(seconds/60)]:Math.abs(seconds)<86400?['hour',Math.round(seconds/3600)]:['day',Math.round(seconds/86400)];
    return formatter.format(amount,unit);
  }
  function pagination(page, size, total) {
    const start = page * size;
    const pages = Math.max(1, Math.ceil(total / size));
    return `<nav class="org-pagination activity-pagination" aria-label="Paginación">
      <p role="status">${total ? `${start+1}–${Math.min(start+size,total)} de ${total}` : '0 resultados'}</p>
      <button type="button" class="button quiet" data-page-previous ${page===0?'disabled':''}>Anterior</button>
      <span>Página ${page+1} de ${pages}</span>
      <button type="button" class="button quiet" data-page-next ${page+1>=pages?'disabled':''}>Siguiente</button>
    </nav>`;
  }
  function paginateRows(rows, anchor, size=15) {
    if (rows.length <= size) return;
    const controls = document.createElement('div');
    anchor.after(controls);
    function paint(page, focus) {
      const start = page * size;
      rows.forEach((row, index) => { row.hidden = index < start || index >= start + size; });
      controls.innerHTML = pagination(page, size, rows.length);
      const previous = controls.querySelector('[data-page-previous]');
      const next = controls.querySelector('[data-page-next]');
      previous.onclick = () => paint(page-1, 'previous');
      next.onclick = () => paint(page+1, 'next');
      if (focus) {
        const action = focus === 'next' ? next : previous;
        (action.disabled ? (focus === 'next' ? previous : next) : action).focus();
      }
    }
    paint(0);
  }
  // A secondary read owns only its panel, including retry and cancellation.
  async function panelRead(host,label,load,current=()=>host.isConnected) {
    try {return await load();}
    catch(error){
      if(!current()||error.name==='AbortError')return;
      host.hidden=false;host.replaceChildren();
      const box=document.createElement(host.tagName==='UL'?'li':'article');box.className='detail-panel panel-read-error';
      const title=document.createElement('h2');title.textContent=label;
      const message=document.createElement('p');message.setAttribute('role','status');
      message.textContent=[403,404].includes(error.status)?'Este apartado no está disponible para esta cuenta.':error.status===409?error.message:'No se pudo cargar este apartado. Podés volver a intentarlo.';
      const retry=document.createElement('button');retry.type='button';retry.className='button secondary';retry.textContent='Volver a intentar';
      retry.onclick=()=>{if(current())panelRead(host,label,load,current);};
      box.append(title,message,retry);host.append(box);
    }
  }
  const model = {panelRead,route,href,human,campaignTab,activity,activityDate,filterActivity,activityGroup,activityGroups,reviewType,reviewPriority,compareReview,groupReview,filterReview,pendingHref,reviewLabels,activityActions:Object.keys(activityTypes),homeAlert,activityRow,activityTimeline,pagination,paginateRows};
  if (typeof module !== 'undefined' && module.exports) module.exports = model;
  else root.HooklightNavigation = model;
})(typeof window === 'undefined' ? globalThis : window);

function createOperatorNavigation({api,state,setToken,invalidate,activateSection,campaignCreator,loadDrafts,loadMonitoring,loadIntakeDetail,loadOrganizations,escapeHtml,ask,onError,statusLabel}) {
  const N=HooklightNavigation, el=id=>document.getElementById(id), E=escapeHtml;
  let generation=0, resource=null, parents=[], pageCursor=null, cursors=[], currentRoute=null, alerts=[];
  let homeReviewers=[], updatedAt=null;
  let reviewQueueRead=null,reviewQueueVersion=-1,pendingReturn='#/review';
  let activityFilters={organization:'',campaign:'',query:'',from:'',to:''},activityPageSize=15;
  let capturedReturn=null,activeReturn=null,lastRenderedHash=null;
  const returnLists=new Set(['organizations','campaigns','review','pending','activity','metrics']);
  function listOrigin(hash){try{return returnLists.has(N.route(hash).view)?hash:null;}catch(_){return null;}}
  function resourceKey(hash){try{const r=N.route(hash);return r.view==='resource'?r.kind+':'+r.id:null;}catch(_){return null;}}
  document.addEventListener('click',event=>{
    const anchor=event.target.closest?.('a[href]');
    if(!anchor||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||anchor.target==='_blank')return;
    const target=new URL(anchor.href,location.href);
    if(target.origin!==location.origin||target.pathname!==location.pathname||target.hash===location.hash||!resourceKey(target.hash))return;
    const origin=listOrigin(location.hash)||activeReturn?.origin;
    if(origin)capturedReturn={origin,hops:listOrigin(location.hash)?1:(activeReturn?.hops||0)+1,key:resourceKey(target.hash)};
  },true);
  function trackReturn(){
    const key=resourceKey(location.hash),saved=history.state?.hooklightReturn;
    if(!key){activeReturn=null;capturedReturn=null;return;}
    const valid=value=>value?.key===key&&listOrigin(value.origin)&&Number.isInteger(value.hops)&&value.hops>0&&value.hops<100;
    if(valid(capturedReturn))activeReturn=capturedReturn;
    else if(valid(saved))activeReturn=saved;
    else if(listOrigin(lastRenderedHash))activeReturn={origin:lastRenderedHash,hops:1,key};
    else if(activeReturn&&currentRoute?.view==='resource')activeReturn={...activeReturn,key,hops:activeReturn.hops+(location.hash===lastRenderedHash?0:1)};
    else activeReturn=null;
    capturedReturn=null;
    if(activeReturn)history.replaceState({...history.state,hooklightReturn:activeReturn},'',location.href);
  }
  function applyReturn(){
    if(currentRoute?.view!=='resource')return;
    const fallback={organization:'#/organizations',campaign:'#/campaigns',email:'#/campaigns',revision:'#/campaigns',request:'#/review',intake:'#/review'}[currentRoute.kind];
    const back=el('navigation-back');back.hidden=false;back.href=activeReturn?.origin||fallback;
    back.onclick=event=>{if(activeReturn){event.preventDefault();history.go(-activeReturn.hops);}};
  }
  const scope=()=>state.user.organization_id?'organization':'global';
  const isAdmin=()=>state.user?.role==='platform_admin';
  const internal=()=>['platform_admin','campaign_manager','approver'].includes(state.user?.role);
  const canCreate=()=>['platform_admin','campaign_manager'].includes(state.user?.role);
  const labels={organization:'Organización',campaign:'Campaña',email:'Correo',revision:'Versión',intake:'Solicitud'};
  const icons={organization:'▦',campaign:'⚑',email:'✉',revision:'≡',intake:'▤',request:'▤',home:'⌂',search:'⌕',local:'⚙',live:'↗',activity:'↺',pending:'◷'};
  const navIcons={
    home:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    organization:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 21v-5h6v5M8 7h2m4 0h2M8 11h2m4 0h2"/>',
    campaign:'<path d="M5 21V3m0 1c5-4 9 4 14 0v10c-5 4-9-4-14 0"/>',
    intake:'<path d="M4 4h16v16H4zM4 14h5l1 3h4l1-3h5M8 8h8m-8 3h8"/>',
    pending:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    activity:'<path d="M4 3v18h17M8 16l4-5 4 2 5-7"/>',
    list:'<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
    gear:'<path d="m10 3-1 3-3 1-3 1 1 4-1 4 3 1 3 1 1 3h4l1-3 3-1 3-1-1-4 1-4-3-1-3-1-1-3z"/><circle cx="12" cy="12" r="3"/>',
    search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
    administration:'<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="18" r="2"/>',
    local:'<path d="M9 3h6m-5 0v6L4 19a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2L14 9V3M7 15h10"/>',
    authorized:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6zM8 12l3 3 5-6"/>',
    live:'<path d="M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v5l3 2"/>',
  };
  const navIcon=kind=>`<svg class="nav-icon" aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${navIcons[kind]}</svg>`;
  const statusMap={draft:['Borrador','neutral'],scheduled:['Programada','accent'],running:['Activa','accent'],completed:['Finalizada','success'],cancelled:['Cancelada','neutral'],approved:['Aprobada','success'],pending:['Pendiente de revisión','accent'],correction_requested:['Requiere corrección','warning'],rejected:['Rechazada','error'],armed:['Habilitada','warning'],reserved:['Envío reservado','warning'],accepted_unconfirmed:['Aceptación por confirmar','warning'],failed_or_uncertain:['Requiere revisión','error'],sent:['Envío aceptado','success']};
  const request=(path,params={})=>api(`${path}?${new URLSearchParams({scope:scope(),...params})}`);
  const link=(r,label=N.human(r))=>`<a class="resource-link" href="${E(N.href(r))}">${E(label)}</a>`;
  const buttonLink=(url,label,primary=false)=>`<a class="button ${primary?'primary':'secondary'}" href="${E(url)}">${E(label)}</a>`;
  const chip=(status,fallback='')=>{const value=status==='linked'?['Vinculada','success']:statusMap[status] || (fallback?[fallback,'neutral']:null);return value?`<span class="state-chip ${value[1]}">${E(value[0])}</span>`:'';};
  const search=createHooklightSearch({api,context:()=>state,filters,escapeHtml});
  const emailHost=document.createElement('div');emailHost.id='email-workspace';
  const flow=createOperatorFlow({api,context:()=>state,escapeHtml,ask,onSaved:()=>{return render();}});
  const news=createOperatorNotifications({api,context:()=>state,escapeHtml});
  const authorizedTests=createLocalAuthorizedTests({api,escapeHtml,ask});
  const organizationDirectory=createOrganizationDirectory({api,context:()=>state,escapeHtml,onError,onSuccess:message=>{showMessage(message,true);updateSidebarCounts(generation);}});
  const companyInvitations=createCompanyInvitations({api,endpoint:'/v1/operator/company-invitations',escapeHtml,originFilter:true});
  const campaignDirectory=createCampaignDirectory({api,context:()=>state,escapeHtml,onError});
  const metricsDashboard=createOperatorMetrics({api,context:()=>state,escapeHtml});
  const campaignDialog=createCampaignDialog({api,context:()=>state,escapeHtml,filters,onCreated:campaign=>{location.hash=N.href({kind:'campaign',id:campaign.id});}});
  const singleReviewer=createRevisionReviewController({api,context:()=>state,ask,escapeHtml,statusLabel,onError,host:emailHost,
    onDecision:result=>{if(resource?.kind==='email'||resource?.kind==='revision'){resource.metadata.version=result.email_version;el('navigation-state').innerHTML=chip(result.approval.decision);}}});
  const editor=createHooklightEditor({api,context:()=>state,escapeHtml,onSaved:async({kind,resource:changed,result,rename})=>{
    search.close();
    if(rename){if(kind==='organization'){state.user.organization_name=result.name;}await render();}
    else location.hash=N.href(kind==='organization'?{kind:'organization',id:result.organization.id}:{kind:'email',id:result.email.email_id});
  }});
  const campaignDetail=createCampaignDetail({api,context:()=>state,ask,onError,
    onNewEmail:value=>editor.open('email',value),
    onEmail:(email,campaign)=>{location.hash=N.href({kind:'email',id:email.id,organization_id:campaign.organization_id,campaign_id:campaign.id},email.approved?'content':'review');}});
  const organizationDetail=createOrganizationDetail({api,context:()=>state,onError,onLifecycleChange:()=>updateSidebarCounts(generation),
    onNewCampaign:organization=>campaignDialog.open(organization),
    onDeleted:result=>{setToken(result.global_context.access_token);state.user=result.global_context.user;location.hash='#/global';}});
  function clearWorkspaces(){organizationDetail.reset();campaignDetail.reset();homeReviewers.forEach(r=>r.reset());homeReviewers=[];search.reset();singleReviewer.reset();editor.reset();flow.reset();authorizedTests.reset();organizationDirectory.reset();companyInvitations.reset();campaignDirectory.reset();metricsDashboard.reset();productWorkspace.resetUsageChart();campaignDialog.reset();activityFilters={organization:'',campaign:'',query:'',from:'',to:''};activityPageSize=15;}
  function closeNewMenu(focus=false){const menu=el('home-new');if(menu?.open){menu.open=false;if(focus)menu.querySelector('summary').focus();}}
  function closePopovers() {closeNewMenu();search.close();for(const name of ['notifications','account']) {el(name+'-panel').hidden=true;el(name+'-button').setAttribute('aria-expanded','false');}}
  function showShell() {
    // Security scope stays internal. These captions never grant authority.
    el('context-label').textContent=state.user.organization_id?N.human({kind:'organization',name:state.user.organization_name}):'Hooklight';
    el('global-return').hidden=true;
    el('header-administration').hidden=!isAdmin();
    el('account-button').dataset.initials=String(state.user.first_name||state.user.display_name||state.user.email||'OP').slice(0,2).toLocaleUpperCase('es-AR');
    applyRoleCapabilities();news.sync();
    el('operator-identity').textContent=`${state.user.email} · ${({platform_admin:'Administrador',campaign_manager:'Gerente de campañas',approver:'Aprobador',analyst:'Analista'})[state.user.role] || 'Cuenta autorizada'}`;
    el('session-expiry').textContent='Sesión temporal. Si vence, ingresá nuevamente para continuar.';
    el('organization-classification-badge').hidden=true;
  }
  let selectedProduct='simulation';
  const productWorkspace=createProductWorkspace({api,state,escapeHtml:E,context,current:version=>version===generation,allOrganizations:version=>allPages('/v1/operator/resources/organizations',version,{include_tests:true,include_archived:false}),legacyAdministration:administration,activityHistory});
  function sidebar() {
    let route;try{route=N.route(location.hash);}catch(_){route={};}
    selectedProduct=HooklightProducts.productForRoute(route,selectedProduct);
    document.getElementById('product-switcher').innerHTML=HooklightProducts.switcher(selectedProduct);
    document.documentElement.dataset.product=selectedProduct;
    const banner=el('environment-banner');document.body.append(banner);
    if(selectedProduct==='hub'||selectedProduct==='administration'){
      el('sidebar').innerHTML=selectedProduct==='administration'&&isAdmin()?`<div class="sidebar-links"><p class="nav-group">Administración</p>${Object.entries(HooklightProducts.administration).map(([key,p])=>`<a class="nav-item${route.section===key?' active':''}" href="#/administration/${key}">${HooklightProducts.icon(p.icon)}<span>${p.name}</span></a>`).join('')}</div>`:'';
      search.mount(el('header-search-host'));return;
    }
    if(selectedProduct!=='simulation'){
      el('sidebar').innerHTML=HooklightProducts.sidebar(selectedProduct,route,isAdmin(),navIcon,state.user.role);
      search.mount(el('header-search-host'));return;
    }
    const items=[];
    const add=(label,url,group,kind='')=>items.push({label,url,group,kind});
    add('Organizaciones','#/organizations','Gestión','organization');add('Campañas','#/campaigns','Gestión','campaign');
    if(internal()){add('Pendientes','#/review','Gestión','pending');add('Actividad','#/activity','Gestión','activity');}
    if(isAdmin()){
      add('Métricas','#/metrics','Herramientas','activity');
      add('Ver suscriptores de Simulator →',HooklightProducts.subscriberHref('simulation'),'Herramientas','organization');
    }
    const activeUrl=parents[0]?N.href(parents[0]):location.hash.split('?')[0];
    const collection=activeReturn?.origin?.split('?')[0]||(currentRoute?.tab==='review'||currentRoute?.kind==='request'?'#/review':parents[0]?.kind==='organization'?'#/organizations':null);
    const start=isAdmin()?`<a class="nav-item sidebar-home${activeUrl==='#/global'?' active':''}" ${activeUrl==='#/global'?'aria-current="page"':''} href="#/global">${navIcon('home')}<span>Inicio</span></a>`:'';
    const testing=isAdmin()?`<details class="testing-nav" ${['local','authorized-tests','live'].includes(currentRoute?.view)?'open':''}><summary>${navIcon('local')}<span>Pruebas de envío</span></summary>${[['#/administration/configuration','Configurar destinatarios','authorized'],['#/live','Historial de pruebas','live']].map(([url,label,icon])=>`<a class="nav-item${activeUrl===url?' active':''}" ${activeUrl===url?'aria-current="page"':''} href="${url}">${navIcon(icon)}<span>${label}</span></a>`).join('')}</details>`:'';
    let group='';el('sidebar').innerHTML=`<div class="sidebar-links">${start}${items.map(i=>{const heading=group!==i.group?`<p class="nav-group">${E(i.group)}</p>`:'';group=i.group;const active=i.url===(collection||activeUrl);return `${heading}<a class="nav-item${active?' active':''}" ${active?'aria-current="page"':''} href="${E(i.url)}">${navIcon(i.kind)}<span>${E(i.label)}</span><span class="nav-count" data-nav-count="${E(i.kind)}" hidden></span></a>`;}).join('')}${testing}${HooklightProducts.adminLink(isAdmin(),route,navIcon)}</div><div class="sidebar-footer"><p id="sidebar-updated" title="Última actualización de Inicio" hidden></p></div>`;
    el('sidebar').append(banner);
    updateTimestamp();
    search.mount(el('header-search-host'));
  }
  function updateTimestamp() {
    const host=el('sidebar-updated');
    if(!host)return;
    host.hidden=!updatedAt;
    if(updatedAt)host.innerHTML=`<span>Actualizado</span><time datetime="${E(updatedAt)}">${E(new Date(updatedAt).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires',dateStyle:'short',timeStyle:'short',hour12:false}))}</time>`;
  }
  async function updateSidebarCounts(version) {
    // General navigation counts use the default collection scope, independent
    // of the open resource, search, filters or current page.
    const params={scope:isAdmin()?'global':'organization',include_tests:false,include_archived:false};
    const read=(path,extra={})=>api(`${path}?${new URLSearchParams({...params,...extra})}`);
    const jobs=[
      ['organization','organizaciones',()=>api('/v1/operator/organization-directory?status=current&limit=1&offset=0'),value=>value.matched_total],
      ['campaign','campañas',()=>read('/v1/operator/resources/summary'),value=>value.counts?.campaign],
    ];
    if(internal()){
      jobs.push(['pending','asuntos por revisar',()=>loadReviewQueue(version),value=>value.length]);
    }
    await Promise.allSettled(jobs.map(async([kind,label,fetchCount,countFrom])=>{
      const value=countFrom(await fetchCount());
      if(version!==generation||!state.user)return;
      const badge=el('sidebar').querySelector(`[data-nav-count="${kind}"]`);
      if(!badge||!Number.isInteger(value)||value<0)return;
      badge.textContent=value;badge.hidden=false;badge.classList.toggle('is-zero',value===0);
      badge.setAttribute('aria-label',`${value} ${label}`);badge.title=`${value} ${label}`;
    }));
  }
  function breadcrumbs() {
    const home=isAdmin()?'#/global':'#/organizations';
    const title={organizations:'Organizaciones',campaigns:'Campañas',intakes:'Pendientes',activity:'Actividad',review:'Pendientes',pending:'Pendientes',search:'Buscar',metrics:'Métricas',recipients:'Destinatarios',local:'Pruebas de envío',live:'Historial de pruebas',administration:'Administración'}[currentRoute?.view];
    el('breadcrumbs').hidden=currentRoute?.view==='home';
    el('breadcrumbs').classList.remove('expanded');
    el('breadcrumbs').innerHTML=`<ol id="breadcrumb-path"><li><a href="${home}">Hooklight</a></li>${parents.map((p,i)=>`<li>${i===parents.length-1?`<span aria-current="page">${E(N.human(p))}</span>`:link(p)}</li>`).join('')}${!parents.length&&title?`<li><span aria-current="page">${title}</span></li>`:''}</ol>${parents.length>1?'<button id="breadcrumb-expand" class="text-button" type="button" aria-expanded="false" aria-controls="breadcrumb-path">Ver ruta completa</button>':''}`;
    if(el('breadcrumb-expand'))el('breadcrumb-expand').onclick=event=>{const open=el('breadcrumbs').classList.toggle('expanded');event.currentTarget.setAttribute('aria-expanded',String(open));event.currentTarget.textContent=open?'Simplificar ruta':'Ver ruta completa';};
    let previous=parents.at(-2), url=previous?N.href(previous):parents.length?'#/organizations':'#/global', name=previous?N.human(previous):parents.length?'Organizaciones':'Inicio';
    if(currentRoute?.tab&&parents.length){previous=parents.at(-1);url=N.href(previous);name=N.human(previous);}
    if(['live','authorized-tests'].includes(currentRoute?.view)){url='#/global';name='Inicio';}
    el('navigation-back').hidden=currentRoute?.view==='home'||(!isAdmin()&&!parents.length);
    el('navigation-back').href=url;el('navigation-back').textContent='← Volver';
  }
  async function context(organizationId,version) {
    if((organizationId||null)===(state.user.organization_id||null))return;
    const result=await api(organizationId?'/v1/auth/organization':'/v1/auth/context/global',{method:'POST',body:organizationId?JSON.stringify({organization_id:organizationId}):undefined});
    if(version!==generation)return;
    setToken(result.access_token);state.user=result.user;showShell();
  }
  function filters(){return {include_tests:el('organization-show-tests').checked,include_archived:el('organization-show-archived').checked};}
  function card(item,{live=false,task=false,first=false,index=0,targetTab=''}={}) {
    if(item.kind==='activity')return recentActivity(item);
    const r=item.resource||(item.kind!=='activity'?item:null);
    const kind=r?.kind||'activity', title=r?(task&&r.kind==='revision'&&r.metadata?.email_name?`${N.human({kind:'email',name:r.metadata.email_name})} · ${N.human(r)}`:N.human(r)):'Actividad de la organización';
    const meta=r?.metadata||{};
    const stateValue=meta.approval?.decision || r?.state;
    const detail=item.kind==='activity'?`${activityLabel(item.action)} · ${new Date(item.occurred_at).toLocaleString('es-AR')}`:currentRoute?.view==='intakes'&&kind==='intake'&&item.waiting_since?new Date(item.waiting_since).toLocaleString('es-AR'):kind==='email'?`${meta.revision_count??0} ${meta.revision_count===1?'versión':'versiones'}`:kind==='campaign'&&!task&&!parents.some(p=>p.kind==='organization')?N.human({kind:'organization',name:r.organization_name}):'';
    const tags=chip(stateValue,kind==='revision'?'Sin decisión registrada':'');
    const content=`<span class="card-icon${item.kind==='activity'?' activity-icon '+activityTone(item.action):''}" aria-hidden="true">${kind==='organization'?E(Array.from(title||'O')[0].toLocaleUpperCase('es-AR')):icons[kind]||'↺'}</span><div class="row-name"><h3>${E(title)}</h3>${detail?`<p>${E(detail)}</p>`:''}</div>${meta.is_active&&!(task&&item.reason==='live_test_attention')?chip('running'):tags}<span class="row-chevron" aria-hidden="true">›</span>`;
    if(task){
      const review=['request','intake','revision'].includes(kind)&&['platform_admin','approver'].includes(state.user?.role);
      const actions=review?['approved','correction_requested','rejected'].map((decision,i)=>`<button type="button" class="button ${i===0?'approve':i===2?'danger':'secondary'}" data-task-action="${decision}">${['Aprobar','Pedir cambios','Rechazar'][i]}</button>`).join(''):'<button type="button" class="button secondary" data-task-action="inspect">Ver estado</button>';
      return `<li class="home-task${first?' home-task-first':''}" data-task-index="${index}">${first?'<p class="home-task-priority">Primero · mayor tiempo de espera</p>':''}<a class="resource-row kind-${kind}" href="${E(N.href(r))}">${content}</a><p class="home-task-age">${kind==='request'?'Solicitud del formulario':E(r.organization_name||'Solicitud')} · Esperando desde <time datetime="${E(item.waiting_since)}">${E(new Date(item.waiting_since).toLocaleString('es-AR'))}</time></p><div class="home-task-actions">${actions}</div><p data-task-message role="status"></p><div data-task-review hidden></div></li>`;
    }
    return r?`<a class="resource-row kind-${kind}" href="${E(N.href(r,live?'live':targetTab))}">${content}</a>`:`<article class="resource-row kind-activity">${content}</article>`;
  }
  function empty(view) {
    const copy={campaigns:[resource?'Esta organización todavía no tiene campañas.':'Todavía no hay campañas para estos filtros.','Las campañas recibidas aparecerán aquí para su revisión.'],emails:['Esta campaña todavía no tiene correos.',canCreate()?'Creá el primer correo con un nombre elegido.':'Los correos aparecerán aquí cuando estén disponibles.'],revisions:['Este correo todavía no tiene versiones.','Su historial aparecerá aquí cuando se cree contenido.'],organizations:['No hay organizaciones para estos filtros.','Probá cambiar los filtros o revisar las solicitudes.'],search:['No encontramos resultados.','Probá con otro nombre o revisá los filtros.'],pending:['No hay asuntos pendientes para estos filtros.','Podés continuar desde Organizaciones o Campañas.'],intakes:['No hay solicitudes pendientes para estos filtros.','Las solicitudes recibidas se revisan antes de vincular o crear una organización.'],activity:['Todavía no hay actividad para estos filtros.','El historial aparecerá aquí cuando haya operaciones registradas.']};
    const [title,detail]=copy[view]||['No hay resultados.','Probá cambiar los filtros.'];
    return `<div class="navigation-empty"><span class="empty-icon" aria-hidden="true">${icons[view==='emails'?'email':view==='campaigns'?'campaign':'search']}</span><h2>${title}</h2><p>${detail}</p>${view==='emails'&&canCreate()?'<button data-create-email class="button primary" type="button">+ Crear primer correo</button>':view==='organizations'&&internal()?buttonLink('#/intakes','Ver solicitudes'):buttonLink('#/organizations','Ver organizaciones')}</div>`;
  }
  function activityLabel(action){return N.activity({action}).label;}
  function activityTone(action){return N.activity({action}).tone;}
  const activityIcons={
    eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12"/><circle cx="12" cy="12" r="3"/>',
    shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/><path d="m8 12 3 3 5-6"/>',
    system:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/>',
    intake:navIcons.intake,
    archive:'<rect x="3" y="3" width="18" height="5" rx="1"/><path d="M5 8v13h14V8M9 12h6"/>',
    restore:'<path d="M3 10a9 9 0 1 1 2 9M3 4v6h6M12 8v5l3 2"/>',
    trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    organization:navIcons.organization,campaign:navIcons.campaign,email:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 6 9 7 9-7"/>',
    document:'<path d="M14 3H5v18h14V8zM14 3v5h5M8 12h8m-8 4h8"/>',edit:'<path d="m15 4 5 5M4 20l5-1L21 7l-5-5L4 14z"/>',
    check:'<path d="m5 12 4 4L19 6"/>',reject:'<path d="m6 6 12 12M18 6 6 18"/>',
    people:'<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6m2 5a5 5 0 0 1 3 5"/>',
    select:'<path d="m5 3 14 9-7 1-3 7z"/>',calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18m-12 5 2 2 4-4"/>',
    play:'<path d="m8 4 12 8-12 8z"/>',pause:'<path d="M8 4v16M16 4v16"/>',report:'<path d="M5 3h14v18H5zM8 16v-3m4 3V8m4 8v-5"/>',
    flask:navIcons.local,search:navIcons.search,
  };
  function recentActivity(item,{history=false}={}) {
    const presentation=N.activity(item);
    const icon=`<svg data-activity-icon="${E(presentation.icon)}" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${activityIcons[presentation.icon]||activityIcons.document}</svg>`;
    const link=item.resource?N.href(item.resource):'';
    return N.activityRow(item,{history,E,presentation,icon,link});
  }
  async function activityHistory(version) {
    const host=el('navigation-results'),summary=el('navigation-summary'),items=[],ids=new Set(),seenCursors=new Set(),visibleFilters={include_tests:true,include_archived:true};
    const activityParams=new URLSearchParams(location.hash.split('?')[1]||'');
    activityFilters={organization:activityParams.get('organization')||'',campaign:activityParams.get('campaign')||'',query:activityParams.get('q')||'',from:activityParams.get('from')||'',to:activityParams.get('to')||''};
    activityPageSize=[15,30,50].includes(Number(activityParams.get('per_page')))?Number(activityParams.get('per_page')):15;
    let cursor=null,page=Math.max(0,(Number(activityParams.get('page'))||1)-1);
    // Use only the existing privacy-filtered projection. Finish its cursor traversal
    // before filtering/counting so matches are never limited to the first API page.
    do {
      const result=await request('/v1/operator/resources/activity',{...visibleFilters,limit:100,...(cursor?{cursor}:{})});
      if(version!==generation)return;
      for(const item of result.items)if(!ids.has(item.id)){ids.add(item.id);items.push(item);}
      cursor=result.next_cursor;
      if(cursor&&seenCursors.has(cursor))throw new Error('No se pudo completar la lectura del historial.');
      if(cursor)seenCursors.add(cursor);
      host.innerHTML=`<p role="status">Cargando historial… ${items.length} eventos leídos.</p>`;
    }while(cursor);
    const campaigns=await allPages('/v1/operator/resources/campaigns',version,{include_tests:true,include_archived:true});if(version!==generation)return;
    const organizationCatalog=await allPages('/v1/operator/resources/organizations',version,{include_tests:true,include_archived:true});if(version!==generation)return;
    const organizations=new Map(organizationCatalog.map(item=>[item.id,N.human(item)]));
    for(const item of items){const id=item.organization_id||item.resource?.organization_id;if(id)organizations.set(id,N.human({kind:'organization',name:item.organization_name||item.resource?.organization_name}));}
    const choices=(values,selected)=>values.map(([value,label])=>`<option value="${E(value)}" ${value===selected?'selected':''}>${E(label)}</option>`).join('');
    // Keep a previously selected filter available even when this scope has no matches.
    if(activityFilters.organization&&!organizations.has(activityFilters.organization))organizations.set(activityFilters.organization,'Organización no disponible');
    summary.innerHTML=`<form class="activity-filters" aria-label="Filtrar actividad"><label>Organización<select name="organization"><option value="">Todas las organizaciones</option>${choices([...organizations].sort((a,b)=>a[1].localeCompare(b[1],'es')),activityFilters.organization)}</select></label><label data-campaign-filter hidden>Campaña<select name="campaign"><option value="">Todas las campañas</option></select></label><label>Desde<input type="date" name="from" value="${E(activityFilters.from)}"></label><label>Hasta<input type="date" name="to" value="${E(activityFilters.to)}"></label><label class="activity-search">Buscador<input type="search" name="query" autocomplete="off" value="${E(activityFilters.query)}" placeholder="Buscar en la actividad"></label><div class="activity-filter-actions"><button class="button quiet" type="reset">Limpiar</button></div></form><div class="activity-summary"><p data-activity-count role="status" aria-live="polite"></p><label>Por página <select data-activity-page-size>${[15,30,50].map(size=>`<option ${size===activityPageSize?'selected':''}>${size}</option>`).join('')}</select></label></div>`;
    const form=summary.querySelector('form');
    function syncCampaign(){const org=form.elements.organization.value,list=campaigns.filter(c=>c.organization_id===org),select=form.elements.campaign,previous=select.value||activityFilters.campaign,show=Boolean(org)&&(list.length>=2||Boolean(previous));form.querySelector('[data-campaign-filter]').hidden=!show;select.disabled=!show;select.innerHTML='<option value="">Todas las campañas</option>'+choices(list.map(c=>[c.id,N.human(c)]),previous);if(!show)select.value='';}
    syncCampaign();form.elements.organization.onchange=()=>{activityFilters.campaign='';form.elements.campaign.value='';syncCampaign();activityFilters={...Object.fromEntries(new FormData(form)),campaign:''};page=0;paint();};
    function paint(focus=false) {
      if(version!==generation)return;
      const matches=N.filterActivity(items,activityFilters),total=matches.length;
      page=Math.min(page,Math.max(0,Math.ceil(total/activityPageSize)-1));
      const stateParams=new URLSearchParams();for(const [key,value] of Object.entries(activityFilters))if(value)stateParams.set(key==='query'?'q':key,value);if(page)stateParams.set('page',page+1);if(activityPageSize!==15)stateParams.set('per_page',activityPageSize);history.replaceState(history.state||{},'','#/activity'+(stateParams.size?'?'+stateParams:''));el('navigation-panel').dataset.route=location.hash;
      const start=page*activityPageSize,visible=matches.slice(start,start+activityPageSize);
      summary.querySelector('[data-activity-count]').textContent=`${total} ${total===1?'resultado':'resultados'}`;
      host.innerHTML=(total?N.activityTimeline(visible,item=>recentActivity(item,{history:true}),E):empty('activity'))+N.pagination(page,activityPageSize,total);
      host.querySelector('[data-page-previous]').onclick=()=>{page--;paint(true);};
      host.querySelector('[data-page-next]').onclick=()=>{page++;paint(true);};
      if(focus){const heading=host.querySelector('h2');heading?.setAttribute('tabindex','-1');heading?.focus({preventScroll:true});host.scrollIntoView({block:'start'});}
    }
    form.onsubmit=event=>{
      event.preventDefault();
      const values=Object.fromEntries(new FormData(form));
      form.elements.to.setCustomValidity(values.from&&values.to&&values.from>values.to?'La fecha Hasta debe ser igual o posterior a Desde.':'');
      if(!form.reportValidity())return;
      activityFilters=values;page=0;paint();
    };
    const liveActivity=event=>{form.elements.to.setCustomValidity('');if(event?.isComposing)return;const values={...Object.fromEntries(new FormData(form))};values.campaign=values.campaign||'';if(values.from&&values.to&&values.from>values.to)return;if(Object.entries(values).every(([key,value])=>value===(activityFilters[key]||'')))return;activityFilters=values;page=0;paint();};
    form.oninput=liveActivity;form.onchange=liveActivity;form.elements.query.addEventListener('search',liveActivity);form.elements.query.addEventListener('compositionend',liveActivity);
    form.onreset=event=>{event.preventDefault();for(const input of form.querySelectorAll('select,input'))input.value='';form.elements.to.setCustomValidity('');activityFilters={organization:'',campaign:'',query:'',from:'',to:''};syncCampaign();page=0;paint();};
    summary.querySelector('[data-activity-page-size]').onchange=event=>{activityPageSize=Number(event.target.value);page=0;paint();};
    paint();
  }
  async function homeActivity(version) {
    const target=el('navigation-results').querySelector('[data-home-activity]');
    if(!target)return;
    target.setAttribute('aria-busy','true');target.textContent='Cargando actividad…';
    try {
      const result=await request('/v1/operator/resources/activity',{include_tests:false,include_archived:true,limit:5});
      if(version!==generation||!target.isConnected)return;
      target.innerHTML=result.items.length?`<ul class="home-activity-list">${result.items.map(item=>`<li>${recentActivity(item)}</li>`).join('')}</ul>`:'<p class="home-activity-empty">Todavía no hay operaciones registradas.</p>';
    } catch(error) {
      if(version!==generation||!target.isConnected||error.name==='AbortError')return;
      target.innerHTML='<p>No se pudo cargar la actividad reciente.</p><button type="button" class="button secondary" data-activity-retry>Reintentar</button>';
      target.querySelector('[data-activity-retry]').onclick=()=>homeActivity(version);
    } finally {if(version===generation&&target.isConnected)target.setAttribute('aria-busy','false');}
  }
  function primaryActions(view) {
    if(view==='home'){
      el('navigation-actions').innerHTML=state.auth?.environment==='local'&&(isAdmin()||canCreate())?`<details id="home-new" class="home-new"><summary class="button primary" aria-controls="home-new-options">+ Nuevo</summary><div id="home-new-options" class="home-new-options">${isAdmin()?'<button type="button" data-create-organization>Organización</button>':''}${canCreate()?'<button type="button" data-create-campaign>Campaña</button>':''}</div></details>`:'';
      return;
    }
    el('navigation-actions').innerHTML=state.auth?.environment==='local'?`${canCreate()&&['home','campaigns'].includes(view)?'<button class="button primary" data-create-campaign type="button">+ Crear campaña</button>':''}${isAdmin()&&['home','organizations'].includes(view)?'<button class="button primary" data-create-organization type="button">+ Crear organización</button>':''}`:'';
    if (view==='organizations' && isAdmin() && state.user.token_kind!=='technical') {
      el('navigation-actions').insertAdjacentHTML('afterbegin','<button class="button secondary" type="button" data-company-invite>Invitar empresa</button>');
      const invite=el('navigation-actions').querySelector('[data-company-invite]');
      invite.onclick=()=>companyInvitations.open(invite);
    }
  }
  function workspaceTabs(value) {
    const tabs=[];
    if(value.kind==='campaign'){
      tabs.push(['','Correos']);if(internal())tabs.push(['drafts','Revisar correos'],['schedule','Programación']);tabs.push(['monitoring','Resultados e informe']);
    }else if(value.kind==='email')tabs.push(['','Contenido'],['recipients','Destinatarios'],['history','Historial']);
    else if(value.kind==='organization'){tabs.push(['','Campañas']);if(isAdmin())tabs.push(['review','Revisión']);if(internal())tabs.push(['recipients','Destinatarios'],['intakes','Solicitudes'],['academy','Formación'],['guard','Protección']);if(isAdmin())tabs.push(['audit','Auditoría']);}
    el('workspace-tabs').hidden=!tabs.length;
    el('workspace-tabs').innerHTML=tabs.map(([tab,name])=>`<a href="${E(N.href(value,tab))}" ${(currentRoute.tab||'')===tab||tab===''&&currentRoute.tab==='content'?'aria-current="page"':''}>${name}</a>`).join('');
  }
  function reviewRow(item){
    const type=N.reviewType(item),priority=N.reviewPriority(item),title=N.human(item);
    return `<a class="resource-row pending-card kind-${E(item.kind)}" href="${E(N.pendingHref(item))}" data-pending-key="${E(item.review_key)}"><span class="card-icon" aria-hidden="true">${navIcon(type==='organizations'?'organization':'campaign')}</span><div class="row-name"><h3>${E(title)}</h3><div class="pending-card-context"><span>${E(N.reviewLabels[item.review_subtype])}${type==='campaigns'?' · '+E(item.organization_name||''):''}</span><span class="pending-card-state">Pendiente de revisión</span>${item.correction_requested?'<span class="pending-correction">Corrección pedida</span>':''}</div></div><div class="review-row-priority"><span class="state-chip ${priority.tone}">${E(priority.label)}</span><small>${priority.age===null?'Antigüedad sin informar':priority.age===0?'Recibido hoy':`En espera: ${priority.age} ${priority.age===1?'día':'días'}`}</small></div><span class="row-chevron" aria-hidden="true">›</span></a>`;
  }
  async function home(version) {
    if(isAdmin())el('navigation-actions').insertAdjacentHTML('beforeend',
      `<a class="button secondary" href="${HooklightProducts.subscriberHref('simulation')}">Ver suscriptores de Simulator →</a>`);
    const [summary,items]=await Promise.all([request('/v1/operator/resources/summary',{include_tests:false,include_archived:false}),loadReviewQueue(version)]);
    if(version!==generation)return;
    const active=summary.campaign_states.active,organizations=summary.counts.organization;
    if(!Number.isInteger(active)||active<0||!Number.isInteger(organizations)||organizations<0)throw new Error('No se pudieron confirmar los totales de Inicio.');
    el('home-status-host').hidden=false;el('home-status-host').innerHTML=`<div class="simulator-status"><span data-home-transport>${el('environment-banner').dataset.mode==='local_safe'?'Envíos en Mailpit (seguro)':['local_live_test','production'].includes(el('environment-banner').dataset.mode)?'Envíos reales con Mailgun':'Modo de envío sin confirmar'}</span><span><b>${active}</b> campañas activas</span><span><b>${items.length}</b> pendientes</span></div>`;
    updatedAt=summary.updated_at;updateTimestamp();
    const shortcuts=[['Organizaciones','#/organizations','Activas en el panel',organizations],['Campañas activas','#/campaigns',active===0?'Ninguna en curso':'En curso',active],['Pendientes','#/review','Asuntos agrupados por revisar',items.length],['Métricas','#/metrics','Resultados e informes'],['Destinatarios','#/recipients','Consultar por organización']];
    const counts={organizations:0,campaigns:0};items.forEach(item=>counts[N.reviewType(item)]++);
    el('navigation-results').innerHTML=`<nav class="home-shortcut-grid" aria-label="Atajos de Inicio">${shortcuts.map(([title,url,detail,count])=>`<a class="home-shortcut" href="${url}">${Number.isInteger(count)?`<strong class="num${count===0?' is-zero':''}">${count}</strong>`:''}<span class="shortcut-heading"><span>${title}</span><span aria-hidden="true">↗</span></span><small>${E(detail)}</small></a>`).join('')}</nav><section class="home-queue" aria-labelledby="home-queue-title"><div class="home-queue-heading"><h2 id="home-queue-title">Por revisar</h2><a href="#/review">Ver todo (${items.length}) →</a></div><div class="home-queue-categories">${Object.entries(counts).map(([type,count])=>`<a href="#/review?type=${type}">${count} ${{organizations:'organizaciones',campaigns:'campañas',requests:'solicitudes'}[type]}</a>`).join('')}</div><div data-home-queue>${items.length?`<div class="resource-grid review-list">${items.slice(0,5).map(reviewRow).join('')}</div>`:'<p class="home-empty">No hay pendientes por revisar.</p>'}</div></section><section class="home-activity"><h2>Actividad reciente</h2><div class="home-activity-panel"><div data-home-activity aria-live="polite"></div><a class="home-activity-footer" href="#/activity">Ver toda la actividad →</a></div></section>`;
    await homeActivity(version);
  }
  async function homeTask(item,button,version) {
    const row=button.closest('[data-task-index]'),panel=row.querySelector('[data-task-review]'),message=row.querySelector('[data-task-message]');
    const session=state.token,current=()=>version===generation&&session===state.token&&row.isConnected;
    if(row.dataset.loading)return;
    const desired=button.dataset.taskAction;
    if(row.dataset.prepared&&desired!=='inspect'){panel.querySelector(`[data-review-decision="${desired}"],[data-inline-decision="${desired}"]`)?.click();panel.scrollIntoView({block:'nearest'});return;}
    row.dataset.loading='true';row.querySelectorAll('[data-task-action]').forEach(b=>b.disabled=true);message.textContent='Cargando revisión…';
    try{
      // The existing auth endpoint validates real membership. Do not change the
      // displayed GLOBAL session or persist this command token in storage.
      let scoped={token:session,user:{...state.user}},client=api;
      if(item.kind!=='request'&&item.organization_id!==state.user.organization_id){
        const auth=await api('/v1/auth/organization',{method:'POST',body:JSON.stringify({organization_id:item.organization_id})});
        if(!current())return;
        if(!auth.access_token||auth.user.organization_id!==item.organization_id||auth.user.email!==state.user.email||auth.user.role!==state.user.role)throw new Error('No se confirmó el permiso para esta organización.');
        scoped={token:auth.access_token,user:auth.user};
        client=(path,options={})=>{if(!current())return Promise.reject(new DOMException('Contexto anterior','AbortError'));return api(path,{...options,authorizationToken:auth.access_token});};
      }
      if(!current())return;
      panel.hidden=false;panel.replaceChildren();
      if(item.kind==='revision'){
        const reviewer=createRevisionReviewController({api:client,context:()=>scoped,ask,escapeHtml,statusLabel,onError:e=>{if(current()&&e.name!=='AbortError')message.textContent=e.message;},host:panel,onDecision:()=>{if(current())render();}});
        homeReviewers.push(reviewer);
        await reviewer.loadSingle(item.campaign_id,item.email_id,item.id,item.id,item.metadata?.number||1);
        if(!current())return;
        panel.querySelector('[data-review-decision="correction_requested"]')?.replaceChildren(document.createTextNode('Pedir cambios'));
      }else if(item.kind==='campaign'){
        const preview=await client(`/v1/operator/live-tests/${encodeURIComponent(item.id)}/preview`);
        if(!current())return;
        panel.innerHTML=`<h3>Estado de la campaña</h3>${chip(preview.state)}<p>${E((preview.blocking_reasons||[]).join(' · ')||'Revisá su estado antes de continuar.')}</p><p>Una reserva o un resultado incierto requieren comprobar lo ocurrido antes de otra acción.</p>`;
      }else{
        const base=item.kind==='request'?'/v1/operator/requests/':'/v1/operator/intakes/';
        const data=await client(base+encodeURIComponent(item.id));if(!current())return;
        const institutional=item.kind==='request',p=institutional?data.payload:data.intake;
        if((institutional?data.state:p.operator_review_status)!==item.state)throw new Error('La solicitud cambió. Actualizá Inicio antes de decidir.');
        const partnerCampaign=institutional&&p._partner_campaign;
        const partnerPlan=institutional&&p._partner_plan;
        const systems=institutional?p.systems:data.systems;
        panel.innerHTML=institutional?`<h3>Solicitud de ${E(p.organization_name)}</h3><p>${E(p.contact_name)} · ${E(p.contact_role)} · ${E(p.contact_email)}</p><p>${E(p.organization_sector)} · ${E(p.organization_department)}, ${E(p.organization_province)}</p><p>Período: ${E(p.allowed_start_date)} al ${E(p.allowed_end_date)} · ${E(p.campaign_difficulty)}</p><p>${E(p.campaign_goal||'')}</p><h4>Destinatarios</h4><ul>${(p.participants||[]).map(x=>`<li>${E(x.first_name)} ${E(x.last_name)} · ${E(x.email)} · ${E(x.area)} · ${E(x.role)}</li>`).join('')}${(p.shared_mailboxes||[]).map(x=>`<li>${E(x.label)} · ${E(x.email)} · ${E(x.area)}</li>`).join('')}</ul>`:`<h3>Solicitud recibida</h3><p>${E(p.contact_name)} · ${E(p.contact_role)} · ${E(p.contact_email)}</p><p>Alcance autorizado: ${E(p.authorized_scope)}</p><p>Período: ${E(p.allowed_start_date)} al ${E(p.allowed_end_date)}</p><p>${E((data.recipient_counts||[]).map(x=>`${x.count} ${x.recipient_type==='shared_mailbox'?'casillas compartidas':'personas'}`).join(' · '))}</p>`;
        if(partnerCampaign)panel.innerHTML=`<h3>${E(p.campaign_title)}</h3><p>Solicitud de Partner · ${E(p.organization_name)}</p><p>Fechas propuestas: ${E(p.allowed_start_date)} al ${E(p.allowed_end_date)}</p><p>${E(p.campaign_goal||'')}</p>`;
        if(partnerPlan)panel.innerHTML=`<h3>${E(item.name)}</h3><p>${E(p.organization_name)}</p><p>${E(p.request)}</p>`;
        panel.innerHTML+=`${partnerCampaign||partnerPlan?'':`<h4>Sistemas declarados</h4><ul>${(systems||[]).map(s=>`<li>${E(s.name||s.submitted_name)} · ${E(s.declared_usage)}</li>`).join('')}</ul><p>${institutional?'Aprobar esta solicitud incluye sus sistemas declarados.':'Esta decisión corresponde a la solicitud; los sistemas conservan su revisión propia.'}</p>`}<div class="home-task-actions">${['approved','correction_requested','rejected'].map((d,i)=>`<button class="button ${i===0?'approve':i===2?'danger':'secondary'}" type="button" data-inline-decision="${d}">${['Aprobar','Pedir cambios','Rechazar'][i]}</button>`).join('')}</div>`;
        if(institutional&&p._renewal){panel.insertAdjacentHTML('afterbegin',HooklightRenewalDiff.render(p._renewal.changes,p._renewal.period));panel.querySelector('[data-inline-decision="approved"]').textContent=p._renewal.scope_changed?'Aprobar renovación y alcance':'Validar período y aprobar renovación';}
        let busy=false;
        const path=base+encodeURIComponent(item.id)+'/review',key=`hooklight_home_review:${state.user.email}:${path}`;
        let pending=null;try{pending=JSON.parse(sessionStorage.getItem(key)||'null');}catch(_){}
        panel.querySelectorAll('[data-inline-decision]').forEach(b=>b.onclick=async()=>{
          if(busy||!current())return;
          busy=true;row.querySelectorAll('button').forEach(n=>n.disabled=true);
          try{
            const decision=b.dataset.inlineDecision;
            if(pending&&pending.action!==decision)throw new Error('Hay una decisión sin respuesta confirmada. Reintentá la misma decisión.');
            if(!pending){const notes=await ask({title:`${b.textContent} · solicitud`,description:'Revisá los datos de esta fila antes de confirmar.',label:'Observaciones',confirmLabel:b.textContent});if(notes===null||!current())return;
              pending={action:decision,notes,...(institutional?{expected_version:data.version,idempotency_key:crypto.randomUUID()}:{})};
              if(institutional)sessionStorage.setItem(key,JSON.stringify(pending));}
            await client(path,{method:'POST',body:JSON.stringify(pending)});
            sessionStorage.removeItem(key);pending=null;if(current())await render();
          }catch(e){if(current()&&e.name!=='AbortError'){if(e.status&&e.status<500&&![408,429].includes(e.status)){pending=null;sessionStorage.removeItem(key);}message.textContent=pending&&institutional?'No se confirmó la respuesta. Reintentá la misma decisión; conserva su clave.':e.message;}}
          finally{busy=false;if(current())row.querySelectorAll('button').forEach(n=>n.disabled=false);}
        });
      }
      if(!current())return;
      row.dataset.prepared='true';message.textContent=item.kind==='campaign'?'Estado consultado.':'Revisá los datos y confirmá la decisión en esta misma fila.';
      panel.querySelector(`[data-review-decision="${desired}"],[data-inline-decision="${desired}"]`)?.focus();
    }catch(e){if(current()&&e.name!=='AbortError')message.textContent=e.message;}
    finally{if(current()){delete row.dataset.loading;row.querySelectorAll('[data-task-action]').forEach(b=>b.disabled=false);}}
  }
  async function chooseOrganization() {await campaignDialog.open();}
  async function organizationRecipients(version) {
    const result=await api('/v1/operator/intakes');if(version!==generation)return;
    const host=el('navigation-results');
    host.innerHTML=`<article class="detail-panel"><h2>Destinatarios</h2>${result.items.length?'<label for="recipient-intake">Solicitud de origen</label><select id="recipient-intake"><option value="">Elegí una solicitud</option>'+result.items.map(item=>`<option value="${E(item.id)}">${E(new Date(item.created_at).toLocaleDateString('es-AR'))} · ${E(item.individual_count)} personas · ${E(item.shared_mailbox_count)} casillas compartidas</option>`).join('')+'</select><div data-organization-recipients></div>':'<p>Esta organización todavía no tiene solicitudes con destinatarios.</p>'}</article>`;
    const select=host.querySelector('select');let ticket=0;
    if(select)select.onchange=async()=>{
      const id=select.value,requestId=++ticket,target=host.querySelector('[data-organization-recipients]');
      if(!id){target.replaceChildren();return;}target.textContent='Cargando…';
      try{const data=await api(`/v1/operator/intakes/${encodeURIComponent(id)}/recipients?include_individual_detail=false`);if(version!==generation||requestId!==ticket)return;
        target.innerHTML=data.recipients.length?`<ul>${data.recipients.map(member=>`<li><strong>${E(member.shared_mailbox_label||member.name)}</strong> · ${E(member.recipient_type==='shared_mailbox'?'Casilla compartida':'Persona')}${member.email?` · ${E(member.email)}`:''}</li>`).join('')}</ul>`:'<p>Esta solicitud no tiene destinatarios disponibles.</p>';
      }catch(error){if(version===generation&&requestId===ticket&&error.name!=='AbortError')target.textContent=error.message;}
    };
  }
  async function organizationAdmin(value,version) {
    if(!isAdmin())return;
    const review=await api(`/v1/operator/organizations/${encodeURIComponent(value.id)}/review`);
    if(version!==generation)return;
    const panel=document.createElement('details');panel.className='organization-admin auxiliary-tools';panel.open=currentRoute?.tab==='review';
    const date=value=>value?new Date(value).toLocaleString('es-AR'):'';
    panel.innerHTML=`<summary>Revisión de esta organización</summary><div class="organization-review-status">${chip(review.state)}${review.reviewed_at?`<p>${E(review.reviewed_by_name||'Operador')} · <time datetime="${E(review.reviewed_at)}">${E(date(review.reviewed_at))}</time></p><p>${E(review.reason)}</p>`:'<p>Pendiente de revisión. Todavía no se registró una decisión.</p>'}</div><form><label>Motivo de la decisión<textarea name="reason" required minlength="10" maxlength="1000" rows="3"></textarea></label><div class="review-decision-actions">${[['approved','Aprobar','primary'],['correction_requested','Requiere corrección','secondary'],['rejected','Rechazar','danger']].map(([decision,label,tone])=>`<button class="button ${tone}" name="decision" value="${decision}" type="submit">${label}</button>`).join('')}</div><p role="status" data-review-message></p></form>${review.history.length?`<details class="organization-review-history"><summary>Historial de decisiones (${review.history.length})</summary><ol>${review.history.map(item=>`<li>${chip(item.decision)} <strong>${E(item.actor_name||'Operador')}</strong> · <time datetime="${E(item.reviewed_at)}">${E(date(item.reviewed_at))}</time><p>${E(item.reason)}</p></li>`).join('')}</ol></details>`:''}`;
    const info=document.createElement('section');info.className='organization-review-data';
    info.innerHTML=`<h3>Datos de la organización</h3><dl class="detail-grid"><div class="detail-field"><dt>Sector</dt><dd>${E(review.industry||'Sin informar')}</dd></div><div class="detail-field"><dt>Cantidad de empleados</dt><dd>${E(review.employee_count_estimate??'Sin informar')}</dd></div></dl><h3>Sedes</h3><ul>${(review.sites||[]).map(site=>`<li><strong>${E(site.name)}</strong> · ${['country','province','department','locality'].map(key=>E(site[key]||'Sin informar')).join(' · ')}</li>`).join('')||'<li>Sedes sin informar.</li>'}</ul>`;
    panel.querySelector('summary').after(info);
    if(currentRoute?.tab==='review')el('navigation-results').replaceChildren(panel);else el('navigation-results').append(panel);
    panel.querySelector('form').onsubmit=async event=>{
      event.preventDefault();const form=event.currentTarget,decision=event.submitter?.value;if(!decision||!form.reportValidity())return;
      const buttons=[...form.querySelectorAll('button')];buttons.forEach(button=>button.disabled=true);
      try{await api(`/v1/operator/organizations/${encodeURIComponent(value.id)}/review`,{method:'POST',body:JSON.stringify({expected_version:review.version,decision,reason:form.elements.reason.value.trim()})});if(version===generation)await render();}
      catch(error){if(version===generation&&error.name!=='AbortError')form.querySelector('[data-review-message]').textContent=error.message;}
      finally{buttons.forEach(button=>button.disabled=false);}
    };
  }
  async function listing(view,version,params={},targetTab='',{deferEmpty=false}={}) {
    const visibleFilters=currentRoute?.view==='resource'?{include_tests:true,include_archived:true}:filters();
    const result=await request('/v1/operator/resources/'+view,{...visibleFilters,...params,...(pageCursor?{cursor:pageCursor}:{})});
    if(version!==generation)return;
    const items=result.items;
    el('navigation-results').innerHTML=`${currentRoute?.view==='pending'?`<p class="pending-results-count" role="status">${result.total} resultados</p>`:''}${resource&&!(resource.kind==='organization'&&internal())?`<div class="collection-heading"><h2>${{campaigns:'Campañas',emails:'Correos',revisions:'Versiones'}[view]||'Recursos'}</h2></div>`:''}${items.length?`<div class="resource-grid${currentRoute?.view==='intakes'?' request-list':''}">${items.map(item=>card(item,{targetTab})).join('')}</div>`:deferEmpty?'':empty(currentRoute?.view==='intakes'?'intakes':view)}`;
    el('navigation-count').textContent=currentRoute?.view==='pending'?'':currentRoute?.view==='intakes'?`${items.length} solicitudes en esta página`:`${result.total} resultados`;
    el('navigation-pagination').hidden=!result.next_cursor&&!cursors.length;
    el('navigation-next').disabled=!result.next_cursor;el('navigation-next').onclick=()=>{cursors.push(pageCursor);pageCursor=result.next_cursor;render(false);};el('navigation-previous').disabled=!cursors.length;
    if(view==='emails'&&resource?.kind==='campaign')await flow.selection(el('navigation-results'),resource,items);
    return result;
  }
  function resourceHeading(value) {
    el('navigation-panel').dataset.kind=value.kind;
    el('navigation-icon').textContent=icons[value.kind];el('navigation-kind').textContent=labels[value.kind];el('navigation-title').textContent=N.human(value);
    el('navigation-description').textContent={organization:'Campañas y solicitudes de esta organización.',campaign:'Correos y operación de esta campaña.',email:'Contenido, aprobación e historial del correo.',revision:'Versión conservada en el historial de este correo.',intake:'Revisión institucional de la solicitud.'}[value.kind];
    el('navigation-state').innerHTML=chip(value.state);
    const org=parents.find(p=>p.kind==='organization'), campaign=parents.find(p=>p.kind==='campaign');
    const actions=[];
    if(value.kind==='organization'&&internal())actions.push(buttonLink(N.href(value,'intakes'),'Revisar solicitudes'));
    if(value.kind==='organization'&&isAdmin()){
      actions.push('<button class="button secondary" data-renew-authorization type="button">Renovar autorización</button>');
      actions.push(buttonLink(N.href(value,'monitoring'),'Mapa y resultados de las sedes'));
    }
    if(value.kind==='campaign') {if(canCreate())actions.push('<button class="button primary" data-create-email type="button">+ Nuevo correo</button>');if(isAdmin()&&value.metadata?.execution_mode==='local_live_test')actions.push(buttonLink(N.href(value,'live'),'Live Test'));}
    if(canCreate()&&['campaign','email'].includes(value.kind)||isAdmin()&&value.kind==='organization')actions.push('<button data-edit-resource class="button quiet" type="button">Editar</button>');
    el('navigation-actions').innerHTML=actions.join('');
    const renew=el('navigation-actions').querySelector('[data-renew-authorization]');
    if(renew)renew.onclick=async()=>{const version=generation;renew.disabled=true;try{const result=await api('/v1/operator/organizations/'+encodeURIComponent(value.id)+'/renewal-link',{method:'POST'});if(version!==generation)return;const box=document.createElement('div');box.className='detail-panel';box.innerHTML='<p>Enlace privado de renovación · vence en 7 días. Compartilo únicamente con el responsable autorizado.</p><label>Enlace para el responsable<input readonly aria-label="Enlace privado de renovación"></label><p role="status">Enlace generado.</p>';box.querySelector('input').value=new URL(result.url,location.origin).href;el('navigation-actions').append(box);box.querySelector('input').select();}catch(error){if(version===generation)onError(error);}finally{if(version===generation)renew.disabled=false;}};
    if(value.kind==='campaign')el('navigation-summary').innerHTML=`<div class="campaign-summary"><span>${value.metadata?.is_active?'Campaña activa':'Campaña sin activar'}</span><span>${value.metadata?.results_closed_at?'Resultados cerrados':'Resultados abiertos'}</span></div>${value.metadata?.campaign_goal?'<p>'+E(value.metadata.campaign_goal)+'</p>':''}`;
    if(org&&currentRoute.tab)el('navigation-actions').replaceChildren();
  }
  async function emailWorkspace(value,version,r) {
    const email=value.kind==='email'?value:parents.find(p=>p.kind==='email');
    const campaign=parents.find(p=>p.kind==='campaign');
    let editable=false,reviewReferences=false;
    el('main-content').classList.add('is-email-detail');
    el('workspace-tabs').hidden=true;
    el('navigation-description').textContent='Revisión individual · '+N.human(campaign||{kind:'campaign',name:value.campaign_name});
    const host=el('navigation-summary');host.replaceChildren();
    const intro=document.createElement('div');intro.className='email-review-context';
    const back=document.createElement('a');back.className='button quiet';back.textContent='← Volver a Contenido';
    back.href=N.href(campaign||{kind:'campaign',id:value.campaign_id},'content');intro.append(back);
    const note=document.createElement('p');note.className='help-copy';note.textContent='Revisá el contenido, sus destinatarios y el historial de este correo. La aprobación individual queda registrada para la revisión de la campaña.';intro.append(note);host.append(intro);
    emailHost.replaceChildren();host.append(emailHost);
    const latest=email.metadata?.latest_revision_id,count=email.metadata?.revision_count||0;
    if(count&&latest)await N.panelRead(emailHost,'Contenido del correo',()=>singleReviewer.loadSingle(email.campaign_id,email.id,value.kind==='revision'?value.id:null,latest,count),()=>version===generation);
    else emailHost.innerHTML='<div class="detail-panel"><h2>Contenido</h2><p>Todavía no hay contenido generado para este correo.</p></div>';
    if(version!==generation)return;
    const recipients=document.createElement('div');host.append(recipients);
    await N.panelRead(recipients,'Destinatarios de este correo',async()=>{editable=await flow.recipients(recipients,email,canCreate(),capability=>{reviewReferences=capability.can_review_references===true;});},()=>version===generation);
    if(version!==generation)return;
    if(!editable)el('navigation-actions').replaceChildren();
    if((editable||reviewReferences)&&value.kind==='email'){
      const tools=document.createElement('details');tools.className='detail-panel email-generation';tools.open=!count;
      const title=document.createElement('summary');title.textContent=count?'Generar una nueva versión':'Generar contenido';tools.append(title);
      const body=document.createElement('div');tools.append(body);host.append(tools);
      await N.panelRead(body,'Nueva versión',()=>flow.generation(body,email,true),()=>version===generation);
    }
  }
  async function resolve(r,version) {
    if(r.kind==='request'){
      if(!isAdmin())throw new Error('Sección no disponible.');await context(null,version);if(version!==generation)return;
      const pendingOwner=await api('/v1/operator/organization-detail/pending/'+encodeURIComponent(r.id));if(version!==generation)return;
      if(pendingOwner.enabled&&pendingOwner.organization_id){
        await context(pendingOwner.organization_id,version);if(version!==generation)return;
        const org=await api('/v1/operator/resources/organizations/'+encodeURIComponent(pendingOwner.organization_id)+'?scope=global');if(version!==generation)return;
        const value={kind:'request',id:r.id,organization_id:org.id,name:'Solicitud de simulación'};
        resource=value;parents=[org,value];showShell();breadcrumbs();sidebar();resourceHeading(value);
        await organizationDetail.mount(el('navigation-results'),value,'');if(version!==generation)return;
        el('main-content').classList.add('is-organization-detail');el('main-content').classList.remove('is-pending-detail');
        el('workspace-tabs').hidden=true;el('navigation-summary').replaceChildren();el('navigation-actions').replaceChildren();return;
      }
      el('navigation-panel').dataset.kind='request';el('navigation-kind').textContent='Solicitud';el('navigation-description').textContent='Revisá los datos antes de crear o vincular una organización.';
      el('navigation-back').hidden=false;el('navigation-back').textContent='← Volver';el('navigation-back').href='#/review?type=organizations';
      el('breadcrumbs').innerHTML='<a href="#/global">Hooklight</a><span>›</span><a href="#/review?type=organizations">Pendientes</a><span>›</span><span>Solicitud recibida</span>';
      await flow.request(el('navigation-results'),r.id);if(version===generation){const extra=document.createElement('div');el('navigation-results').append(extra);await N.panelRead(extra,'Estado de la solicitud',()=>pendingDetail({kind:'request',id:r.id},version),()=>version===generation);}return;
    }
    if(isAdmin())await context(null,version);
    else if(r.kind==='organization'||r.organization_id)await context(r.kind==='organization'?r.id:r.organization_id,version);
    if(version!==generation)return;
    const ownership={};for(const field of ['organization_id','campaign_id','email_id'])if(r[field])ownership[field]=r[field];
    const params={scope:isAdmin()?'global':'organization',...ownership};
    const value=await api(`/v1/operator/resources/${{organization:'organizations',campaign:'campaigns',email:'emails',revision:'revisions',intake:'intakes'}[r.kind]}/${encodeURIComponent(r.id)}?${new URLSearchParams(params)}`);
    if(version!==generation)return;
    const chain=[];
    if(value.kind!=='organization')chain.push(await api(`${value.owner_url||'/v1/operator/resources/organizations/'+value.organization_id}?${new URLSearchParams(params)}`));
    if(['email','revision'].includes(value.kind))chain.push(await api(`/v1/operator/resources/campaigns/${encodeURIComponent(value.campaign_id)}?${new URLSearchParams({scope:params.scope,organization_id:value.organization_id})}`));
    if(value.kind==='revision')chain.push(await api(`/v1/operator/resources/emails/${encodeURIComponent(value.email_id)}?${new URLSearchParams({scope:params.scope,organization_id:value.organization_id,campaign_id:value.campaign_id})}`));
    await context(value.organization_id,version);if(version!==generation)return;
    resource=value;parents=[...chain,value];
    const canonical=N.href(value,r.tab)+(r.create?'?create=campaign':'')+(r.stage?'&stage='+r.stage:'');if(location.hash!==canonical)history.replaceState(history.state||{},'',canonical);
    showShell();breadcrumbs();sidebar();resourceHeading(value);workspaceTabs(value);
    if(['organization','intake'].includes(value.kind)){
      const handled=await organizationDetail.mount(el('navigation-results'),value,r.tab);if(version!==generation)return;
      if(handled){el('main-content').classList.add('is-organization-detail');el('main-content').classList.remove('is-pending-detail');
        el('workspace-tabs').hidden=true;el('navigation-summary').replaceChildren();el('navigation-actions').replaceChildren();return;}
    }

    if(value.kind==='campaign'&&r.tab==='problem'){
      if(!internal())throw new Error('Sección no disponible.');
      const group=await pendingDetail(value,version);if(version!==generation)return;
      el('workspace-tabs').hidden=true;el('navigation-summary').replaceChildren();el('navigation-actions').replaceChildren();
      el('main-content').classList.add('is-pending-detail');
      el('navigation-title').textContent='Envío con problema';
      el('navigation-description').textContent=N.human(value)+(value.organization_name?' · '+value.organization_name:'');
      el('navigation-kind').textContent='Revisión de envío';
      el('navigation-state').innerHTML='<span class="state-chip error">Requiere atención</span>';
      await flow.reviewProblem(el('navigation-results'),value,{attentionState:group?.state});return;
    }
    if(value.kind==='campaign'&&internal()&&r.tab!=='live'){
      el('workspace-tabs').hidden=true;el('navigation-summary').replaceChildren();el('navigation-actions').replaceChildren();
      // Compatibility links resolve inside the single campaign panel.
      const tab=N.campaignTab(r);
      if(await campaignDetail.mount(el('navigation-results'),value,tab)){
        if(version!==generation)return;
        el('main-content').classList.remove('is-pending-detail');
        if(r.stage)history.replaceState(history.state||{},'',N.href(value,tab));
        return;
      }
      if(version!==generation)return;
      el('navigation-results').innerHTML='<article class="detail-panel"><h2>Panel de campaña no disponible</h2><p>El nuevo panel requiere la actualización del servicio LOCAL. Volvé a Pendientes para continuar con otras revisiones.</p><a class="button secondary" href="#/review?type=campaigns">Volver a Pendientes</a></article>';return;
    }
    if(['email','revision'].includes(value.kind)){await emailWorkspace(value,version,r);el('navigation-results').replaceChildren();return;}
    if(value.kind==='intake'){activateSection('intakes');await loadIntakeDetail(value.id);return;}
    if(value.kind==='organization'&&r.tab==='review'){
      if(!isAdmin())throw new Error('Sección no disponible.');
      el('navigation-description').textContent='Revisá los datos y registrá la decisión sobre esta organización.';
      el('navigation-back').href='#/review?type=organizations';
      await organizationAdmin(value,version);if(version===generation){const extra=document.createElement('div');el('navigation-results').append(extra);await N.panelRead(extra,'Estado de revisión',()=>pendingDetail(value,version),()=>version===generation);}return;
    }
    if(value.kind==='organization'&&r.tab&&r.tab!=='overview') {
      if(r.tab==='monitoring'&&isAdmin()){await metrics(value.id,version);return;}
      if(r.tab==='recipients'&&internal()){await organizationRecipients(version);return;}
      if(!internal()||r.tab==='audit'&&!isAdmin()||!['intakes','academy','guard','audit'].includes(r.tab))throw new Error('Sección no disponible.');
      activateSection(r.tab);return;
    }
    if(r.tab&&r.tab!=='content'&&value.kind!=='organization') {
      if(!internal()&&r.tab!=='monitoring'||!['drafts','schedule','monitoring','live'].includes(r.tab))throw new Error('Sección no disponible.');
      if(r.tab==='live'&&!isAdmin())throw new Error('Sección no disponible.');
      activateSection(r.tab);
      for(const id of ['draft-campaign-id','monitoring-campaign-id'])el(id).value=value.campaign_id||value.id;
      if(r.tab==='schedule'){await manifestSchedule.load();el('schedule-campaign-id').value=value.campaign_id||value.id;await manifestSchedule.choose();await flow.execution(el('mailpit-execution'),value.campaign_id||value.id);}
      if(r.tab==='live'){await loadLiveTests();if(version!==generation)return;el('live-campaign').value=value.campaign_id||value.id;await N.panelRead(el('live-review'),'Vista previa de la prueba',()=>reviewLiveTest(),()=>version===generation);}
      if(r.tab==='drafts')await loadDrafts(value.campaign_id||value.id);
      if(r.tab==='monitoring')await loadMonitoring(value.campaign_id||value.id);
      return;
    }
    if(value.kind==='organization') {
      organizationDirectory.information(el('navigation-summary'),value);
      // Reuse B03's complete, permissioned creation; no Organization/Email CRUD here.
      if(internal())await campaignCreator.load({showList:false});
      if(version!==generation)return;
      if(r.create&&canCreate())campaignCreator.open();
      await listing('campaigns',version,{organization_id:value.id});
      if(version===generation)await organizationAdmin(value,version);
    }
    else el('navigation-results').innerHTML=buttonLink(N.href(value,'monitoring'),'Ver resultados',true);
  }
  function updateAlerts(values) {
    alerts=values||[];el('organization-alerts').replaceChildren();
    // Only the affected Campaign carries its operational warning. Pending is a
    // separate B12 destination, never disguised as a notification/unread inbox.
    if(resource?.kind!=='campaign'||currentRoute?.tab&&currentRoute.tab!=='content')return;
    const relevant=alerts.filter(a=>a.campaign_id===resource.id&&a.organization_id===resource.organization_id);
    if(!relevant.length)return;
    el('organization-alerts').innerHTML=`<article class="notice contextual-attention"><strong>Esta campaña requiere atención</strong><span>${E(statusMap[relevant[0].state]?.[0]||'Revisá su estado antes de continuar.')}</span>${isAdmin()?buttonLink(N.href(resource,'live'),'Revisar Live Test'):''}</article>`;
  }
  async function liveEntry(version) {
    const result=await api('/v1/operator/live-tests');if(version!==generation)return;
    el('navigation-count').textContent=`${result.items.length} resultados`;
    el('navigation-results').innerHTML=result.items.length?`<div class="resource-grid">${result.items.map(item=>card({kind:'campaign',id:item.campaign_id,name:item.name,organization_id:item.organization_id,state:item.state,metadata:{}},{live:true})).join('')}</div>`:'<div class="navigation-empty"><span class="empty-icon" aria-hidden="true">↗</span><h2>Todavía no hay campañas locales disponibles.</h2><p>La preparación de nuevas campañas con nombres elegidos tendrá su propia operación explícita.</p></div>';
    testingTools(el('navigation-results'));
  }
  function testingTools(host){
    host.insertAdjacentHTML('beforeend',`<aside class="testing-tools"><div><h2>Servicios y diagnóstico LOCAL</h2><p>Consultá el estado del equipo y abrí Mailpit u otras herramientas.</p></div>${buttonLink('/local/','Abrir diagnóstico')}</aside>`);
  }
  async function allPages(path,version,params={}){
    const items=[];let cursor=null;const seen=new Set();
    do{
      const page=await request(path,{...params,limit:100,...(cursor?{cursor}:{})});
      if(version!==generation)return [];
      items.push(...page.items);cursor=page.next_cursor;
      if(cursor&&seen.has(cursor))throw new Error('No se pudo completar la lectura. Volvé a intentar.');
      if(cursor)seen.add(cursor);
    }while(cursor);
    return items;
  }
  async function loadReviewQueue(version){
    if(reviewQueueRead&&reviewQueueVersion===version)return reviewQueueRead;
    reviewQueueVersion=version;
    reviewQueueRead=(async()=>{
      const items=await allPages('/v1/operator/resources/pending',version,{scope:isAdmin()?'global':'organization',include_requests:isAdmin(),include_tests:true,include_archived:false});
      return N.groupReview(items);
    })();
    return reviewQueueRead;
  }
  async function pendingDetail(value,version){
    const groups=await loadReviewQueue(version);if(version!==generation)return null;
    const group=groups.find(g=>g.sources.some(s=>s.kind===value.kind&&s.id===value.id)||value.kind==='campaign'&&g.kind==='campaign'&&g.id===value.id&&g.organization_id===value.organization_id);
    el('navigation-back').hidden=false;el('navigation-back').href=pendingReturn;
    el('breadcrumbs').innerHTML=`<ol><li><a href="#/global">Hooklight</a></li><li><a href="${E(pendingReturn)}">Pendientes</a></li><li><span aria-current="page">${E(group?.name||value.name||el('navigation-title').textContent)}</span></li></ol>`;
    if(!group)return null;
    el('navigation-kind').textContent=N.reviewLabels[group.review_subtype];el('navigation-state').innerHTML=`<span class="pending-card-state">Pendiente de revisión</span>${group.correction_requested?' <span class="pending-correction">Corrección pedida</span>':''}`;
    if(N.reviewType(group)==='organizations'){
      const others=group.sources.filter(s=>!(s.kind===value.kind&&s.id===value.id));
      if(others.length)el('navigation-results').insertAdjacentHTML('afterbegin',`<aside class="pending-sources"><h2>Asuntos de esta empresa</h2><p>Una sola empresa en Pendientes. Cada decisión conserva su revisión.</p><ul>${others.map(source=>`<li><a href="${E(N.href(source,source.kind==='organization'?'review':''))}">${E(source.kind==='organization'?'Datos de la empresa':source.metadata?.review_purpose==='authorization_renewal'?'Solicitud de nueva simulación':'Solicitud de alta')}</a>${source.state==='correction_requested'?' · Corrección pedida':''}</li>`).join('')}</ul></aside>`);
    }
    return group;
  }
  async function review(version,r){
    if(!internal())throw new Error('Sección no disponible.');
    el('navigation-description').textContent='Todo lo que espera tu revisión. Lo más urgente, primero.';
    el('navigation-back').hidden=true;el('navigation-icon').innerHTML=navIcon('pending');
    const items=await loadReviewQueue(version);if(version!==generation)return;
    const categories={organizations:'Organizaciones',campaigns:'Campañas'},host=el('navigation-results');
    const savedPageSize=Number(new URLSearchParams(location.hash.split('?')[1]||'').get('per_page'));let pageSize=[15,25,50].includes(savedPageSize)?savedPageSize:15;
    let types=String(r.type||'').split(',').map(type=>type==='requests'?'organizations':type).filter(type=>categories[type]);types=[...new Set(types)];
    let subs=String(r.sub||'').split(',').filter(sub=>N.reviewLabels[sub]&&types.includes(['new','renewal','plan'].includes(sub)?'organizations':'campaigns'));
    let query=r.query||'',correction=r.correction==='1',page=Math.max(0,(Number(r.page)||1)-1);
    pendingReturn=location.hash;
    const save=()=>{const p=new URLSearchParams();if(types.length)p.set('type',types.join(','));if(subs.length)p.set('sub',subs.join(','));if(query)p.set('q',query);if(correction)p.set('correction','1');if(r.reason)p.set('reason',r.reason);if(page)p.set('page',page+1);if(pageSize!==15)p.set('per_page',pageSize);history.replaceState(history.state||{},'','#/review'+(p.size?'?'+p:''));pendingReturn=location.hash;el('navigation-panel').dataset.route=location.hash;};
    const results=()=>{
      const filtered=N.filterReview(items,{types,subtypes:subs,query,correction,reason:r.reason||''}),pages=Math.max(1,Math.ceil(filtered.length/pageSize));page=Math.min(page,pages-1);
      el('navigation-count').textContent='';
      host.querySelector('[data-pending-results]').innerHTML=`<div class="pending-results-heading"><strong class="pending-results-count" role="status">${filtered.length} resultados</strong><div class="pending-results-tools"><span title="Primero vence pronto, luego mayor antigüedad y al final sin apuro">↓ Prioridad automática</span><label>Por página <select data-pending-page-size aria-label="Pendientes por página">${[15,25,50].map(size=>`<option value="${size}" ${size===pageSize?'selected':''}>${size}</option>`).join('')}</select></label></div></div>${filtered.length?`<div class="resource-grid review-list pending-list">${filtered.slice(page*pageSize,(page+1)*pageSize).map(reviewRow).join('')}</div>`:'<div class="navigation-empty"><h2>No hay pendientes para estos filtros.</h2><p>Probá otro nombre o cambiá los chips.</p></div>'}<div class="pending-pagination"><span>${filtered.length?`${page*pageSize+1}–${Math.min((page+1)*pageSize,filtered.length)} de ${filtered.length}`:'0 resultados'}</span><div><button type="button" class="button quiet" data-review-prev ${page===0?'disabled':''}>Anterior</button><span>Página ${page+1} de ${pages}</span><button type="button" class="button quiet" data-review-next ${page+1>=pages?'disabled':''}>Siguiente</button></div></div>`;
      host.querySelector('[data-pending-page-size]').onchange=event=>{pageSize=Number(event.target.value);page=0;results();save();};
      host.querySelector('[data-review-prev]').onclick=()=>{page--;results();save();};host.querySelector('[data-review-next]').onclick=()=>{page++;results();save();};
    };
    const draw=()=>{
      if(version!==generation)return;
      host.innerHTML=`<div class="pending-search-row"><label class="pending-search"><span class="sr-only">Buscar empresa o campaña</span>${navIcon('search')}<input type="search" name="q" autocomplete="off" data-pending-search placeholder="Buscar empresa o campaña" value="${E(query)}" maxlength="160"></label><label class="pending-only-correction"><input type="checkbox" data-pending-correction ${correction?'checked':''}>Solo con corrección pedida</label></div><div class="review-filters pending-primary" role="group" aria-label="Tipo de pendiente">${Object.entries(categories).map(([type,label])=>`<button class="review-toggle" type="button" data-review-type="${type}" aria-pressed="${types.includes(type)}">${navIcon(type==='organizations'?'organization':'campaign')}${label}<span>${items.filter(item=>N.reviewType(item)===type).length}</span></button>`).join('')}</div><div class="pending-secondary">${types.map(type=>`<div role="group" aria-label="${categories[type]}"><span>${categories[type]}</span>${(type==='organizations'?['new','renewal','plan']:['review','problem']).map(sub=>`<button class="review-toggle" type="button" data-review-sub="${sub}" aria-pressed="${subs.includes(sub)}">${N.reviewLabels[sub]}<span>${items.filter(i=>i.review_subtype===sub).length}</span></button>`).join('')}</div>`).join('')}</div><p class="pending-filter-note">${types.length===1?'Elegí un subtipo para afinar la lista.':'Ambos o ninguno = todos los pendientes.'}</p>${r.reason?'<p class="help-copy">Vista filtrada por el asunto del enlace. <a href="#/review">Ver todos los pendientes</a></p>':''}<div data-pending-results></div>`;
      host.querySelectorAll('[data-review-type]').forEach(button=>button.onclick=()=>{const type=button.dataset.reviewType;types=types.includes(type)?types.filter(t=>t!==type):[...types,type];subs=subs.filter(sub=>types.includes(['new','renewal','plan'].includes(sub)?'organizations':'campaigns'));page=0;draw();save();});
      host.querySelectorAll('[data-review-sub]').forEach(button=>button.onclick=()=>{const sub=button.dataset.reviewSub;subs=subs.includes(sub)?subs.filter(s=>s!==sub):[...subs,sub];page=0;draw();save();});
      const searchInput=host.querySelector('[data-pending-search]');
      const filterFromSearch=event=>{if(version!==generation||currentRoute?.view!=='review'||event.isComposing)return;const next=event.currentTarget.value;if(next===query)return;query=next;page=0;results();save();};
      for(const event of ['input','search','change'])searchInput.addEventListener(event,filterFromSearch);
      host.querySelector('[data-pending-correction]').onchange=event=>{correction=event.target.checked;page=0;results();save();};results();
    };draw();
  }

  async function metrics(organizationId=null,version=generation){
    if(!isAdmin())throw new Error('Sección no disponible.');
    if(version!==generation)return;
    el('navigation-description').textContent='';
    await metricsDashboard.mount(el('navigation-results'),{organizationId,readScope:scope(),actionsTarget:organizationId?null:el('navigation-actions')});
  }
  async function administration(version){
    if(!isAdmin())throw new Error('Sección no disponible.');
    el('navigation-description').textContent='Productos, permisos y gestión de Partner por empresa.';
    const organizations=await allPages('/v1/operator/resources/organizations',version,{include_tests:true,include_archived:false});if(version!==generation)return;
    const host=el('navigation-results');
    host.innerHTML=`<label class="admin-organization">Empresa<select data-admin-organization><option value="">Elegí una empresa</option>${organizations.map(org=>`<option value="${E(org.id)}">${E(N.human(org))}</option>`).join('')}</select></label><div data-admin-products><div class="navigation-empty"><h2>Elegí la empresa que querés administrar.</h2><p>Sus permisos y productos se consultan al seleccionarla.</p></div></div>`;
    let selection=0;
    host.querySelector('select').onchange=async event=>{
      const selected=event.target.value,ticket=++selection,target=host.querySelector('[data-admin-products]');
      if(!selected){target.innerHTML='<div class="navigation-empty"><h2>Elegí una empresa.</h2></div>';el('navigation-count').textContent='';return;}
      event.target.disabled=true;target.textContent='Consultando productos…';
      try{
        await context(selected,version);if(version!==generation||ticket!==selection)return;
        const [guard,partner]=await Promise.allSettled([api('/v1/guard/status'),api('/v1/partner/portfolios')]);if(version!==generation||ticket!==selection)return;
        const org=organizations.find(item=>item.id===selected),g=guard.status==='fulfilled'?guard.value:null;
        el('navigation-count').textContent='4 resultados · productos';
        target.innerHTML=`<div class="resource-grid admin-product-list">${[
          ['Simulator','Revisiones, campañas y resultados de esta empresa.',buttonLink(N.href(org),'Abrir campañas'),'Gestión operativa','neutral'],
          ['Verify','El plan Plus se administra por visitante autorizado.', '<button type="button" class="button secondary" data-verify-form>Gestionar Verify Plus</button>','Plan por visitante','neutral'],
          ['Guard',g?.blocked_reason||'Análisis de correos elegidos por la persona.',buttonLink(N.href(org,'guard'),'Gestionar permiso'),g?g.campaign_active?'Bloqueado por campaña':g.permission_enabled?'Habilitado':'Deshabilitado':'Estado no disponible',g?.permission_enabled?'success':'neutral'],
          ['Academy','Formación y seguimiento de esta empresa.',buttonLink(N.href(org,'academy'),'Abrir formación'),'Gestión de formación','neutral']
        ].map(([name,detail,action,status,tone])=>`<article class="resource-row"><div class="row-name"><h3>${name}</h3><p>${E(detail)}</p></div><span class="state-chip ${tone}">${E(status)}</span><div>${action}</div></article>`).join('')}</div><p class="help-copy">La activación comercial de Simulator y Academy se gestiona en Partner. Los permisos operativos se consultan dentro de cada producto.</p><div data-verify-editor hidden></div><section class="admin-partner"><h2>Gestión de Partner</h2><p>Consultá las carteras Partner en modo de solo lectura.</p><button type="button" class="button secondary" data-open-partner>Abrir gestión de Partner</button></section>`;
        target.querySelector('[data-open-partner]').onclick=()=>{
          const portfolio=partner.status==='fulfilled'&&partner.value.some(p=>p.id===selected)?selected:null;
          HooklightProducts.openPartner(state.token,portfolio);
        };
        target.querySelector('[data-verify-form]').onclick=()=>{
          const editor=target.querySelector('[data-verify-editor]');editor.hidden=!editor.hidden;if(!editor.hidden)verifyPlanForm(editor,version);
        };
      }catch(error){if(version===generation&&ticket===selection)target.textContent=error.message;}
      finally{if(version===generation)event.target.disabled=false;}
    };
  }
  function verifyPlanForm(host,version){
    host.innerHTML='<form class="verify-plan-form"><h2>Plan Verify Plus</h2><label>Identificador del visitante autorizado<input name="visitor" required pattern="[0-9a-fA-F-]{36}" autocomplete="off"><small>Usá el identificador del visitante al que corresponde el plan.</small></label><label>Acción<select name="action"><option value="activate_plus">Activar Plus</option><option value="revoke_plus">Revocar Plus</option></select></label><label>Referencia comercial<input name="reference" required minlength="3" maxlength="240"></label><label><input type="checkbox" required>Confirmo el cambio de plan para este visitante.</label><button type="submit" class="button secondary">Registrar cambio de plan</button><p role="status"></p></form>';
    host.querySelector('form').onsubmit=async event=>{
      event.preventDefault();const form=event.target,button=form.querySelector('button'),action=form.elements.action.value;button.disabled=true;
      try{const result=await api('/v1/operator/verify/plan',{method:'POST',body:JSON.stringify({visitor_id:form.elements.visitor.value.trim(),action,confirmation:action==='activate_plus'?'ACTIVAR_PLUS':'REVOCAR_PLUS',commercial_reference:form.elements.reference.value.trim()})});if(version===generation)form.querySelector('[role="status"]').textContent=result.action==='activate_plus'?'Plan Plus activado.':'Plan Plus revocado.';}catch(error){if(version===generation)form.querySelector('[role="status"]').textContent=error.message;}finally{button.disabled=false;}
    };
  }
  async function render(resetPage=true) {
    if(!state.user)return;
    trackReturn();
    const version=++generation;invalidate();campaignDetail.reset();organizationDetail.reset();el('main-content').classList.remove('is-organization-detail','is-email-detail');flow.reset();metricsDashboard.reset();productWorkspace.resetUsageChart();closePopovers();resource=null;parents=[];alerts=[];
    el('home-status-host').replaceChildren();el('home-status-host').hidden=true;el('home-filter-scope').hidden=true;
    el('workspace-tabs').replaceChildren();el('workspace-tabs').hidden=true;
    el('administration-tools').hidden=true;
    if(resetPage){pageCursor=null;cursors=[];}
    el('navigation-back').onclick=null;activateSection('navigation');el('breadcrumbs').replaceChildren();el('breadcrumbs').hidden=false;el('navigation-back').hidden=true;
    for(const id of ['navigation-results','navigation-actions','navigation-summary','navigation-state'])el(id).replaceChildren();
    el('navigation-panel').dataset.kind='loading';el('navigation-icon').textContent='';el('navigation-kind').textContent='';el('navigation-count').textContent='';el('navigation-title').textContent='Cargando…';el('navigation-description').textContent='';
    el('navigation-results').innerHTML='<div class="loading-skeleton" aria-label="Cargando contenido"><span></span><span></span><span></span></div>';
    el('navigation-search').hidden=true;el('navigation-pagination').hidden=true;el('visual-filters').hidden=true;el('navigation-next').disabled=el('navigation-previous').disabled=true;el('navigation-panel').setAttribute('aria-busy','true');delete el('navigation-panel').dataset.route;
    sidebar();
    try {
      let r=N.route(location.hash);
      if(['pending','intakes'].includes(r.view)){r={...r,view:'review',...(r.view==='intakes'?{type:'organizations'}:{})};const query=new URLSearchParams();for(const key of ['type','state','reason','sub','correction','page'])if(r[key])query.set(key,r[key]);if(r.query)query.set('q',r.query);const size=new URLSearchParams(location.hash.split('?')[1]||'').get('per_page');if(size)query.set('per_page',size);history.replaceState(history.state||{},'','#/review'+(query.size?'?'+query:''));}
      if(r.view==='local'||r.view==='authorized-tests'){location.replace('#/administration/configuration');return;}
      currentRoute=r;
      el('main-content').classList.toggle('is-home',r.view==='home'&&isAdmin());
      el('main-content').classList.toggle('is-organizations',r.view==='organizations');
      el('main-content').classList.toggle('is-campaigns',r.view==='campaigns');
      el('main-content').classList.toggle('is-pending',['review','pending'].includes(r.view));
      el('main-content').classList.toggle('is-pending-detail',r.view==='resource'&&(r.tab==='review'||r.kind==='request'));
      el('main-content').classList.toggle('is-intakes',r.view==='intakes');el('main-content').classList.toggle('is-activity',r.view==='activity');
      if(r.view==='home'&&!isAdmin()){r={view:'resource',kind:'organization',id:state.user.organization_id,tab:''};currentRoute=r;history.replaceState(history.state||{},'',N.href({kind:'organization',id:state.user.organization_id}));}
      if(r.view==='resource')await resolve(r,version);
      else {
        if(isAdmin()&&!['section','hub'].includes(r.view))await context(null,version);if(version!==generation)return;
        showShell();breadcrumbs();sidebar();if(['metrics','activity','campaigns','organizations'].includes(r.view)){el('breadcrumbs').hidden=true;el('navigation-back').hidden=true;}if(r.view!=='home')el('navigation-results').replaceChildren();el('navigation-panel').dataset.kind=r.view;
        const titles={home:'Inicio',organizations:'Organizaciones',campaigns:'Campañas',activity:'Actividad',review:'Pendientes',pending:'Pendientes',search:'Buscar en Hooklight',intakes:'Solicitudes',metrics:'Métricas',recipients:'Destinatarios',local:'Pruebas de envío',live:'Historial de pruebas',administration:'Administración'};
        el('navigation-title').textContent=titles[r.view]||'Organización';el('navigation-icon').innerHTML=navIcons[r.view]?navIcon(r.view):navIcons[{organizations:'organization',campaigns:'campaign',intakes:'intake',metrics:'activity'}[r.view]]?navIcon({organizations:'organization',campaigns:'campaign',intakes:'intake',metrics:'activity'}[r.view]):'';
        if(r.view==='home'){
          el('navigation-icon').textContent='';
          const name=String(state.user.first_name||state.user.display_name||'').trim().split(/\s+/)[0];
          el('navigation-title').textContent=name?`Buen día, ${name}`:'Buen día';
        }
        el('navigation-kind').textContent=r.view==='home'?'Simulator':'';
        el('navigation-description').textContent=({home:'Creá y seguí tus campañas de simulación de principio a fin.',organizations:'Pulsa una organización para abrirla',campaigns:'',intakes:'Revisá las solicitudes antes de vincular o crear una organización.',pending:'Asuntos que requieren una acción.',activity:'Historial de operaciones registradas.',search:'',metrics:'Elegí una campaña para consultar sus métricas e informe.',recipients:'Elegí una organización para consultar sus destinatarios.',local:'Direcciones habilitadas para pruebas e historial de campañas de prueba.',live:'Consultá las campañas de prueba anteriores y su estado.'})[r.view]||'';
        primaryActions(r.view);
        if(r.view==='hub'){
          el('navigation-title').textContent='¿Con qué querés trabajar?';el('navigation-description').textContent='Elegí un producto para empezar.';el('navigation-icon').textContent='';el('navigation-kind').textContent='';el('breadcrumbs').hidden=true;el('navigation-back').hidden=true;el('navigation-results').innerHTML=HooklightProducts.hub();
        }
        else if(r.view==='home'){await home(version);}
        else if(r.view==='organizations'){
          el('breadcrumbs').hidden=true;el('navigation-back').hidden=true;el('navigation-icon').innerHTML=navIcon('organization');el('navigation-description').textContent='';
          const host=el('navigation-results'), list=document.createElement('div');
          host.replaceChildren(list);
          await organizationDirectory.mount(list);
          if (version===generation && el('navigation-actions').querySelector('[data-company-invite]')) await companyInvitations.mount(list);
        }
        else if(r.view==='campaigns'){el('breadcrumbs').hidden=true;el('navigation-back').hidden=true;el('navigation-icon').innerHTML=navIcon('campaign');await campaignDirectory.mount(el('navigation-results'),r.state||'');}
        else if(r.view==='metrics'){await metrics();}
        else if(r.view==='recipients'){if(!internal())throw new Error('Sección no disponible.');el('visual-filters').hidden=false;await listing('organizations',version,{},'recipients');}
        else if(r.view==='review'){await review(version,r);}
        else if(r.view==='authorized-tests'){if(!isAdmin())throw new Error('Sección no disponible.');el('navigation-title').textContent='Destinatarios autorizados';el('navigation-description').textContent='Autorizá únicamente direcciones cuyos titulares aceptaron participar en pruebas LOCAL.';el('breadcrumbs').innerHTML='<ol><li><a href="#/global">Hooklight</a></li><li><span>Pruebas de envío</span></li><li><span aria-current="page">Destinatarios autorizados</span></li></ol>';await authorizedTests.render(el('navigation-results'));if(version===generation)testingTools(el('navigation-results'));}
        else if(r.view==='live'){if(!isAdmin())throw new Error('Sección no disponible.');await liveEntry(version);}
        else if(r.view==='administration'){if(!isAdmin())throw new Error('Sección no disponible.');await productWorkspace.administration(r,version);}
        else if(r.view==='product'){await productWorkspace.product(r,version);}
        else if(r.view==='account'){
          el('navigation-title').textContent='Mi cuenta';el('breadcrumbs').hidden=true;
          await HooklightOrder.account({host:el('navigation-results'),api,E,current:()=>version===generation,endpoint:'/v1/operator/account'});
        }
        else if(r.view==='section'){
          if(!state.user.organization_id||!internal()&&r.tab!=='monitoring'||r.tab==='live'&&!isAdmin()||r.tab==='audit'&&!isAdmin())throw new Error('Sección no disponible.');
          // Preserve existing section aliases, with a real Organization breadcrumb.
          const org=await request('/v1/operator/resources/organizations/'+encodeURIComponent(state.user.organization_id));if(version!==generation)return;parents=[org];breadcrumbs();sidebar();activateSection(r.tab);if(r.tab==='schedule')await manifestSchedule.load();
        } else {
          if(!internal()&&['activity','pending','intakes'].includes(r.view))throw new Error('Sección no disponible.');
          el('navigation-search').hidden=true;el('visual-filters').hidden=r.view==='activity';
          if(r.view==='search'){
            if(Object.hasOwn(r,'query'))el('navigation-query').value=r.query;
            el('header-search-host').querySelector('input').value=el('navigation-query').value;
            if(!el('navigation-query').value.trim())el('navigation-results').innerHTML='<div class="navigation-empty"><span class="empty-icon" aria-hidden="true">⌕</span><h2>Encontrá lo que necesitás</h2><p>Escribí el nombre de una organización, campaña o correo.</p></div>';
            else await listing('search',version,{search:el('navigation-query').value.trim()});
          }else if(r.view==='activity')await activityHistory(version);
          else await listing(r.view,version);
        }
      }
      if(version===generation){const heading=document.querySelector('.panel-section.active h1');heading?.setAttribute('tabindex','-1');if(document.activeElement?.id!=='subscriber-title')heading?.focus({preventScroll:true});if(r.view==='search')search.focus(el('header-search-host'));}
    }catch(error){
      if(version!==generation||error.name==='AbortError'||!state.user)return;
      const unavailable=[403,404,422].includes(error.status)||error.message==='Sección no disponible.';
      parents=[];resource=null;showShell();breadcrumbs();sidebar();activateSection('navigation');el('navigation-panel').dataset.kind=unavailable?'unavailable':'error';el('navigation-icon').textContent='!';el('navigation-kind').textContent='';el('navigation-title').textContent=unavailable?'Recurso no disponible para esta cuenta':'No se pudo abrir este recurso';el('navigation-description').textContent=unavailable?'El recurso no está disponible para esta cuenta o este enlace.':'Volvé a intentarlo o elegí otro destino.';
      if(currentRoute?.view==='home'){el('navigation-title').textContent='No se pudo cargar Inicio';el('navigation-description').textContent=error.message;}
      el('navigation-actions').replaceChildren();el('navigation-summary').replaceChildren();el('navigation-results').innerHTML='<button class="button secondary" id="navigation-retry" type="button">Volver a intentar</button>';el('navigation-retry').onclick=()=>render();
    }finally{if(version===generation){applyReturn();lastRenderedHash=location.hash;el('navigation-panel').setAttribute('aria-busy','false');el('navigation-panel').dataset.route=location.hash;if(state.user&&currentRoute?.view!=='hub'){updateSidebarCounts(version);loadOrganizations().catch(error=>{if(error.name!=='AbortError')console.warn('Directorio no disponible');});}}}
  }
  // Place the existing B03 creation UI next to the organization collection.
  el('navigation-panel').insertBefore(el('context-campaigns'),el('navigation-results'));
  el('administration-tools').append(document.querySelector('.auxiliary-catalog'));
  el('campaign-organization-name').textContent='Campañas';
  el('navigation-search').addEventListener('submit',e=>{e.preventDefault();location.hash='#/search?q='+encodeURIComponent(el('navigation-query').value.trim());});
  let fullSearchTimer=null;el('navigation-query').addEventListener('input',()=>{clearTimeout(fullSearchTimer);fullSearchTimer=setTimeout(()=>{if(currentRoute?.view==='search'){history.replaceState(history.state||{},'','#/search?q='+encodeURIComponent(el('navigation-query').value.trim()));render();}},240);});
  el('main-content').addEventListener('click',e=>{
    if(e.target.closest('[data-create-organization],[data-create-campaign]'))closeNewMenu();
    if(e.target.closest('[data-create-organization]'))editor.open('organization');
    if(e.target.closest('[data-create-campaign]'))chooseOrganization().catch(onError);
    if(e.target.closest('[data-create-email]')&&resource?.kind==='campaign')editor.open('email',resource);
    if(e.target.closest('[data-edit-resource]')&&resource)editor.open('rename',resource);
  });
  el('navigation-previous').onclick=()=>{pageCursor=cursors.pop()||null;render(false);};
  window.addEventListener('hashchange',()=>render());
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&el('home-new')?.open){e.preventDefault();closeNewMenu(true);return;}
    if(e.key==='Escape'&&!document.querySelector('dialog[open]')){const button=['notifications','account'].find(name=>!el(name+'-panel').hidden);closePopovers();if(button)el(button+'-button').focus();}
  });
  el('schedule-campaign-id').addEventListener('change',()=>{
    const id=el('schedule-campaign-id').value;
    if(id&&currentRoute?.view==='resource'&&currentRoute.tab==='schedule'&&resource?.id!==id)location.hash=N.href({kind:'campaign',id},'schedule');
  });
  for(const name of ['notifications','account'])el(name+'-button').addEventListener('click',()=>{const open=el(name+'-panel').hidden;closePopovers();el(name+'-panel').hidden=!open;el(name+'-button').setAttribute('aria-expanded',String(open));if(name==='notifications'&&open)news.refresh();});
  document.addEventListener('click',e=>{if(!e.target.closest('.header-disclosure,.header-search-field,.home-new'))closePopovers();});
  return {render,clearWorkspaces,newCampaign:organization=>campaignDialog.open(organization).catch(onError),refreshExecution:()=>flow.execution(el('mailpit-execution'),el('schedule-campaign-id').value),reset:()=>{generation++;news.reset();clearWorkspaces();selectedProduct='simulation';el('product-switcher').replaceChildren();resource=null;parents=[];alerts=[];updatedAt=null;el('navigation-query').value='';delete el('navigation-panel').dataset.route;for(const id of ['sidebar','breadcrumbs','navigation-results','navigation-actions','navigation-summary','navigation-state','workspace-tabs'])el(id).replaceChildren();closePopovers();},refresh:()=>{return render();},open:(r,tab='')=>{location.hash=N.href(r,tab);},selectOrganization:id=>{location.hash=id==='global'?'#/global':N.href({kind:'organization',id});},updateAlerts};
}
