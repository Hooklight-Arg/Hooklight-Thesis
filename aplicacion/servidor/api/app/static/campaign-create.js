/* B03: a small contextual operation; the global navigation remains in B13/B14. */
function createCampaignController({ api, context, openCampaign, onCreated = null, openDialog = null }) {
  const el = (id) => document.getElementById(id);
  const form = el('campaign-create-form');
  const name = el('campaign-create-name');
  const authorization = el('campaign-create-authorization');
  const message = el('campaign-create-message');
  let epoch = 0, listRequest = 0, offset = 0, pending = null, busy = false, options = [];
  const key = () => `hooklight_campaign_create:${context().user?.email}:${context().user?.organization_id}`;
  const scope = () => `${context().token}:${context().user?.organization_id}`;
  const path = () => `/v1/operator/organizations/${encodeURIComponent(context().user.organization_id)}`;
  const current = (version, identity) => version === epoch && identity === scope();
  function reveal(target) {
    target.style.scrollMarginTop = `${document.querySelector('.topbar').getBoundingClientRect().height + 16}px`;
    target.scrollIntoView({ block: 'start' });
  }
  function lock(value) {
    name.disabled = authorization.disabled = value;
    el('campaign-create-cancel').disabled = value;
    el('campaign-create-submit').disabled = busy;
  }
  function reset() {
    epoch++; offset = 0; pending = null; busy = false; options = [];
    el('context-campaigns').hidden = true;
    el('context-campaign-list').replaceChildren();
    form.reset(); form.hidden = true; message.textContent = ''; lock(false);
  }
  function consentDetail() {
    const item = options.find((item) => item.id === authorization.value);
    el('campaign-authorization-detail').textContent = item
      ? `Alcance: simulación controlada de phishing. Sistemas autorizados: ${item.authorized_brand_names || 'Según autorización institucional'}.`
      : '';
  }
  async function list() {
    const version = epoch, identity = scope(), request = ++listRequest;
    const result = await api(`${path()}/campaigns?limit=10&offset=${offset}`);
    if (!current(version, identity) || request !== listRequest) return;
    const target = el('context-campaign-list');
    target.replaceChildren();
    if (!result.items.length) target.textContent = 'Todavía no hay campañas en esta organización.';
    for (const item of result.items) {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'list-item';
      const title = document.createElement('strong'); title.textContent = item.name || 'Campaña anterior sin nombre';
      const detail = document.createElement('span');
      detail.textContent = item.status === 'draft' ? 'Borrador · Abrir campaña' : 'Abrir campaña';
      button.append(title, detail);
      button.addEventListener('click', () => openCampaign(item.id));
      target.append(button);
    }
    el('campaign-list-previous').disabled = offset === 0;
    el('campaign-list-next').disabled = !result.has_more;
  }
  async function load({showList=true} = {}) {
    reset();
    const user = context().user;
    if (!user || !['platform_admin', 'campaign_manager', 'approver'].includes(user.role)) return;
    const version = epoch, identity = scope();
    el('context-campaigns').hidden = false;
    el('campaign-organization-name').textContent = showList ? user.organization_name : 'Campañas';
    el('campaign-create-organization').textContent = user.organization_name;
    const mayCreate = ['platform_admin', 'campaign_manager'].includes(user.role);
    el('new-campaign').hidden = !mayCreate;
    el('new-campaign').disabled = true;
    try {
      el('context-campaign-list').hidden = !showList;
      el('campaign-list-previous').parentElement.hidden = !showList;
      if (showList) await list();
      if (!mayCreate || !current(version, identity)) return;
      const result = await api(`${path()}/campaign-options`);
      if (!current(version, identity)) return;
      options = result.authorizations;
      authorization.replaceChildren();
      for (const item of options) {
        const option = document.createElement('option'); option.value = item.id;
        const date = (value) => new Date(value).toLocaleDateString('es-AR');
        option.textContent = `${item.authority_first_name} ${item.authority_last_name} · ${date(item.allowed_start_date)} al ${date(item.allowed_end_date)}`;
        authorization.append(option);
      }
      el('new-campaign').disabled = false;
      el('campaign-create-submit').disabled = !options.length;
      message.textContent = options.length ? '' : 'No hay una autorización institucional vigente y aprobada. Revisá las solicitudes de esta organización.';
      // Preserve the same operation across a lost response or a page reload.
      try { pending = JSON.parse(sessionStorage.getItem(key()) || 'null'); } catch (_) { pending = null; }
      if (pending) {
        form.hidden = Boolean(openDialog); name.value = pending.name;
        authorization.value = pending.authorization_id;
        message.textContent = 'Hay una creación pendiente de confirmar. Reintentá para recuperar el resultado sin duplicarla.';
        lock(true);
      }
      consentDetail();
    } catch (error) {
      if (current(version, identity)) message.textContent = error.message;
    }
  }
  el('new-campaign').addEventListener('click', () => {
    if(openDialog){openDialog({id:context().user.organization_id,name:context().user.organization_name});return;}
    if(!name.value.trim())name.value='Concientización - '+context().user.organization_name;
    form.hidden = false; el('campaign-create-submit').disabled = !options.length || busy; consentDetail(); reveal(form); name.focus({ preventScroll: true });
  });
  el('campaign-create-cancel').addEventListener('click', () => { form.hidden = true; form.reset(); el('new-campaign').focus(); });
  authorization.addEventListener('change', consentDetail);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (busy) return;
    if (!options.length && !pending) { message.textContent='Esta organización necesita una autorización institucional vigente y aprobada. Revisá sus solicitudes antes de crear la campaña.'; return; }
    name.setCustomValidity('');
    if (!pending && (!name.value.trim() || /\p{C}/u.test(name.value))) {
      name.setCustomValidity('Escribí un nombre visible para la campaña.'); name.reportValidity(); return;
    }
    if (!pending && !form.reportValidity()) return;
    const version = epoch, identity = scope(), storageKey = key(), endpoint = path();
    pending ||= { name: name.value.trim(), authorization_id: authorization.value, idempotency_key: crypto.randomUUID() };
    sessionStorage.setItem(storageKey, JSON.stringify(pending));
    busy = true; lock(true); message.textContent = 'Creando campaña…';
    try {
      const result = await api(`${endpoint}/campaigns`, { method: 'POST', body: JSON.stringify(pending) });
      sessionStorage.removeItem(storageKey);
      if (!current(version, identity)) return;
      pending = null; form.reset(); form.hidden = true;
      message.textContent = `Campaña «${result.campaign.name}» creada en ${context().user.organization_name}. Quedó desactivada; no se enviaron correos.`;
      reveal(el('context-campaigns')); el('new-campaign').focus({ preventScroll: true });
      offset = 0;
      if (onCreated) await onCreated(result.campaign);
      else try { await list(); } catch (_) { message.textContent += ' Actualizá la lista para verla.'; }
    } catch (error) {
      if (!current(version, identity)) return;
      if (error.status >= 400 && error.status < 500 && ![408,429].includes(error.status)) {
        sessionStorage.removeItem(storageKey); pending = null;
      }
      message.textContent = pending ? 'No se pudo confirmar el resultado. Reintentá la misma creación; se conservará una sola campaña.' : error.message;
    } finally {
      if (current(version, identity)) { busy = false; lock(Boolean(pending)); }
    }
  });
  name.addEventListener('input', () => name.setCustomValidity(''));
  el('campaign-list-refresh').addEventListener('click', load);
  for (const [id, delta] of [['campaign-list-previous', -10], ['campaign-list-next', 10]]) {
    el(id).addEventListener('click', async () => {
      offset = Math.max(0, offset + delta);
      try { await list(); } catch (error) { message.textContent = error.message; }
    });
  }
  return { load, reset, open:()=>el('new-campaign').click() };
}

