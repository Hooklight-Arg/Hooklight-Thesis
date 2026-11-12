/* B09: adapt the existing preview only. Selection remains an explicit B08 action. */
function createManifestScheduleController({api, context, escapeHtml, showMessage}) {
  const el = id => document.getElementById(id);
  let epoch = 0, selection = null, agenda = null, preview = null, pending = null, activationPending = null, activationPreview = null, busy = false, model = false;
  const scope = () => `${context().token}:${context().user?.organization_id}:${el('schedule-campaign-id').value}`;
  const base = () => `/v1/operator/campaigns/${encodeURIComponent(el('schedule-campaign-id').value)}`;
  function reset() {epoch++;selection=agenda=preview=pending=activationPending=activationPreview=null;model=false;el('manifest-schedule-period').hidden=true;}
  function format(value) {return new Intl.DateTimeFormat('es-AR',{timeZone:'America/Argentina/Buenos_Aires',dateStyle:'short',timeStyle:'short',hourCycle:'h23'}).format(new Date(value));}
  function render(result, confirmed=false) {
    const target=el('schedule-summary');target.className='detail-panel';target.dataset.manifestAgenda='true';
    const items=result.items || [], labels=new Map(items.map(i=>[i.email_id,i.name]));
    const rows=(result.schedule?.items || []).slice(0,100).map(i=>`<tr><td>${escapeHtml(labels.get(i.email_id)||'Correo seleccionado')}</td><td>${escapeHtml(i.sequence_number)}</td><td>${escapeHtml(format(i.scheduled_at))}</td><td>Planificado</td></tr>`).join('');
    target.innerHTML=`<h2>${confirmed?'Agenda guardada sin enviar':'Selección confirmada y programación'}</h2><p>${escapeHtml(result.campaign_name||'Campaña elegida')} · Buenos Aires</p><p>Agendar no activa ni envía. Activar autoriza la ejecución LOCAL en los horarios confirmados.</p>${(result.blockers||[]).map(b=>`<p class="message">${escapeHtml(b.reason)}</p>`).join('')}<ul>${items.map(i=>`<li>${escapeHtml(i.name)} · ${escapeHtml(i.recipient_count)} destinatarios${i.scheduled_count!==undefined?` · ${escapeHtml(i.scheduled_count)} intenciones programadas`:''}</li>`).join('')}</ul>${result.schedule?`<p>${escapeHtml(result.schedule.items.length)} intenciones planificadas</p><div class="table-wrap"><table><thead><tr><th>Correo</th><th>Orden</th><th>Fecha y hora</th><th>Estado</th></tr></thead><tbody>${rows}</tbody></table></div>`:''}`;
  }
  async function choose() {
    reset();const version=epoch,identity=scope();
    if(!el('schedule-campaign-id').value)return;
    const option=el('schedule-campaign-id').selectedOptions[0];
    model=option.dataset.newModel==='true';
    selection=await api(base()+'/execution-selection');
    if(version!==epoch||identity!==scope())return;
    agenda=await api(base()+'/schedule');
    if(version!==epoch||identity!==scope())return;
    model=agenda.requires_manifest||Boolean(selection.selection);
    el('emails-per-participant').closest('label').hidden=model;el('quick-demo-label').hidden=model;
    el('manifest-schedule-period').hidden=!model;
    if(model&&agenda.authorized_window){
      const window=agenda.authorized_window;
      const localNow=new Date().toLocaleString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'}),today=localNow.slice(0,10);
      el('schedule-start').min=window.allowed_start_date||today;el('schedule-end').max=window.allowed_end_date||'';
      el('schedule-start').value=agenda.schedule?.allowed_start_date||[today,window.allowed_start_date||today].sort().at(-1);
      el('schedule-end').value=agenda.schedule?.allowed_end_date||window.allowed_end_date||'';
      const suggested=new Date(Date.now()+120000).toLocaleString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'}).replace(' ','T').slice(0,16);
      if(el('schedule-first-at'))el('schedule-first-at').value=agenda.schedule?.first_delivery_at?.slice(0,16)||(suggested.slice(0,10)===el('schedule-start').value&&Number(suggested.slice(11,13))>=7&&Number(suggested.slice(11,13))<23?suggested:'');
    }
    const canActivate=['platform_admin','approver'].includes(context().user?.role);
    el('activate-campaign').disabled=model&&(!canActivate||!agenda.schedule||!agenda.usable);
    el('deactivate-campaign').disabled=model&&!canActivate;
    document.querySelector('.activation-card p').textContent=model?'Agendar prepara. Activar autoriza únicamente los correos y horarios confirmados en LOCAL. Requiere Admin o aprobador.':'Solo estará disponible después de confirmar una agenda válida.';
    if(!model)return;
    render({...agenda,items:selection.items||[],blockers:selection.selection?selection.blockers:[{reason:'Confirmá una selección de correos antes de agendar.'}]});
  }
  async function load() {
    reset();el('schedule-campaign-id').replaceChildren(new Option('Elegí una campaña',''));
    if(!context().user||!['platform_admin','campaign_manager','approver'].includes(context().user.role))return;
    const version=epoch,identity=scope(),org=context().user.organization_id;
    let offset=0,hasMore=true;
    while(hasMore){
      const list=await api(`/v1/operator/organizations/${encodeURIComponent(org)}/campaigns?limit=100&offset=${offset}`);
      if(version!==epoch||identity!==scope())return;
      for(const c of list.items){const option=new Option(c.name||'Campaña anterior sin nombre',c.id);option.dataset.newModel=String(c.creation_origin==='explicit_contextual');el('schedule-campaign-id').append(option);}
      hasMore=list.has_more;offset+=100;
    }
  }
  async function action(action) {
    if(!model)return false;
    if(busy)return true;
    if(!selection?.usable)throw new Error(selection?.blockers?.[0]?.reason||'Confirmá una selección válida antes de agendar.');
    const body={selection_id:selection.selection.selection_id,selection_version:selection.selection.version,
      selection_hash:selection.selection.content_hash,expected_version:agenda.expected_version,
      allowed_start_date:el('schedule-start').value,allowed_end_date:el('schedule-end').value,randomization_seed:el('schedule-seed').value,...(el('schedule-first-at')?.value?{first_delivery_at:el('schedule-first-at').value+'-03:00'}:{})};
    const identity=scope(),version=epoch;
    if(action==='confirm'&&!pending){
      if(!preview||JSON.stringify(body)!==preview.input)throw new Error('Previsualizá el período elegido antes de agendar.');
      pending={...body,preview_hash:preview.result.preview_hash,idempotency_key:crypto.randomUUID()};
    }
    busy=true;
    try{
      const result=await api(base()+`/schedule/${action}`,{method:'POST',body:JSON.stringify(action==='confirm'?pending:body)});
      if(version!==epoch||identity!==scope())return true;
      render(result,action==='confirm');
      if(action==='preview'){preview={input:JSON.stringify(body),result};pending=null;}
      else{agenda={...agenda,expected_version:result.expected_version,schedule:result.schedule,usable:true};pending=preview=null;el('activate-campaign').disabled=!['platform_admin','approver'].includes(context().user?.role);}
      showMessage(action==='confirm'?'Agenda guardada. Campaña inactiva; no se envió ningún correo.':'Preview calculado sin guardar ni enviar.',true);
    }catch(error){
      if(error.status===409){pending=preview=null;await choose();}
      throw error;
    }finally{busy=false;}
    return true;
  }
  el('schedule-campaign-id').addEventListener('change',()=>choose().catch(error=>{if(error.name!=='AbortError')showMessage(error.message);}));
  for(const id of ['schedule-start','schedule-end','schedule-seed','schedule-first-at'])el(id)?.addEventListener('input',()=>{if(!pending)preview=null;});
  async function activationSummary() {
    if(!model)return null;
    if(activationPending&&activationPreview)return activationPreview.description;
    const identity=scope(),version=epoch;
    const summary=await api(base()+'/execution/preview',{method:'POST'});
    if(version!==epoch||identity!==scope())throw new Error('Cambió la campaña seleccionada.');
    activationPreview={summary,description:`Se autorizarán ${(summary.items||[]).map(i=>i.name).join(' + ')}: ${summary.scheduled_deliveries} entregas LOCAL en ${summary.configuration?.transport==='mailgun'?'Mailgun (correos reales autorizados)':'Mailpit'}, del ${format(summary.first_email_at)} al ${format(summary.last_email_at)} (Buenos Aires). Los horarios confirmados deben cumplirse. Activar no ejecuta el transporte ahora.`};
    return activationPreview.description;
  }
  async function activationRequest(notes) {
    if(!model)return null;
    if(activationPending)return activationPending;
    const summary=activationPreview?.summary;
    if(!summary)throw new Error('Revisá el resumen antes de activar.');
    activationPending=Object.fromEntries(['schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash'].map(k=>[k,summary[k]]));
    Object.assign(activationPending,{idempotency_key:crypto.randomUUID(),confirmation:'ACTIVAR',notes:notes||''});
    return activationPending;
  }
  return {reset,load,choose,action,activationSummary,activationRequest,activationDone:()=>{activationPending=activationPreview=null;el('activate-campaign').disabled=true;}};
}
