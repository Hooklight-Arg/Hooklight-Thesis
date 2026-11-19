/* Explicit adapters for existing B03–B10 contracts. Reads never execute commands. */
function createOperatorFlow({api,context,escapeHtml,ask,onSaved}) {
  const E=escapeHtml;let epoch=0,reviewers=[];
  const identity=()=>`${context().user?.email}:${context().user?.role}:${context().user?.organization_id}`;
  const manage=()=>['platform_admin','campaign_manager'].includes(context().user?.role);
  const approver=()=>['platform_admin','approver'].includes(context().user?.role);
  const status={pending:'Pendiente',approved:'Aprobada',rejected:'Rechazada',correction_requested:'Requiere corrección',linked:'Organización vinculada'};
  const requestChip=state=>`<span class="state-chip ${E(({pending:'accent',approved:'success',linked:'success',correction_requested:'warning',rejected:'error'})[state]||'neutral')}">${E(state==='linked'?'Vinculada':status[state]||'Estado sin informar')}</span>`;
  function reset(){epoch++;reviewers.forEach(r=>r.reset());reviewers=[];}
  async function command(path,body,button,message,after=onSaved){
    const version=epoch,who=identity(),key='hooklight_flow:'+who+':'+path;
    let pending;try{pending=JSON.parse(sessionStorage.getItem(key)||'null');}catch(_){}
    pending ||= body;sessionStorage.setItem(key,JSON.stringify(pending));button.disabled=true;message.textContent='Procesando…';
    try{const result=await api(path,{method:path.endsWith('/recipients')?'PUT':'POST',body:JSON.stringify(pending)});sessionStorage.removeItem(key);if(version!==epoch||who!==identity())return;message.textContent='Operación registrada.';await after(result);}
    catch(error){if(version!==epoch||who!==identity()||error.name==='AbortError')return;if(error.status&&error.status<500&&![408,429].includes(error.status))sessionStorage.removeItem(key);message.textContent=error.message;}
    finally{if(version===epoch&&who===identity())button.disabled=false;}
  }
  // Legacy request adapter; the main navigation uses the unified Revisión inbox.
  async function inbox(host,{additionalItems=[],emptyState='<p>No hay solicitudes recibidas.</p>'}={}){
    const version=epoch;let offset=0,filter='',ticket=0;
    const load=async()=>{const current=++ticket,result=await api('/v1/operator/requests?limit=20&include_resolved=true&offset='+offset+(filter?'&state='+filter:''));if(version!==epoch||current!==ticket)return;
      const rows=result.items.map(r=>`<a class="resource-row kind-request" href="#/requests/${E(r.id)}"><div class="row-name"><h3>${E(r.name)}</h3><p>${r.renewal_label?E(r.renewal_label)+' · ':''}<time datetime="${E(r.created_at)}">${E(new Date(r.created_at).toLocaleString('es-AR'))}</time></p></div>${requestChip(r.state)}<span class="row-chevron" aria-hidden="true">›</span></a>`).concat(additionalItems);
      host.innerHTML=`<div class="request-filters"><label>Estado<select data-request-filter><option value="">Todos</option><option value="pending">Pendientes</option><option value="approved">Aprobadas</option><option value="linked">Vinculadas</option><option value="correction_requested">Requieren corrección</option><option value="rejected">Rechazadas</option></select></label></div><p class="request-page-count" role="status">${rows.length} resultados en esta página</p>${rows.length?`<div class="resource-grid request-list">${rows.join('')}</div>`:emptyState}<div class="toolbar request-pagination" ${offset||result.has_more?'':'hidden'}><button data-previous class="button quiet" ${offset?'':'disabled'}>Anterior</button><button data-next class="button quiet" ${result.has_more?'':'disabled'}>Más solicitudes</button></div>`;
      const select=host.querySelector('[data-request-filter]');if(select){select.value=filter;select.onchange=()=>{filter=select.value;offset=0;load();};}host.querySelector('[data-next]').onclick=()=>{offset+=20;load();};host.querySelector('[data-previous]').onclick=()=>{offset=Math.max(0,offset-20);load();};};await load();
  }
  async function notifications(host){
    const version=epoch,who=identity();host.textContent='Consultando solicitudes…';
    try{const result=await api('/v1/operator/requests?limit=5');if(version!==epoch||who!==identity())return;
      host.innerHTML=`<p>${result.total?'Solicitudes que requieren revisión: '+E(result.total):'No hay solicitudes que requieran revisión.'}</p>${result.items.map(r=>`<a class="resource-row" href="#/requests/${E(r.id)}"><span><strong>${E(r.name)}</strong><small>${E(status[r.state])}</small></span></a>`).join('')}<small>Estado actual de solicitudes registradas. No indica lectura ni dispara correos.</small>`;
    }catch(error){if(version===epoch&&who===identity()&&error.name!=='AbortError')host.textContent=error.message;}
  }
  async function request(host,id){
    const version=epoch,r=await api('/v1/operator/requests/'+encodeURIComponent(id));if(version!==epoch)return;
    const p=r.payload;
    if(p._partner_plan){
      document.getElementById('navigation-title').textContent='Cambio de plan solicitado';
      host.innerHTML='<article class="detail-panel"><h2>'+E(status[r.state])+'</h2><p>'+E(p.organization_name)+'</p>'+
        '<p>'+E(p.product)+'</p><p>'+E(p.request)+'</p><p data-message role="status"></p>'+
        (['pending','correction_requested'].includes(r.state)?'<div class="toolbar"><button class="button primary" data-action="approved">Aprobar solicitud</button><button class="button secondary" data-action="correction_requested">Pedir corrección</button><button class="button danger" data-action="rejected">Rechazar</button></div>':'')+'</article>';
      host.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{
        const notes=await ask({title:'Revisar cambio de plan',label:'Observaciones',confirmLabel:'Registrar decisión'});
        if(notes!==null&&version===epoch)await command('/v1/operator/requests/'+id+'/review',
          {action:b.dataset.action,notes,expected_version:r.version,idempotency_key:crypto.randomUUID()},
          b,host.querySelector('[data-message]'),onSaved);
      });
      return;
    }
    if(p._partner_campaign){
      document.getElementById('navigation-title').textContent=p.campaign_title;
      host.innerHTML=`<article class="detail-panel"><h2>Solicitud de Partner · ${E(status[r.state])}</h2><p>${E(p.organization_name)}</p><p>Fechas propuestas: ${E(p.allowed_start_date)} al ${E(p.allowed_end_date)}</p><p>${E(p.campaign_goal||'Sin objetivo adicional')}</p><p data-message role="status"></p>${['pending','correction_requested'].includes(r.state)?'<div class="toolbar"><button class="button primary" data-action="approved">Aprobar solicitud</button><button class="button secondary" data-action="correction_requested">Pedir corrección</button><button class="button danger" data-action="rejected">Rechazar</button></div>':''}${r.state==='approved'&&r.organization_id?`<a class="button primary" href="#/organizations/${E(r.organization_id)}?create=campaign">Crear campaña en esta organización</a>`:''}<details><summary>Historial de revisión</summary>${r.decisions.map(d=>`<p>${E(status[d.decision])} · ${E(d.notes)}</p>`).join('')||'<p>Sin decisiones registradas.</p>'}</details></article>`;
      host.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{
        const notes=await ask({title:'Confirmar revisión de solicitud',label:'Observaciones',confirmLabel:'Registrar decisión'});
        if(notes===null||version!==epoch)return;
        await command(`/v1/operator/requests/${id}/review`,{action:b.dataset.action,notes,expected_version:r.version,idempotency_key:crypto.randomUUID()},b,host.querySelector('[data-message]'),onSaved);
      });
      return;
    }
    const people=[...p.participants.map(x=>`${x.first_name} ${x.last_name} · ${x.email} · ${x.area} · ${x.role}`),...p.shared_mailboxes.map(x=>`${x.label} · ${x.email} · ${x.area}`)];
    document.getElementById('navigation-title').textContent=p.organization_name;
    host.innerHTML=`<article class="detail-panel"><h2>${E(({pending:'Solicitud pendiente',approved:'Solicitud aprobada',linked:'Solicitud finalizada · Organización vinculada',rejected:'Solicitud rechazada',correction_requested:'Solicitud que requiere corrección'})[r.state])}</h2><p>${E(p.organization_sector)} · ${E(p.organization_department)}, ${E(p.organization_province)}</p><p>${E(p.contact_name)} · ${E(p.contact_role)} · ${E(p.contact_email)}</p><p>Período: ${E(p.allowed_start_date)} al ${E(p.allowed_end_date)} · ${E(p.campaign_difficulty)}</p><p>${E(p.campaign_goal||'Sin objetivo adicional')}</p><h3>Sistemas declarados</h3><ul>${p.systems.map(s=>`<li>${E(s.name)} · ${E(s.declared_usage)}</li>`).join('')}</ul><h3>Destinatarios ingresados</h3><ul>${people.map(s=>`<li>${E(s)}</li>`).join('')}</ul><p>La revisión aprueba también los sistemas declarados. Vincular conserva el perfil y la evidencia previa de la organización elegida.</p><p data-message role="status"></p>${['pending','correction_requested'].includes(r.state)?'<div class="toolbar"><button class="button primary" data-action="approved">Aprobar solicitud y sistemas</button><button class="button secondary" data-action="correction_requested">Pedir corrección</button><button class="button danger" data-action="rejected">Rechazar</button></div>':''}${r.state==='approved'?'<div class="detail-panel"><h3>Admitir organización</h3><button data-create-org class="button primary">Crear organización con estos datos</button><p>O elegí una organización existente:</p><label>Buscar organización<input data-org-search autocomplete="off"></label><select data-org-options aria-label="Organización existente"><option value="">Elegí una organización</option></select><button data-link-org class="button secondary">Vincular organización elegida</button></div>':''}${r.organization_id?`<p>Organización vinculada: <strong>${E(r.organization_name||'Organización vinculada')}</strong></p><a class="button primary" href="#/organizations/${E(r.organization_id)}?create=campaign">Crear campaña en esta organización</a> <a href="#/organizations/${E(r.organization_id)}">Abrir organización</a>`:''}<details><summary>Historial de revisión</summary>${r.decisions.map(d=>`<p>${E(status[d.decision])} · ${E(new Date(d.created_at).toLocaleString('es-AR'))} · ${E(d.notes)}</p>`).join('')||'<p>Sin decisiones registradas.</p>'}</details></article>`;
    const message=host.querySelector('[data-message]');
    if(r.receipt_available){
      const download=document.createElement('button');download.type='button';download.className='button secondary';download.textContent='Ver / descargar PDF';
      message.before(download);
      download.onclick=async()=>{
        download.disabled=true;
        try{
          const response=await api('/v1/operator/requests/'+encodeURIComponent(id)+'/receipt.pdf');
          const url=URL.createObjectURL(await response.blob());
          const anchor=document.createElement('a');anchor.href=url;anchor.download='hooklight-autorizacion.pdf';anchor.click();
          setTimeout(()=>URL.revokeObjectURL(url),1000);
        }catch(error){message.textContent=error.message;}
        finally{download.disabled=false;}
      };
    }else{
      const unavailable=document.createElement('p');unavailable.textContent='Sin constancia archivada';
      message.before(unavailable);
    }
    if(p._renewal){
      host.querySelector('article h2').insertAdjacentHTML('afterend',HooklightRenewalDiff.render(p._renewal.changes,p._renewal.period));
      const approve=host.querySelector('[data-action="approved"]');if(approve)approve.textContent=p._renewal.scope_changed?'Aprobar renovación y cambios de alcance':'Validar período y aprobar renovación';
      const note=[...host.querySelectorAll('article > p')].find(n=>n.textContent.startsWith('La revisión aprueba'));if(note)note.textContent='La aprobación registra la nueva autorización en esta organización y aplica los cambios revisados. La autorización anterior y sus referencias se conservan.';
    }
    if(typeof p.organization_logo==='string'&&/^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(p.organization_logo)&&p.organization_logo.length<=96000){
      const logo=document.createElement('img');logo.className='request-company-logo';logo.alt='Logo de '+p.organization_name;logo.src=p.organization_logo;host.querySelector('article h2').after(logo);
      const note=document.createElement('p');note.className='help-copy';note.textContent='El logo se incorporará al admitir la organización. Si la organización elegida ya tiene logo, se conserva el existente.';logo.after(note);
    }
    const emailStatus=document.createElement('p');emailStatus.className='help-copy';emailStatus.textContent=r.email_notifications?.length?'Notificación administrativa por email: '+r.email_notifications.map(n=>(n.recipient_email+': '+({queued:'Pendiente de envío',dispatching:'Envío admitido',sent:'Aceptada por el transporte',blocked:'Bloqueada',uncertain:'Resultado incierto: no reenviar'})[n.state]||n.state)+(n.mailgun_delivered?' · Entregada por Mailgun':'')+(n.failure_code?' ('+({recipient_not_authorized_local:'correo no autorizado para LOCAL',admin_revoked:'permiso de administrador revocado',mailgun_profile_unavailable:'perfil Mailgun no disponible'})[n.failure_code]+')':'')).join(' · '):'No se generó notificación administrativa por email para esta solicitud.';host.querySelector('article').append(emailStatus);
    if(r.campaign_automation_enabled){
      const manual=host.querySelector('a[href*="?create=campaign"]');
      if(manual){if(r.automatic_campaign_id){manual.href='#/campaigns/'+encodeURIComponent(r.automatic_campaign_id);manual.textContent='Revisar campaña creada automáticamente';}else manual.remove();}
      if(!r.organization_id){const note=document.createElement('p');note.className='help-copy';note.textContent='Al admitir o vincular la organización se creará automáticamente la campaña en borrador, con correos y programación propuestos para revisión.';host.querySelector('article').append(note);}
    }
    if(r.reviewed_by_partner){
      // Invitación de un partner o renovación de su cliente: la revisa ese partner. Hooklight audita.
      host.querySelectorAll('[data-action]').forEach(b=>b.remove());
      const note=document.createElement('p');note.className='help-copy';note.textContent='Esta solicitud la revisa '+r.reviewed_by_partner+' desde su panel. Hooklight la puede consultar y auditar.';message.before(note);
    }
    host.querySelectorAll('[data-action]').forEach(b=>b.onclick=async()=>{const notes=await ask({title:'Confirmar revisión de solicitud',label:'Observaciones',confirmLabel:'Registrar decisión'});if(notes===null||version!==epoch)return;await command(`/v1/operator/requests/${id}/review`,{action:b.dataset.action,notes,expected_version:r.version,idempotency_key:crypto.randomUUID()},b,message,onSaved);});
    if(r.state==='approved'){
      const input=host.querySelector('[data-org-search]'),select=host.querySelector('[data-org-options]');let ticket=0,timer;
      const organizations=async()=>{const n=++ticket,result=await api('/v1/operator/resources/organizations?scope=global&include_tests=true&limit=25&search='+encodeURIComponent(input.value.trim()));if(version!==epoch||n!==ticket)return;select.innerHTML='<option value="">Elegí una organización</option>'+result.items.map(o=>`<option value="${E(o.id)}">${E(o.name)}</option>`).join('');};await organizations();input.oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>organizations().catch(e=>message.textContent=e.message),240);};
      const resolve=async(b,oid)=>{const confirmation=oid?'VINCULAR ORGANIZACIÓN':'CREAR ORGANIZACIÓN';const choice=await ask({title:oid?'Vincular solicitud':'Crear organización con estos datos',label:oid?'Se vinculará esta solicitud a la organización elegida.':'Se creará una organización con los datos de esta solicitud aprobada. Observaciones (opcional)',confirmLabel:oid?'Vincular organización':'Crear organización'});if(choice===null||version!==epoch)return;
        await command(`/v1/operator/requests/${id}/resolve`,{organization_id:oid||null,confirmation,expected_version:r.version,idempotency_key:crypto.randomUUID()},b,message,onSaved);};
      host.querySelector('[data-create-org]').onclick=e=>resolve(e.currentTarget,null);host.querySelector('[data-link-org]').onclick=e=>{if(!select.value){message.textContent='Elegí una organización existente.';return;}resolve(e.currentTarget,select.value);};
    }
  }
  async function recipients(host,email,editable,onCapability=()=>{}){
    const version=epoch,base=`/v1/operator/campaigns/${encodeURIComponent(email.campaign_id)}/emails/${email.id}`;
    let data=await api(base+'/recipients');if(version!==epoch)return false;
    onCapability(data);
    editable=editable&&data.editable===true;
    if(editable){data=await api(base+'/recipients/preview');if(version!==epoch)return false;}
    const items=data.items||[],selected=data.recipient_set?.document.recipients||[];
    host.hidden=false;host.innerHTML=`<article class="detail-panel"><h2>Destinatarios de este correo</h2>${editable?'<p>Los datos provienen del formulario aprobado. Guardar fija un conjunto explícito; no genera, aprueba ni envía.</p><form>'+items.map(i=>`<label class="recipient-choice"><input type="checkbox" name="participant" value="${E(i.participant_id)}" ${i.assigned?'checked':''}>${E(i.shared_mailbox_label||i.name)} · ${E(i.address)}</label>`).join('')+'<button class="button primary" type="submit">Guardar destinatarios</button><p role="status"></p></form>':selected.length?'<ul>'+selected.map(i=>`<li>${E(i.shared_mailbox_label||i.address)}</li>`).join('')+'</ul>':'<p>No hay destinatarios seleccionados.</p>'}</article>`;
    if(editable)host.querySelector('form').onsubmit=e=>{e.preventDefault();const f=e.currentTarget,ids=[...f.querySelectorAll('input:checked')].map(i=>i.value);if(!ids.length){f.querySelector('p').textContent='Seleccioná al menos un destinatario.';return;}command(base+'/recipients',{basis:'explicit',participant_ids:ids,expected_version:data.email.version,idempotency_key:crypto.randomUUID()},f.querySelector('button'),f.querySelector('p'));};
    if(!editable&&data.edit_block_reason){const note=document.createElement('p');note.className='help-copy';note.textContent=data.edit_block_reason;host.querySelector('article').append(note);}
    return editable;
  }
  async function generation(host,email,editable){
    if(!editable||(!manage()&&!approver()))return;
    const version=epoch,who=identity(),base=`/v1/operator/campaigns/${encodeURIComponent(email.campaign_id)}/emails/${email.id}`;
    const box=document.createElement('div');box.className='flow-tools research-tools';box.innerHTML=`<a class="button secondary" href="#/emails/${E(email.id)}?tab=recipients">Elegir destinatarios</a><label>Generación<select data-generation-mode><option value="online">ONLINE · Groq y caso documentado cuando esté disponible</option><option value="offline">OFFLINE · Generación local</option></select></label><label>Marca autorizada<select data-research-brand><option value="">Sin marca seleccionada</option></select></label><label>Composición<select data-composition-mode><option value="original">Texto original personalizado</option><option value="verbatim">Texto literal aportado de un caso aprobado</option></select></label><div data-verbatim hidden><label>Asunto literal<input data-verbatim-subject maxlength="240"></label><label>Texto del caso<textarea data-verbatim-text maxlength="3600" rows="6"></textarea></label><label>Etiqueta del botón<input data-verbatim-cta maxlength="120"></label><p>Requiere un caso aprobado elegido explícitamente y coincidencia con sus huellas. Conserva los controles de seguridad y contexto argentino.</p></div><label>Publicación candidata (opcional)<input type="url" data-publication-url placeholder="https://emisor-admitido/alerta"></label><button class="button secondary" data-research disabled>Investigar casos documentados</button><div data-research-result></div><div data-reference-list></div><button class="button primary" data-generate>${email.metadata.revision_count?'Regenerar nueva versión':'Generar contenido'}</button><p data-generation-message role="status"></p>`;host.prepend(box);
    let research=null,researchTicket=0;const message=box.querySelector('[data-generation-message]'),mode=box.querySelector('[data-generation-mode]'),brand=box.querySelector('[data-research-brand]');
    const current=()=>version===epoch&&who===identity()&&box.isConnected;
    const showResearch=result=>{research=result;box.querySelector('[data-research-result]').innerHTML=result?.reference?`<p><strong>Caso encontrado: ${E(result.reference.title)}</strong></p><p>${E(result.reference.summary)}</p><p>Marca documentada: ${E(result.reference.documented_brand)} · ${E(result.reference.country)}</p><p>${E(result.reference.verification==='human_reviewed'?'Estado: caso aprobado por una persona.':'Estado: pendiente de revisión humana. No habilita generación documentada.')}</p><p>${E(result.cached?'Referencia reutilizada de caché.':'Referencia guardada.')} ONLINE sólo usa casos aprobados por una persona. Hasta entonces conserva logo y estilo real con patrón genérico.</p>`:result?`<p><strong>Escenario educativo genérico</strong></p><p>${E(result.reason)}</p>`:'<p>La marca ya es usable con logo real y texto original argentino. El selector sólo toma casos con revisión humana vigente.</p>';};
    const composition=box.querySelector('[data-composition-mode]');composition.onchange=()=>{box.querySelector('[data-verbatim]').hidden=composition.value!=='verbatim';};
    const renderReferenceCards=items=>{
      const target=box.querySelector('[data-reference-list]');
      const link=source=>{try{const u=new URL(source.final_url);return u.protocol==='https:'?`<a href="${E(u.href)}" target="_blank" rel="noopener noreferrer">${E(source.publisher)} · ${E(source.title)}</a>`:'';}catch(_){return '';}};
      target.innerHTML='<h3>Referencias para revisión humana</h3>'+items.map(item=>{const r=item.document;return `<details data-reference="${E(item.reference_id)}"><summary>${E(r.documented_brand)} · ${E(r.title)} · ${E(item.review_decision||'Pendiente')}</summary><p>${E(r.summary)}</p><p>País del caso: ${E(r.country)} · canal: ${E(r.channel)} · ${E(r.case_type==='documented_case'?'Caso documentado':'Alerta general: no habilita un caso')}</p>${r.sources.map(source=>`<p>${link(source)}<br>Fecha: ${E(source.published_on||'No publicada')} · ${E(source.locator)}<br>${E(source.paraphrase)}<br><code class="review-hash">${E(source.content_sha256)}</code></p>`).join('')}${item.approved_document?'<button class="button secondary" data-use-case>Elegir este caso aprobado</button>':''}<ul>${r.features.map(f=>`<li>${E(f.kind)}: ${E(f.description)} · ${E(f.locator)}</li>`).join('')}</ul>${approver()?`<button class="button secondary" data-reference-decision="approved" ${r.case_type!=='documented_case'||r.channel!=='email'?'disabled':''}>Aprobar esta referencia</button><button class="button quiet" data-reference-decision="rejected">Rechazar</button><button class="button quiet" data-reference-decision="withdrawn">Retirar aprobación</button>`:''}<p data-reference-message role="status"></p></details>`;}).join('');
      target.querySelectorAll('[data-use-case]').forEach(button=>button.onclick=()=>{const item=items.find(i=>i.reference_id===button.closest('[data-reference]').dataset.reference);brand.value=item.approved_document.brand_id;showResearch({brand_id:brand.value,reference:item.approved_document,reference_hash:item.approved_hash,reason:'Caso con revisión humana vigente.'});});
      target.querySelectorAll('[data-reference-decision]').forEach(button=>button.onclick=async()=>{
        const card=button.closest('[data-reference]'),item=items.find(i=>i.reference_id===card.dataset.reference),decision=button.dataset.referenceDecision;
        const notes=await ask({title:decision==='approved'?'Aprobar referencia documentada':'Registrar decisión sobre referencia',label:'Confirmá país, canal, fecha y rasgos contra la fuente. Esta decisión no aprueba correos ni envía. Observaciones obligatorias',confirmLabel:'Registrar decisión'});
        if(!notes?.trim()||!current())return;
        await command('/v1/operator/research/references/'+item.reference_id+'/review',{reference_hash:item.content_hash,decision,notes,idempotency_key:crypto.randomUUID(),expected_review_number:item.review_number},button,card.querySelector('[data-reference-message]'));
      });
    };
    brand.onchange=()=>{researchTicket++;showResearch(null);box.querySelector('[data-research]').disabled=mode.value==='offline'||!brand.value;};
    mode.onchange=()=>{researchTicket++;box.querySelector('[data-research]').disabled=mode.value==='offline'||!brand.value;message.textContent=mode.value==='offline'?'OFFLINE conserva la generación local, sin búsquedas ni Groq. El caso encontrado no se utiliza en OFFLINE.':'';};
    try{const data=await api(base+'/research');if(!current())return;brand.innerHTML='<option value="">Sin marca seleccionada</option>'+(data.brands||[]).map(b=>`<option value="${E(b.brand_id)}">${E(b.name)}</option>`).join('');renderReferenceCards(data.references||[]);if(data.research?.result?.brand_id){brand.value=data.research.result.brand_id;showResearch(data.research.result);}else showResearch(null);box.querySelector('[data-research]').disabled=!brand.value;}
    catch(error){if(current())message.textContent=error.message;}
    if(!manage()){box.querySelectorAll('[data-generate],[data-research],[data-generation-mode],[data-research-brand]').forEach(n=>n.disabled=true);return;}
    box.querySelector('[data-research]').onclick=async()=>{const ticket=++researchTicket,button=box.querySelector('[data-research]'),selected=brand.value;button.disabled=true;message.textContent='Buscando y verificando publicaciones…';
      try{await command(base+'/research',{brand_id:selected,idempotency_key:crypto.randomUUID(),refresh:false,publication_urls:box.querySelector('[data-publication-url]').value.trim()?[box.querySelector('[data-publication-url]').value.trim()]:[]},button,message,async result=>{if(current()&&ticket===researchTicket&&brand.value===selected&&mode.value==='online'){showResearch(result);const fresh=await api(base+'/research');if(current())renderReferenceCards(fresh.references||[]);}});}
      finally{if(current())button.disabled=mode.value==='offline'||!brand.value;}};
    box.querySelector('[data-generate]').onclick=async()=>{const button=box.querySelector('[data-generate]');button.disabled=true;mode.disabled=true;brand.disabled=true;box.querySelector('[data-research]').disabled=true;
      try{const set=await api(base+'/recipients');if(version!==epoch)return;if(!set.recipient_set){message.textContent='Elegí y guardá destinatarios antes de generar.';return;}let parent=null;if(email.metadata.latest_revision_id)parent=await api(base+'/revisions/'+email.metadata.latest_revision_id);if(version!==epoch)return;
        const strategy=mode.value,selectedBrand=brand.value,chosen=strategy==='online'&&research?.brand_id===selectedBrand&&research?.reference?.verification==='human_reviewed'?research:null;
        if(composition.value==='verbatim'&&!chosen?.reference){message.textContent='Elegí un caso aprobado antes de usar texto literal.';return;}
        const confirmation=await ask({title:strategy==='online'?'Generar contenido con Groq':'Generar contenido OFFLINE',label:(strategy==='online'?'Se enviará a Groq contexto autorizado y anonimizado de '+set.counts.assigned_recipients+' destinatarios. '+(chosen?.reference?'Se recreará el caso documentado elegido.':'El selector buscará un caso aprobado; si no hay, usará un patrón genérico con identidad visual real.'):'Se usará el generador local sin búsquedas ni Groq.')+' Se creará una nueva versión en este mismo correo. Observaciones (opcional)',confirmLabel:'Generar versión'});if(confirmation===null||!current())return;
        await command(base+'/revisions/generate',{generation_strategy:strategy,...(strategy==='online'&&composition.value==='original'?{required_provider:'groq'}:{}),composition_mode:composition.value,...(composition.value==='verbatim'?{verbatim_text:box.querySelector('[data-verbatim-text]').value,verbatim_subject:box.querySelector('[data-verbatim-subject]').value,verbatim_cta:box.querySelector('[data-verbatim-cta]').value}:{}),brand_id:selectedBrand||null,reference_id:chosen?.reference?.reference_id||null,reference_hash:chosen?.reference_hash||null,expected_version:set.email.version,parent_revision_id:parent?.revision_id||null,parent_revision_hash:parent?.content_hash||null,recipient_set_id:set.recipient_set.document.recipient_set_id,recipient_set_version:set.recipient_set.document.version,recipient_set_hash:set.recipient_set.content_hash,idempotency_key:crypto.randomUUID()},button,message);
      }catch(e){if(version===epoch&&e.name!=='AbortError')message.textContent=e.message;}finally{if(version===epoch){button.disabled=false;mode.disabled=false;brand.disabled=false;box.querySelector('[data-research]').disabled=mode.value==='offline'||!brand.value;}}};
  }
  async function selection(host,campaign,emails){
    if(!manage()||campaign.state!=='draft'||campaign.metadata?.is_active)return;
    const version=epoch,base=`/v1/operator/campaigns/${encodeURIComponent(campaign.id)}`,current=await api(base+'/execution-selection');if(version!==epoch)return;
    const selected=new Set((current.selection?.document?.items||current.selection?.items||[]).map(i=>i.revision.email_id));
    const box=document.createElement('details');box.className='detail-panel flow-selection';box.innerHTML=`<summary>Seleccionar correos para programación</summary><p>La aprobación no selecciona automáticamente qué se enviará. Elegí los correos de esta página; la confirmación reemplaza la selección anterior.</p>${emails.map(e=>`<label class="recipient-choice"><input type="checkbox" value="${E(e.id)}" ${selected.has(e.id)?'checked':''}>${E(e.name)}</label>`).join('')}<button data-preview class="button secondary">Previsualizar selección</button><div data-preview-result></div><p data-message role="status"></p>`;host.append(box);let preview=null;
    box.querySelector('[data-preview]').onclick=async()=>{const ids=[...box.querySelectorAll('input:checked')].map(i=>i.value),message=box.querySelector('[data-message]');if(!ids.length){message.textContent='Seleccioná al menos un correo.';return;}try{preview=await api(base+'/execution-selection/preview',{method:'POST',body:JSON.stringify({email_ids:ids})});if(version!==epoch)return;const target=box.querySelector('[data-preview-result]');target.innerHTML=preview.can_confirm?`<p>${E(preview.counts.planned_deliveries||preview.counts.planned_deliveries_if_selected||preview.items.reduce((n,i)=>n+i.recipient_count,0))} entregas seleccionadas; todavía no programadas ni enviadas.</p><button class="button primary" data-confirm>Confirmar selección para ejecución</button>`:(preview.blockers||[]).map(b=>`<p class="message">${E(b.name)}: ${E(b.reason)}</p>`).join('');if(preview.can_confirm)target.querySelector('button').onclick=e=>command(base+'/execution-selection/select',{email_ids:ids,selection_id:preview.selection.selection_id,selection_hash:preview.selection_hash,preview_hash:preview.preview_hash,expected_version:preview.expected_version,idempotency_key:crypto.randomUUID()},e.currentTarget,message);}
      catch(e){if(version===epoch&&e.name!=='AbortError')message.textContent=e.message;}};
  }
  async function execution(host,cid){
    const version=epoch,base='/v1/operator/campaigns/'+encodeURIComponent(cid),[state,agenda]=await Promise.all([api(base+'/execution'),api(base+'/schedule')]);if(version!==epoch)return;
    const live=state.transport==='mailgun',phrase=live?'ENVIAR CORREOS REALES AUTORIZADOS':'ENVIAR A MAILPIT';
    host.innerHTML=`<article class="detail-panel"><h2>${live?'Envío real autorizado · Mailgun':'Ejecución en Mailpit'}</h2><p>${state.activation?'Ejecución autorizada para esta agenda.':'Primero confirmá la agenda y activá esta ejecución.'}</p>${live?'<p>Esta acción enviará correos reales. Se comprueba nuevamente que cada destinatario esté autorizado en Local → Pruebas autorizadas.</p><label>Cantidad máxima de entregas vencidas en esta acción<input data-max type="number" min="1" max="20" step="1" value="1"></label>':''}<ul>${state.items.map(i=>`<li>${E(({claimed:'Reservado',dispatching:'Envío admitido; no repetir',sent:live?'Aceptado por Mailgun':'Capturado en Mailpit',failed:'Fallido',uncertain:'Resultado incierto: conciliar sin reenviar'})[i.state]||i.state)}</li>`).join('')}</ul><button class="button primary" data-run ${state.activation&&agenda.schedule&&approver()&&(!live||context().user?.role==='platform_admin')?'':'disabled'}>${live?'Enviar correos reales autorizados':'Ejecutar envíos vencidos en Mailpit'}</button><button class="button secondary" data-refresh>Actualizar estado</button><p data-message role="status"></p><p>Respeta los horarios. Cada entrega se admite una sola vez; una ejecución incierta requiere conciliación sin reenvío. Para repetir una prueba, creá otra campaña con su aprobación y selección.</p>${live?'':'<a href="http://127.0.0.1:8025" target="_blank" rel="noopener">Abrir Mailpit</a>'}</article>`;
    host.querySelector('[data-refresh]').onclick=()=>execution(host,cid);
    host.querySelector('[data-run]').onclick=async e=>{const button=e.currentTarget,message=host.querySelector('[data-message]'),max=live?Number(host.querySelector('[data-max]').value):20;if(!Number.isInteger(max)||max<1||max>20){message.textContent='Elegí de 1 a 20 entregas.';return;}const confirmation=await ask({title:live?'Confirmar envío real':'Ejecutar agenda autorizada',label:'Escribí '+phrase+' para ejecutar hasta '+max+' entregas vencidas de esta campaña',required:true,confirmLabel:live?'Enviar correos reales':'Ejecutar'});if(confirmation!==phrase||version!==epoch){if(confirmation!==null)message.textContent='Confirmación incorrecta.';return;}await command(base+'/execution/'+(live?'run-live':'run-mailpit'),{confirmation,schedule_id:agenda.schedule.schedule_id,schedule_version:agenda.schedule.version,schedule_hash:agenda.schedule.content_hash||agenda.schedule_hash,max_units:max,...(live?{idempotency_key:crypto.randomUUID()}:{})},button,message,()=>execution(host,cid));};
  }
  async function campaignReview(host,campaign,{section='all'}={}){
    const version=epoch,who=identity(),base='/v1/operator/campaigns/'+encodeURIComponent(campaign.id);
    const current=()=>version===epoch&&who===identity()&&box.isConnected;
    const data=await api(base+'/settings');if(version!==epoch||who!==identity())return;
    const box=document.createElement('section');box.className='detail-panel campaign-review-tools'+(section==='all'?'':' pending-campaign-panel');host.append(box);
    const local=value=>{const d=new Date(value);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}T${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;};
    box.innerHTML=`<h2>Revisión de la campaña</h2><p>Todos los correos deben quedar aprobados antes del inicio. Podés revisarlos y editarlos individualmente desde la lista, o aprobar los validados después de ver una muestra y las excepciones.</p>
      ${manage()?`<details><summary>Editar configuración</summary><form data-settings><label>Nombre<input name="name" maxlength="240" required value="${E(data.name)}"></label><label>Dificultad de la simulación<select name="difficulty"><option value="baja">Baja</option><option value="media">Media</option><option value="alta">Alta</option></select></label><label>Inicio<input name="start_date" type="datetime-local" required value="${E(local(data.start_date))}"></label><label>Fin<input name="end_date" type="datetime-local" required value="${E(local(data.end_date))}"></label><label>Finalidad<textarea name="campaign_goal" maxlength="1200">${E(data.campaign_goal||'')}</textarea></label><p>Los horarios deben quedar dentro del período autorizado. Cambiar dificultad o finalidad exige nuevas versiones y revisión. Cada correo permite editar contenido y destinatarios.</p><button class="button secondary" type="submit">Guardar configuración</button><p data-settings-message role="status"></p></form></details>`:''}
      ${data.preparation_state?`<p>Preparación: ${E(({pending:'Pendiente',ready:'Lista para revisar',blocked:'Requiere reintento'})[data.preparation_state])}</p>${data.schedule_preview?`<details><summary>Programación propuesta (${E(data.schedule_preview.scheduled_email_count)} correos)</summary><p>Propuesta editable desde Programación después de aprobar y seleccionar los correos.</p><ul>${(data.schedule_preview.deliveries||data.schedule_preview.scheduled_emails||[]).slice(0,20).map(i=>`<li>${E(new Date(i.scheduled_at||i.scheduled_for).toLocaleString('es-AR'))}</li>`).join('')}</ul></details>`:''}${manage()&&data.preparation_state!=='ready'?'<button class="button secondary" data-prepare>Reintentar preparación</button>':''}`:''}
      ${approver()?'<button class="button secondary" data-batch-preview>Ver muestra y excepciones para aprobar en lote</button><div data-batch-content></div>':''}<p data-campaign-message role="status"></p>`;
    const form=box.querySelector('[data-settings]');
    if(form){form.elements.difficulty.value=data.difficulty;form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('button'),message=form.querySelector('[data-settings-message]');button.disabled=true;
      try{const fields=new FormData(form);await api(base+'/settings',{method:'PATCH',body:JSON.stringify({name:fields.get('name'),difficulty:fields.get('difficulty'),start_date:new Date(fields.get('start_date')).toISOString(),end_date:new Date(fields.get('end_date')).toISOString(),campaign_goal:fields.get('campaign_goal'),expected_updated_at:data.updated_at})});if(current())await onSaved();}
      catch(error){if(current())message.textContent=error.message;}finally{if(current())button.disabled=false;}};}
    const prepare=box.querySelector('[data-prepare]');if(prepare)prepare.onclick=()=>command(base+'/prepare-automatic',{},prepare,box.querySelector('[data-campaign-message]'));
    const settings=box.querySelector('[data-settings]')?.closest('details');
    if(section==='config'&&settings){settings.open=true;settings.querySelector('summary').hidden=true;}
    if(section==='emails'&&settings)settings.hidden=true;
    box.querySelector('h2').textContent=section==='config'?'Configuración de la campaña':section==='emails'?'Correos de la campaña':'Revisión de la campaña';
    if(section!=='all')box.querySelector('h2+p').textContent=section==='config'?'Revisá los datos que acompañan a los correos y a la programación.':'Revisá la muestra y resolvé las excepciones para aprobar el lote.';
    const previewButton=box.querySelector('[data-batch-preview]');
    if(section==='config'&&previewButton)previewButton.hidden=true;
    if(previewButton)previewButton.onclick=async()=>{previewButton.disabled=true;const target=box.querySelector('[data-batch-content]');
      try{const preview=await api(base+'/batch-review/preview');if(!current())return;
        target.innerHTML=`<h3>Validados: ${E(preview.eligible.length)} · Excepciones: ${E(preview.exceptions.length)} · Aprobados: ${E(preview.approved.length)}</h3><h4>Muestra de correos validados</h4>${preview.samples.length?preview.samples.map(sample=>`<article class="campaign-batch-sample"><div class="section-heading"><h4>${E(sample.name)}</h4><a href="#/emails/${E(sample.email_id)}" class="text-button">Revisar individualmente</a></div><label>Destinatario de la muestra<select data-sample-recipient>${sample.artifacts.map((a,index)=>`<option value="${index}">${E(a.recipient.shared_mailbox_label||a.recipient.address)}</option>`).join('')}</select></label><p data-sample-subject></p><iframe sandbox title="Muestra del correo validado"></iframe></article>`).join(''):'<p>No hay correos validados pendientes.</p>'}<h4>Excepciones · revisión individual obligatoria</h4>${preview.exceptions.map(i=>`<article class="campaign-batch-exception"><a class="button secondary" href="#/emails/${E(i.email_id)}">Revisar ${E(i.name)}</a><p>${E(i.reason)}</p></article>`).join('')||'<p>No hay excepciones.</p>'}${preview.eligible.length?'<button class="button primary" data-approve-batch>Aprobar todos los validados</button>':''}<p data-batch-message role="status"></p>`;
        target.querySelectorAll('.campaign-batch-sample').forEach((card,index)=>{
          const select=card.querySelector('select'),show=()=>{const artifact=preview.samples[index].artifacts[Number(select.value)];card.querySelector('[data-sample-subject]').textContent=artifact.content.subject;HooklightInertPreview.mount(card.querySelector('iframe'),artifact.content.html_body);};
          select.value=String(index%preview.samples[index].artifacts.length);select.onchange=show;show();
          if(preview.samples[index].artifacts.length===1)select.closest('label').hidden=true;
        });
        if(section==='emails'&&preview.samples.length){
          let sampleIndex=0;const cards=[...target.querySelectorAll('.campaign-batch-sample')],navigation=document.createElement('div');navigation.className='pending-sample-navigation';
          navigation.innerHTML='<strong data-sample-count></strong><button type="button" class="button quiet" data-sample-prev>Anterior</button><button type="button" class="button quiet" data-sample-next>Siguiente</button>';cards[0].before(navigation);
          const draw=()=>{cards.forEach((card,index)=>card.hidden=index!==sampleIndex);navigation.querySelector('[data-sample-count]').textContent=`Muestra ${sampleIndex+1} de ${cards.length}`;navigation.querySelector('[data-sample-prev]').disabled=sampleIndex===0;navigation.querySelector('[data-sample-next]').disabled=sampleIndex===cards.length-1;};
          navigation.querySelector('[data-sample-prev]').onclick=()=>{sampleIndex--;draw();};navigation.querySelector('[data-sample-next]').onclick=()=>{sampleIndex++;draw();};draw();
        }
        const all=[...preview.eligible,...preview.exceptions,...preview.approved];
        target.insertAdjacentHTML('beforeend',`<details class="pending-individual-list"><summary>Revisar todos individualmente (${all.length})</summary>${all.map((item,index)=>`<div class="campaign-batch-exception"><strong>${E(item.name)}</strong> <button type="button" class="button secondary" data-open-email="${index}">Abrir y revisar</button></div>`).join('')}</details><div data-individual-review></div>`);
        target.querySelectorAll('[data-open-email]').forEach(button=>button.onclick=async()=>{
          const item=all[Number(button.dataset.openEmail)],panel=target.querySelector('[data-individual-review]');
          if(!item.revision_id){panel.innerHTML='<p>Este correo todavía no tiene contenido generado. Abrilo para preparar su versión antes de revisarlo.</p><a class="button secondary" href="#/emails/'+E(item.email_id)+'">Abrir correo</a>';return;}
          reviewers.forEach(r=>r.reset());reviewers=[];
          const reviewer=createRevisionReviewController({api,context,ask,escapeHtml,host:panel,statusLabel:state=>status[state]||state,
            onError:error=>{if(current()&&error.name!=='AbortError')panel.textContent=error.message;},onDecision:()=>current()?onSaved():undefined});
          reviewers.push(reviewer);await reviewer.loadSingle(campaign.id,item.email_id,item.revision_id,item.revision_id,1);if(current())panel.scrollIntoView({block:'start'});
        });
        target.querySelectorAll('a[href^="#/emails/"]').forEach(link=>link.onclick=event=>{
          const index=all.findIndex(item=>item.email_id===decodeURIComponent(link.getAttribute('href').slice(9)));
          if(index<0)return;event.preventDefault();target.querySelector(`[data-open-email="${index}"]`).click();
        });
        const approve=target.querySelector('[data-approve-batch]');if(approve){
          approve.insertAdjacentHTML('beforebegin','<label class="pending-preview-check"><input type="checkbox" data-batch-reviewed>Revisé la muestra de correos y su contenido.</label>');
          approve.disabled=true;target.querySelector('[data-batch-reviewed]').onchange=event=>approve.disabled=!event.target.checked||preview.exceptions.length>0;
          if(preview.exceptions.length)approve.insertAdjacentHTML('afterend','<p class="help-copy">Resolvé las excepciones mediante revisión individual antes de aprobar el lote.</p>');
          approve.onclick=()=>{if(!target.querySelector('[data-batch-reviewed]').checked||preview.exceptions.length)return;return command(base+'/batch-review',{idempotency_key:crypto.randomUUID(),preview_hash:preview.preview_hash,confirmation:'APROBAR VALIDADOS'},approve,target.querySelector('[data-batch-message]'));};
        }
      }catch(error){if(current())target.textContent=error.message;}finally{if(current())previewButton.disabled=false;}};
    if(section==='emails'&&previewButton){previewButton.textContent='Actualizar muestra y excepciones';await previewButton.onclick();}
  }
  async function reviewSchedule(host,campaign){
    const version=epoch,who=identity(),base='/v1/operator/campaigns/'+encodeURIComponent(campaign.id),current=()=>version===epoch&&who===identity()&&host.isConnected;
    const [chosen,agenda]=await Promise.all([api(base+'/execution-selection'),api(base+'/schedule')]);if(!current())return;
    const box=document.createElement('section');box.className='pending-campaign-panel';host.append(box);
    box.innerHTML='<h2>Revisar programación</h2><p>Primero confirmá qué correos aprobados se programarán. Aprobar la programación guarda la agenda sin activar ni enviar.</p><div data-selection></div><div data-agenda></div><p data-message role="status"></p>';
    const emails=[];let cursor=null;const seen=new Set();
    do{const page=await api('/v1/operator/resources/emails?'+new URLSearchParams({scope:'organization',campaign_id:campaign.id,limit:100,...(cursor?{cursor}:{})}));if(!current())return;emails.push(...page.items);cursor=page.next_cursor;if(cursor&&seen.has(cursor))throw new Error('No se pudo completar la lista de correos.');if(cursor)seen.add(cursor);}while(cursor);
    await selection(box.querySelector('[data-selection]'),campaign,emails);if(!current())return;
    const selectionBox=box.querySelector('.flow-selection');if(selectionBox&&!chosen.usable)selectionBox.open=true;
    const window=agenda.authorized_window||{},today=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Argentina/Buenos_Aires'});
    const start=agenda.schedule?.allowed_start_date||[today,window.allowed_start_date||today].sort().at(-1),end=agenda.schedule?.allowed_end_date||window.allowed_end_date||'';
    const target=box.querySelector('[data-agenda]');
    target.innerHTML=`<form data-agenda-form><div class="pending-schedule-form"><label>Fecha de inicio<input type="date" name="start" required min="${E(window.allowed_start_date||'')}" value="${E(start)}"></label><label>Fecha de fin<input type="date" name="end" required max="${E(window.allowed_end_date||'')}" value="${E(end)}"></label></div><p class="help-copy">Zona horaria: Argentina · UTC−03:00. Distribución dentro del período autorizado.</p>${!chosen.usable?'<p class="notice warning">Aprobá los correos y confirmá una selección válida antes de programar.</p>':''}<button type="submit" class="button secondary" ${!chosen.usable||!manage()?'disabled':''}>Ver programación propuesta</button><div data-agenda-preview></div></form>`;
    const message=box.querySelector('[data-message]'),form=target.querySelector('form');let preview=null,previewInput=null;
    const present=result=>{
      const document=result.schedule,items=document?.items||[];
      target.querySelector('[data-agenda-preview]').innerHTML=`<p>${agenda.schedule?'Agenda registrada. ':''}${items.length} entregas · ${E(result.campaign_name||campaign.name)}</p>${(result.blockers||[]).map(b=>`<p class="notice warning">${E(b.reason)}</p>`).join('')}<details><summary>Ver fechas y entregas</summary><ul>${items.map(i=>`<li>${E(new Date(i.scheduled_at).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}))} · ${E(result.items?.find(e=>e.email_id===i.email_id)?.name||'Correo seleccionado')}</li>`).join('')}</ul></details>${preview?'<label class="pending-preview-check"><input type="checkbox" data-agenda-reviewed>Revisé las fechas, el alcance y la distribución de entregas.</label><button type="button" class="button primary" data-approve-agenda disabled>Aprobar programación</button>':''}`;
      const approve=target.querySelector('[data-approve-agenda]');if(approve){target.querySelector('[data-agenda-reviewed]').onchange=event=>approve.disabled=!event.target.checked;approve.onclick=()=>{if(!current()||!preview||!target.querySelector('[data-agenda-reviewed]').checked)return;return command(base+'/schedule/confirm',{...previewInput,preview_hash:preview.preview_hash,idempotency_key:crypto.randomUUID()},approve,message);};}
    };
    if(agenda.schedule)present(agenda);
    const invalidate=()=>{preview=previewInput=null;target.querySelector('[data-agenda-preview]').replaceChildren();};
    form.querySelectorAll('input').forEach(input=>input.oninput=invalidate);
    form.onsubmit=async event=>{event.preventDefault();if(!chosen.usable||!manage())return;const button=form.querySelector('button');button.disabled=true;
      try{const body={selection_id:chosen.selection.selection_id,selection_version:chosen.selection.version,selection_hash:chosen.selection.content_hash,expected_version:agenda.expected_version,allowed_start_date:form.elements.start.value,allowed_end_date:form.elements.end.value,randomization_seed:campaign.id+':pending-review'};
        const result=await api(base+'/schedule/preview',{method:'POST',body:JSON.stringify(body)});if(!current())return;preview=result;previewInput=body;present(result);
      }catch(error){if(current()&&error.name!=='AbortError'){invalidate();message.textContent=error.message;}}finally{if(current())button.disabled=false;}};
  }
  async function reviewProblem(host,campaign,{attentionState}={}){
    const version=epoch,who=identity(),base='/v1/operator/campaigns/'+encodeURIComponent(campaign.id);
    const data=await api(base+'/execution');if(version!==epoch||who!==identity()||!host.isConnected)return;
    const labels={failed:{label:'Envío fallido',tone:'failed',human:'requiere atención'},uncertain:{label:'Resultado incierto',tone:'uncertain',human:'conciliar sin reenviar'},accepted_unconfirmed:{label:'Aceptación del envío sin confirmar',tone:'uncertain',human:'conciliar sin reenviar'},failed_or_uncertain:{label:'Envío fallido o con resultado incierto',tone:'uncertain',human:'conciliar sin reenviar'}};
    const errors=(data.items||[]).filter(i=>Object.hasOwn(labels,i.state));
    if(!errors.length&&Object.hasOwn(labels,attentionState))errors.push({state:attentionState});
    const evidence='#/activity?'+new URLSearchParams({organization:campaign.organization_id,campaign:campaign.id});
    host.innerHTML=`<article class="pending-campaign-panel send-problem-detail" aria-label="Ficha del envío con problema"><aside class="send-problem-alert" role="alert"><strong>No hay evidencia suficiente de un envío correcto</strong><span>Revisá el resultado y el historial de esta campaña.</span></aside><h2>Qué pasó</h2>${errors.length?`<ul class="send-problem-events">${errors.map(i=>{const item=labels[i.state];return `<li class="send-problem-event is-${item.tone}"><div class="send-problem-event-label"><span class="send-problem-dot" aria-hidden="true"></span><strong>${E(item.label)}</strong></div>${i.updated_at?`<time datetime="${E(i.updated_at)}">${E(new Date(i.updated_at).toLocaleString('es-AR'))}</time>`:''}<p class="send-problem-human"><strong>En humano:</strong> ${E(item.human)}</p></li>`;}).join('')}</ul>`:'<p class="help-copy">El intento requiere atención. La ficha no tiene un resultado detallado; consultá la evidencia registrada.</p>'}<aside class="notice warning"><strong>No se reintenta desde esta ficha.</strong><span>Primero verificá la evidencia y conciliá el resultado para evitar un envío duplicado.</span></aside><div class="toolbar"><a class="button primary" href="#/campaigns/${E(campaign.id)}">Ver campaña</a><a class="button secondary" href="${E(evidence)}">Ver evidencia</a></div></article>`;
  }
  return {reset,inbox,notifications,request,recipients,generation,selection,execution,campaignReview,reviewSchedule,reviewProblem};
}