/* The organization and creation form stay in one dialog; its tenant token never
   replaces the main session. Creation still consumes only the B03 command. */
function createCampaignDialog({api,context,escapeHtml,filters=()=>({}),onCreated}) {
  const E=escapeHtml,dialog=document.getElementById('campaign-selection-dialog'),form=dialog.querySelector('form');
  const who=()=>`${context().token}:${context().user?.email}:${context().user?.role}:${context().user?.organization_id}`;
  const storageKey=id=>`hooklight_campaign_create:${context().user?.email}:${id}`;
  let epoch=0,listTicket=0,choiceTicket=0,timer=null,opener=null,organization=null,authorizations=[],tenantToken='',pending=null,busy=false,loading=false,cursor=null,organizations=[];
  const date=value=>value?new Intl.DateTimeFormat('es-AR',{timeZone:'America/Argentina/Buenos_Aires'}).format(new Date(value)):'Sin informar';
  const field=name=>form.elements.namedItem(name);
  const note=()=>form.querySelector('[data-campaign-dialog-message]');
  function reset(){epoch++;listTicket++;choiceTicket++;clearTimeout(timer);busy=false;loading=false;organization=null;tenantToken='';pending=null;if(dialog.open)dialog.close();}
  dialog.addEventListener('close',()=>{if(dialog.open)return;reset();opener?.isConnected&&opener.focus({preventScroll:true});});
  dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});
  function restorePending(){
    pending=null;
    try{const value=JSON.parse(sessionStorage.getItem(storageKey(organization.id))||'null');if(typeof value?.name==='string'&&typeof value.authorization_id==='string'&&typeof value.idempotency_key==='string')pending=value;}catch(_){}
  }
  function details(){
    const item=authorizations.find(value=>value.id===field('authorization_id').value),target=form.querySelector('[data-campaign-consent]');
    target.hidden=!item;if(!item){target.replaceChildren();return;}
    const difficulty={baja:'Baja',media:'Media',alta:'Alta'}[item.difficulty]||'Según autorización';
    target.innerHTML=`<dl><div><dt>Período autorizado</dt><dd>${E(date(item.allowed_start_date))} al ${E(date(item.allowed_end_date))}</dd></div><div><dt>Dificultad</dt><dd>${E(difficulty)}</dd></div>${item.notes?`<div><dt>Objetivo</dt><dd>${E(item.notes)}</dd></div>`:''}<div><dt>Sistemas autorizados</dt><dd>${E(item.authorized_brand_names||'Según autorización institucional')}</dd></div></dl>`;
  }
  function showAuthorizationBlocker(availability){
    const box=form.querySelector('[data-campaign-authorization-blocker]'),code=availability?.code||'missing';
    const titles={missing:'Falta una autorización vinculada',expired:'La autorización está vencida',review_required:'La autorización requiere revisión',unavailable:'La autorización no está disponible para esta campaña'};
    const explanation=code==='expired'?`La última autorización venció el ${date(availability.latest_end)}.`:code==='missing'?'Esta organización no tiene una autorización institucional vinculada.':code==='review_required'?'Las solicitudes vinculadas todavía no están aprobadas.':'Las autorizaciones vinculadas no cumplen el período o alcance requerido.';
    const admin=context().user.role==='platform_admin';
    const renewal=availability?.renewal_available??code==='expired';
    const next=renewal?`Renová la autorización de <b>${E(organization.name)}</b> con sus datos precargados y un período nuevo. ${admin?'Después, aprobá la renovación en Solicitudes.':'Pedile a un administrador el enlace privado de renovación y su aprobación.'}`:`Registrá una autorización con un período vigente. ${admin?'Después, en Solicitudes, aprobala y vinculala a':'Un administrador debe aprobarla y vincularla a'} <b>${E(organization.name)}</b> como organización existente.`;
    box.innerHTML=`<strong>${E(titles[code]||titles.unavailable)}</strong><p>${E(explanation)}</p><p>${next}</p><div>${renewal?(admin?'<button class="button secondary" type="button" data-open-campaign-renewal>Renovar autorización ↗</button>':''):'<a class="button secondary" href="/intake/" target="_blank" rel="noopener">Completar autorización ↗</a>'}${admin?'<a class="text-button" href="#/intakes" data-review-campaign-requests>Revisar solicitudes</a>':''}</div>`;
    box.hidden=false;box.querySelector('[data-review-campaign-requests]')?.addEventListener('click',()=>dialog.close());
    const renew=box.querySelector('[data-open-campaign-renewal]');
    if(renew)renew.onclick=async()=>{
      if(renew.disabled)return;
      const version=epoch,choice=choiceTicket,id=organization.id,identity=who();
      const current=()=>version===epoch&&choice===choiceTicket&&identity===who()&&dialog.open&&organization?.id===id&&renew.isConnected;
      const popup=window.open('about:blank','_blank');
      if(popup){popup.opener=null;popup.document.title='Renovación de autorización';popup.document.body.textContent='Cargando el formulario de renovación…';}
      renew.disabled=true;note().textContent='Preparando la renovación de '+organization.name+'…';
      try{
        const result=await api(`/v1/operator/organizations/${encodeURIComponent(id)}/renewal-link`,{method:'POST',authorizationToken:tenantToken});
        if(!current()){popup?.close();return;}
        const url=new URL(result.url,location.origin);
        if(url.origin!==location.origin||url.pathname!=='/intake/intake.html'||!url.hash.startsWith('#renewal='))throw new Error('No se pudo confirmar el enlace de renovación.');
        note().textContent='Completá la renovación y aprobala en Solicitudes. Después, usá Actualizar autorizaciones para continuar con esta campaña.';
        if(popup&&!popup.closed)popup.location.replace(url.href);
        else{const link=document.createElement('a');link.href=url.href;link.target='_blank';link.rel='noopener';link.textContent='Abrir el formulario de renovación';note().append(' ',link);}
      }catch(error){popup?.close();if(current()&&error.name!=='AbortError')note().textContent=error.message;}
      finally{if(current())renew.disabled=false;}
    };
  }
  function validate(){
    const complete=Boolean(organization&&!loading&&tenantToken&&field('name').value.trim()&&!/\p{C}/u.test(field('name').value)&&authorizations.some(a=>a.id===field('authorization_id').value));
    form.querySelector('[data-create-campaign-submit]').disabled=busy||(!pending&&!complete);
    field('name').disabled=busy||loading||Boolean(pending);
    field('authorization_id').disabled=busy||loading||Boolean(pending)||!authorizations.length;
    form.querySelector('[data-change-campaign-organization]').disabled=busy||Boolean(pending);
    form.querySelector('[data-cancel-campaign-dialog]').disabled=busy;
    const completion=form.querySelector('[data-campaign-completion]');completion.classList.toggle('is-complete',complete&&!pending);
    completion.textContent=busy?'Creando campaña…':pending?'Hay una creación pendiente. Reintentá para confirmar el resultado sin duplicarla.':!organization?'Elegí una organización para continuar.':loading?'Cargando autorizaciones…':!authorizations.length?'Esta organización necesita una autorización institucional vigente y aprobada.':!field('name').value.trim()?'Completá el nombre de la campaña.':!complete?'Elegí una autorización institucional.':'Todo listo para crear la campaña.';
  }
  async function open(initialOrganization=null){
    if(!['platform_admin','campaign_manager'].includes(context().user?.role))return;
    reset();opener=document.activeElement;const version=epoch,identity=who(),current=()=>version===epoch&&identity===who()&&dialog.open;
    authorizations=[];organizations=[];cursor=null;let suggestedName='';
    form.innerHTML=`<h2 id="campaign-selection-title">Nueva campaña</h2><p class="org-create-help">Los campos con * son obligatorios.</p>
      <label for="campaign-organization-query">Organización *</label><div data-campaign-organization-picker><input id="campaign-organization-query" name="organization_search" type="search" maxlength="160" placeholder="Buscar organización" autocomplete="off"><div id="campaign-organization-options" aria-live="polite"></div><button class="text-button" type="button" data-more-campaign-organizations hidden>Ver más organizaciones</button></div>
      <div class="campaign-chosen-organization" data-campaign-chosen hidden><strong data-campaign-chosen-name></strong><button type="button" class="text-button" data-change-campaign-organization>Cambiar</button></div>
      <div data-campaign-creation-fields hidden><label for="campaign-dialog-name">Nombre de campaña *</label><input id="campaign-dialog-name" name="name" maxlength="240" autocomplete="off" required placeholder="Por ejemplo: Concientización Octubre 2026">
      <label for="campaign-dialog-authorization">Autorización institucional *</label><select id="campaign-dialog-authorization" name="authorization_id" required><option value="">Seleccioná una autorización</option></select><p class="org-create-help">El período y alcance se conservan según la autorización elegida.</p><div class="campaign-consent-summary" data-campaign-consent hidden></div>
      <div class="campaign-authorization-blocker" data-campaign-authorization-blocker role="status" hidden></div><button type="button" class="text-button" data-retry-campaign-options hidden>Reintentar carga de autorizaciones</button></div>
      <p class="message" data-campaign-dialog-message role="status"></p><div class="toolbar campaign-dialog-actions"><p class="org-create-completion" data-campaign-completion role="status"></p><button class="button primary" type="submit" data-create-campaign-submit disabled>Crear campaña</button><button class="button quiet" type="button" data-cancel-campaign-dialog>Cancelar</button><p class="org-create-help campaign-create-boundary">Se crea como borrador. Los correos se preparan en el siguiente paso.</p></div>`;
    const picker=form.querySelector('[data-campaign-organization-picker]'),target=form.querySelector('#campaign-organization-options'),search=field('organization_search'),chosen=form.querySelector('[data-campaign-chosen]'),fields=form.querySelector('[data-campaign-creation-fields]');
    async function list(more=false){
      const ticket=++listTicket;target.setAttribute('aria-busy','true');if(!more){organizations=[];cursor=null;target.textContent='Buscando organizaciones…';}
      try{
        const result=await api('/v1/operator/resources/organizations?'+new URLSearchParams({scope:context().user.role==='platform_admin'?'global':'organization',...filters(),search:search.value.trim(),limit:20,...(more&&cursor?{cursor}:{})}));
        if(!current()||ticket!==listTicket||organization)return;
        organizations.push(...result.items);cursor=result.next_cursor;target.innerHTML=organizations.map(row=>`<button type="button" class="campaign-organization-option" data-choose-organization="${E(row.id)}"><strong>${E(row.name)}</strong><span aria-hidden="true">›</span></button>`).join('')||'<p class="org-create-help">No hay organizaciones para esta búsqueda.</p>';
        form.querySelector('[data-more-campaign-organizations]').hidden=!cursor;target.querySelectorAll('[data-choose-organization]').forEach(button=>button.onclick=()=>choose(organizations.find(row=>row.id===button.dataset.chooseOrganization)));
        note().textContent='';
      }catch(error){if(current()&&ticket===listTicket&&error.name!=='AbortError'){target.replaceChildren();note().textContent=error.message;const retry=document.createElement('button');retry.type='button';retry.className='text-button';retry.textContent='Reintentar búsqueda';retry.onclick=()=>list();target.append(retry);}}
      finally{if(current()&&ticket===listTicket)target.setAttribute('aria-busy','false');}
    }
    async function choose(value){
      if(!value||busy||pending)return;
      clearTimeout(timer);listTicket++;const choice=++choiceTicket;organization=value;loading=true;tenantToken='';authorizations=[];
      picker.hidden=true;chosen.hidden=false;fields.hidden=false;form.querySelector('[data-campaign-chosen-name]').textContent=value.name;
      if(!field('name').value.trim()||field('name').value===suggestedName)field('name').value='Concientización - '+value.name;
      suggestedName='Concientización - '+value.name;
      field('authorization_id').replaceChildren(new Option('Cargando autorizaciones…',''));form.querySelector('[data-campaign-consent]').hidden=true;form.querySelector('[data-campaign-authorization-blocker]').hidden=true;form.querySelector('[data-retry-campaign-options]').hidden=true;note().textContent='';validate();
      try{
        if(context().user.organization_id===value.id)tenantToken=context().token;
        else{const result=await api('/v1/auth/organization',{method:'POST',body:JSON.stringify({organization_id:value.id})});if(!current()||choice!==choiceTicket)return;if(result.user?.organization_id!==value.id||!result.access_token)throw new Error('No se pudo confirmar la organización elegida.');tenantToken=result.access_token;}
        const result=await api(`/v1/operator/organizations/${encodeURIComponent(value.id)}/campaign-options`,{authorizationToken:tenantToken});if(!current()||choice!==choiceTicket)return;
        if(result.organization.id!==value.id)throw new Error('La autorización no corresponde a la organización elegida.');
        authorizations=result.authorizations;field('authorization_id').replaceChildren(new Option('Seleccioná una autorización',''));
        authorizations.forEach(item=>field('authorization_id').add(new Option(`${item.authority_first_name} ${item.authority_last_name} · ${date(item.allowed_start_date)} al ${date(item.allowed_end_date)}`,item.id)));
        restorePending();if(pending){field('name').value=pending.name;if(!authorizations.some(a=>a.id===pending.authorization_id))field('authorization_id').add(new Option('Autorización de la creación pendiente',pending.authorization_id));field('authorization_id').value=pending.authorization_id;}
        if(!authorizations.length&&!pending){field('authorization_id').replaceChildren(new Option('No hay autorizaciones vigentes',''));showAuthorizationBlocker(result.authorization_availability);const retry=form.querySelector('[data-retry-campaign-options]');retry.hidden=false;retry.textContent='Actualizar autorizaciones';}
        details();
      }catch(error){if(current()&&choice===choiceTicket&&error.name!=='AbortError'){note().textContent=error.message;form.querySelector('[data-retry-campaign-options]').hidden=false;form.querySelector('[data-retry-campaign-options]').textContent='Reintentar carga de autorizaciones';}}
      finally{if(current()&&choice===choiceTicket){loading=false;validate();field('name').focus({preventScroll:true});}}
    }
    form.querySelector('[data-change-campaign-organization]').onclick=()=>{choiceTicket++;organization=null;tenantToken='';authorizations=[];picker.hidden=false;chosen.hidden=true;fields.hidden=true;note().textContent='';validate();search.focus({preventScroll:true});list();};
    search.oninput=()=>{clearTimeout(timer);listTicket++;timer=setTimeout(()=>list(),240);};
    search.onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();clearTimeout(timer);list();}};
    form.querySelector('[data-more-campaign-organizations]').onclick=()=>list(true);
    form.querySelector('[data-retry-campaign-options]').onclick=()=>choose(organization);
    field('name').oninput=()=>{field('name').setCustomValidity('');validate();};field('authorization_id').onchange=()=>{details();validate();};
    form.querySelector('[data-cancel-campaign-dialog]').onclick=()=>dialog.close();
    form.onsubmit=async event=>{
      event.preventDefault();if(busy||!organization||loading)return;
      if(!pending){field('name').setCustomValidity(!field('name').value.trim()||/\p{C}/u.test(field('name').value)?'Escribí un nombre visible para la campaña.':'');if(!form.reportValidity()||!authorizations.some(a=>a.id===field('authorization_id').value))return;}
      const key=storageKey(organization.id),id=organization.id;pending||={name:field('name').value.trim(),authorization_id:field('authorization_id').value,idempotency_key:crypto.randomUUID()};
      try{sessionStorage.setItem(key,JSON.stringify(pending));}catch(_){note().textContent='No se pudo guardar el intento. Permití el almacenamiento de la pestaña antes de crear.';return;}
      busy=true;validate();note().textContent='';
      try{
        const result=await api(`/v1/operator/organizations/${encodeURIComponent(id)}/campaigns`,{method:'POST',authorizationToken:tenantToken,body:JSON.stringify(pending)});sessionStorage.removeItem(key);
        if(!current())return;pending=null;busy=false;dialog.close();onCreated(result.campaign);
      }catch(error){if(!current()||error.name==='AbortError')return;if(error.status>=400&&error.status<500&&![408,429].includes(error.status)){sessionStorage.removeItem(key);pending=null;}note().textContent=pending?'No se pudo confirmar el resultado. Reintentá la misma creación para recuperarla sin duplicar.':error.message;}
      finally{if(current()){busy=false;validate();}}
    };
    dialog.showModal();validate();if(initialOrganization)await choose(initialOrganization);else{search.focus();await list();}
  }
  return {open,reset};
}
