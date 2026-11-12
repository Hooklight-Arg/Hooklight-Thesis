/* B07: adaptation of the existing review panel, no execution controls. */
function revisionPreviewDocument(html) {
  const parsed = new DOMParser().parseFromString(html, 'text/html');
  parsed.querySelectorAll('script,iframe,object,embed,form,input,button,link,base,meta').forEach(node => node.remove());
  parsed.querySelectorAll('*').forEach(node => {
    [...node.attributes].forEach(attribute => {
      if (/^on/i.test(attribute.name) || ['srcset', 'action', 'formaction', 'ping', 'target'].includes(attribute.name)) node.removeAttribute(attribute.name);
      if (attribute.name === 'src' && !attribute.value.startsWith('data:')) node.removeAttribute('src');
    });
    if (node.hasAttribute('href')) node.removeAttribute('href');
  });
  const policy = parsed.createElement('meta');
  policy.httpEquiv = 'Content-Security-Policy';
  policy.content = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'";
  parsed.head.prepend(policy);
  return '<!doctype html>' + parsed.documentElement.outerHTML;
}

function researchEvidenceMarkup(evidence, escapeHtml) {
  const E=escapeHtml;
  if(!evidence)return '<p class="help-copy">Sin referencia documentada registrada en esta versión.</p>';
  const ref=evidence.reference_snapshot,documented=evidence.basis==='documented_case'&&ref;
  const sources=(ref?.sources||[]).map(source=>{let url;try{url=new URL(source.final_url||source.url);if(url.protocol!=='https:'||url.username||url.password)return '';}catch(_){return '';}
    return `<li><a href="${E(url.href)}" target="_blank" rel="noopener noreferrer">${E(source.title)}</a> · ${E(source.publisher)}<br>Publicación: ${E(source.published_on||'Fecha no verificada')} · Consulta: ${E(new Date(source.retrieved_at).toLocaleString('es-AR'))}<details><summary>Evidencia conservada</summary><p>${E(source.paraphrase||source.excerpt||'')}</p><p>${E(source.locator||'Referencia histórica')}</p><code class="review-hash">${E(source.content_sha256)}</code></details></li>`;}).join('');
  const features=new Map((ref?.features||[]).map(f=>[f.key,f]));
  const used=(evidence.adaptations||[]).map(a=>`<li><strong>${E(features.get(a.feature_key)?.description||a.feature_key)}</strong> · ${E({recreated:'Recreado',neutralized:'Neutralizado',omitted:'Omitido'}[a.action])}<br>${E(a.explanation)}${a.rendered_excerpt?`<blockquote>${E(a.rendered_excerpt)}</blockquote>`:''}</li>`).join('');
  const local=evidence.adapted_context||{};
  const contextMarkup=`<p>Destino: Argentina · es-AR · ${E(evidence.composition_mode==='verbatim'?'Texto aportado para reproducción literal':'Redacción original')}</p><p>Rubro: ${E(local.industry||'Sin informar')} · Área: ${E(local.area||'Sin informar')} · Cargo: ${E(local.role||'Sin informar')}</p>${evidence.visual_identity?.brand?`<p>Identidad visual: ${E(evidence.visual_identity.brand)} · logo cacheado verificado · perfil ${E(evidence.visual_identity.profile_version)}<br><code class="review-hash">${E(evidence.visual_identity.logo_sha256)}</code></p>`:''}${evidence.similarity_check?.algorithm?`<p>Control de copia: ${E(evidence.similarity_check.matching_windows)} coincidencias de secuencias · ${E(evidence.similarity_check.algorithm)}</p>`:''}`;
  return (evidence.policy_version === 'hooklight.documented-phishing.v2' ? contextMarkup : '') + `<section class="research-evidence"><p><strong>${documented?'Basado en caso documentado':'Escenario educativo genérico'}</strong> · ${E(evidence.generation_mode.toUpperCase())}</p><p>${E(evidence.reason)}</p>${evidence.brand_name?`<p>Marca seleccionada: ${E(evidence.brand_name)}</p>`:''}${documented?`<p>Marca del caso: ${E(ref.documented_brand)} · ${E(ref.country)}</p><p><strong>${E(ref.title)}</strong></p><p>${E(ref.summary)}</p><p>Verificación: ${E({documented:'Publicación recuperada y características respaldadas',human_reviewed:'Caso revisado por una persona'}[ref.verification]||'Insuficiente')} · Evidencia visual: ${E({unavailable:'Sin captura verificada',described:'Rasgos descritos en la publicación',capture_verified:'Captura verificada'}[ref.visual_evidence])}</p><details><summary>Fuentes del caso (${ref.sources.length})</summary><ul>${sources}</ul></details><details><summary>Características utilizadas en esta versión</summary><ul>${used}</ul></details>`:''}<details><summary>Identidad de la referencia y composición</summary><p>Plantilla: ${E(evidence.template_id)} · versión ${E(evidence.template_version)}</p>${evidence.reference_hash?`<code class="review-hash">${E(evidence.reference_hash)}</code>`:''}<p>Revisión: ${E(evidence.revision_id)}</p></details></section>`;
}

function createRevisionReviewController({ api, context, ask, escapeHtml, statusLabel, onError, host: customHost = null, onDecision = null }) {
  const host = customHost || document.querySelector('#revision-review-list');
  let epoch = 0, campaign = '', pending = null, busy = false;
  const scope = () => `${context().token}:${context().user?.organization_id}`;
  const pendingKey = () => `hooklight_revision_review:${context().user?.email}:${context().user?.organization_id}`;
  function savePending() {
    if (pending) sessionStorage.setItem(pendingKey(),JSON.stringify(pending));
    else sessionStorage.removeItem(pendingKey());
  }
  const current = (ticket,identity) => ticket === epoch && identity === scope();
  const base = email => `/v1/operator/campaigns/${encodeURIComponent(campaign)}/emails/${encodeURIComponent(email)}`;
  function reset() { epoch++; campaign = ''; pending = null; busy = false; host.replaceChildren(); host.hidden = true; }
  function clearSensitive() { host.querySelectorAll('iframe').forEach(frame => { frame.srcdoc = ''; }); }
  function lock(value) { busy = value; host.querySelectorAll('button,select,textarea').forEach(node => { node.disabled = value; }); }
  function effectiveLabel(effective) {
    if (!effective.approval) return 'Sin revisión efectiva aprobada';
    return `Contenido efectivo: revisión aprobada${effective.usable ? '' : ' · uso bloqueado: '+effective.reason}`;
  }
  function renderHistory(card,items) {
    card.querySelector('[data-review-history]').innerHTML = items.map(review => {
      const number = card.revisions.find(revision => revision.id === review.revision_id)?.number || 'registrada';
      return `<li>Versión ${escapeHtml(number)} · ${escapeHtml(statusLabel(review.decision))} · ${escapeHtml(new Date(review.reviewed_at).toLocaleString('es-AR'))}</li>`;
    }).join('') || '<li>Sin decisiones registradas</li>';
  }
  async function preview(card,email,revision) {
    const ticket = epoch, identity = scope(), requestTicket=card.previewTicket=(card.previewTicket||0)+1;
    const panel = card.querySelector('[data-review-preview]');
    panel.replaceChildren();
    const result = await api(`${base(email)}/revisions/${encodeURIComponent(revision)}/preview`);
    if (!current(ticket,identity) || card.previewTicket!==requestTicket || card.querySelector('select').value !== revision) return;
    if (result.email.email_id !== email || result.revision.revision_id !== revision || result.email.campaign_id !== campaign) throw new Error('El contenido no corresponde al correo elegido.');
    card.preview = result;
    const number = result.revision.document.number;
    const effectiveNumber = card.revisions.find(r => r.id === result.effective.revision_id)?.number;
    card.querySelector('[data-effective-summary]').textContent = result.effective.approval
      ? `Aprobada/efectiva: revisión ${effectiveNumber || 'registrada'}${result.effective.usable ? '' : ' · uso bloqueado'}` : 'Sin revisión efectiva aprobada';
    const permitted = ['platform_admin','approver'].includes(context().user?.role);
    const artifacts = result.revision.document.artifacts;
    panel.innerHTML = `<p><strong>${result.latest_revision.id===revision?'Versión actual':'Versión histórica'} · Versión ${escapeHtml(number)}</strong> · ${escapeHtml(statusLabel(result.decision?.decision || 'pending'))}</p>
      <p>Última disponible: versión ${escapeHtml(result.latest_revision.number)}.</p>
      ${result.approval_block_reason ? `<p class="message">${escapeHtml(result.approval_block_reason)}</p>` : ''}
      <details><summary>Identidad del contenido revisado</summary><code class="review-hash">${escapeHtml(result.revision.content_hash)}</code><p>Versión de destinatarios: ${escapeHtml(result.revision.recipient_set?.document.version || 'sin vínculo')}</p></details>
      <label>Contenido personalizado<select data-review-artifact>${artifacts.map((a,i) => `<option value="${i}">${escapeHtml(a.recipient.shared_mailbox_label || a.recipient.address)} · ${escapeHtml(a.content.subject)}</option>`).join('')}</select></label>
      <p data-artifact-sender></p><iframe sandbox title="Correo de la revisión seleccionada"></iframe>
      <details><summary>Página educativa de esta revisión</summary><iframe sandbox title="Página educativa de la revisión seleccionada"></iframe></details>
      ${permitted && result.can_review ? `<div class="review-actions"><button class="button approve" data-review-decision="approved" ${result.can_approve ? '' : 'disabled'}>Aprobar</button><button class="button secondary" data-review-decision="correction_requested">Pedir corrección</button><button class="button danger" data-review-decision="rejected">Rechazar</button></div>` : ''}
      <button class="button secondary" data-review-retry hidden>Reintentar la misma decisión</button><p data-review-message role="status"></p>`;
    const chooseArtifact = () => {
      const artifact = artifacts[Number(panel.querySelector('[data-review-artifact]').value)];
      const frames = panel.querySelectorAll('iframe');
      const provenance=result.revision.generation_info?.artifacts?.[artifact.artifact_id]?.context_trace;
      panel.querySelector('[data-artifact-sender]').innerHTML = `<strong>Asunto:</strong> ${escapeHtml(artifact.content.subject)}<br><strong>Identidad simulada:</strong> ${escapeHtml(artifact.content.sender_name)}<br><strong>Remitente técnico:</strong> ${escapeHtml(artifact.content.sender_email)} · Hooklight / Mailgun<br><strong>Destinatario:</strong> ${escapeHtml(artifact.recipient.shared_mailbox_label||'Persona autorizada')} &lt;${escapeHtml(artifact.recipient.address)}&gt;${provenance?`<details><summary>Contexto utilizado en esta versión</summary><p>Organización: ${escapeHtml(provenance.local_context.organization)} · sector: ${escapeHtml(provenance.local_context.sector)}</p><p>Área objetivo: ${escapeHtml(provenance.local_context.recipient_area||'Sin informar')} · rol: ${escapeHtml(provenance.local_context.recipient_role||'Sin informar')}</p><p>Escenario: ${escapeHtml(provenance.local_context.scenario_used)}</p><p>Sistemas declarados: ${escapeHtml((provenance.local_context.declared_systems||[]).map(s=>s.name).join(', ')||'Ninguno')}</p><p>Identidad: ${escapeHtml(provenance.simulated_identity.basis)}</p><p>Política: ${escapeHtml(provenance.policy_version)}. Identificadores personales vinculados en LOCAL.</p><details><summary>Huella del contexto y datos enviados al proveedor</summary><code class="review-hash">${escapeHtml(provenance.provider_payload_hash)}</code><pre class="context-trace-data"></pre></details></details>`:'<p class="help-copy">Esta versión no conserva trazabilidad detallada del contexto usado. Su contenido original se mantiene.</p>'}`;
      if(provenance) {
        panel.querySelector('.context-trace-data').textContent=JSON.stringify(provenance.provider_payload,null,2);
        const reference=provenance.brand_reference;
        const detail=document.createElement('details');detail.className='brand-reference-evidence';
        detail.innerHTML='<summary>Referencia pública de marca utilizada</summary><p></p>';
        detail.querySelector('p').textContent=reference?.status==='available'?`Referencia de ${reference.brand}. Rasgos de páginas públicas, composición original; no una plantilla oficial de email. Consulta: ${reference.checked_at}.`: 'Sin referencia pública confiable en esta versión. Se conserva la generación segura y su historial.';
        for(const source of reference?.sources||[]){let url;try{url=new URL(source.url);if(url.protocol!=='https:')continue;}catch(_){continue;}const row=document.createElement('p'),link=document.createElement('a');link.textContent=source.title||source.url;link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';row.append(link,document.createTextNode(' · SHA-256 '+source.sha256));detail.append(row);}
        panel.querySelector('[data-artifact-sender]').append(detail);
      }
      const research=document.createElement('div');
      research.innerHTML=researchEvidenceMarkup(result.revision.generation_info?.artifacts?.[artifact.artifact_id]?.research_evidence,escapeHtml);
      panel.querySelector('[data-artifact-sender]').append(research);
      frames[0].srcdoc = revisionPreviewDocument(artifact.content.html_body);
      frames[1].srcdoc = revisionPreviewDocument(artifact.content.landing_html);
    };
    panel.querySelector('[data-review-artifact]').addEventListener('change',chooseArtifact);
    chooseArtifact();
    panel.querySelectorAll('[data-review-decision]').forEach(button => button.addEventListener('click',() => decide(card,email,revision,button.dataset.reviewDecision).catch(onError)));
    panel.querySelector('[data-review-retry]').addEventListener('click',() => submit(card,ticket,identity).catch(onError));
    panel.querySelector('[data-review-retry]').hidden = !pending || pending.path !== `${base(email)}/revisions/${encodeURIComponent(revision)}/review`;
  }
  async function decide(card,email,revision,decision) {
    if (busy) return;
    if (pending) throw new Error('Reintentá la misma decisión pendiente antes de registrar otra.');
    const ticket = epoch, identity = scope(), reviewed = card.preview;
    if (!reviewed || reviewed.revision.revision_id !== revision) throw new Error('Abrí el contenido de la revisión antes de decidir.');
    const notes = await ask({ title: `${statusLabel(decision)} · revisión ${reviewed.revision.document.number}`,
      description: `${reviewed.email.name}. Esta decisión no selecciona ejecución, programa ni envía.`, label: 'Observaciones', confirmLabel: decision === 'approved' ? 'Aprobar esta revisión' : 'Registrar decisión' });
    if (notes === null || !current(ticket,identity)) return;
    pending = { path:`${base(email)}/revisions/${encodeURIComponent(revision)}/review`,
      payload:{ expected_version:reviewed.email.version,revision_hash:reviewed.revision.content_hash,decision,notes,idempotency_key:crypto.randomUUID() } };
    savePending();
    await submit(card,ticket,identity);
  }
  async function submit(card,ticket,identity) {
    if (!pending || busy || !current(ticket,identity)) return;
    const operation = pending;
    lock(true);
    try {
      const result = await api(operation.path,{method:'POST',body:JSON.stringify(operation.payload)});
      if (!current(ticket,identity)) return;
      pending = null;
      savePending();
      await preview(card,card.email,card.querySelector('select').value);
      const history = await api(`${base(card.email)}/reviews?limit=20`);
      if (!current(ticket,identity)) return;
      renderHistory(card,history.items);
      card.querySelector('[data-review-message]').textContent = `Decisión registrada: ${statusLabel(result.approval.decision)}. Ejecución sin seleccionar.`;
      if (onDecision) onDecision(result);
    } catch (error) {
      if (!current(ticket,identity)) return;
      if (error.status && error.status < 500) { pending = null; savePending(); }
      card.querySelector('[data-review-retry]').hidden = !pending;
      card.querySelector('[data-review-message]').textContent = pending
        ? 'No se confirmó la respuesta. Reintentá la misma decisión; conserva su clave.' : error.message;
      throw error;
    } finally {
      if (current(ticket,identity)) {
        lock(false);
        host.querySelectorAll('article').forEach(item => {
          if (item.preview && !item.preview.can_approve) item.querySelector('[data-review-decision="approved"]')?.setAttribute('disabled','');
        });
      }
    }
  }
  async function load(campaignId,rows) {
    reset(); campaign = campaignId;
    try { pending = JSON.parse(sessionStorage.getItem(pendingKey()) || 'null'); } catch (_) { pending = null; }
    const ticket = epoch, identity = scope();
    const emails = new Map();
    rows.filter(row => row.model_kind === 'domain_v1').forEach(row => {
      if (!emails.has(row.email_id)) emails.set(row.email_id,{name:row.email_name,revisions:new Map()});
      emails.get(row.email_id).revisions.set(row.revision_id,{id:row.revision_id,number:row.revision_number});
    });
    host.hidden = !emails.size;
    for (const [email,item] of emails) {
      const history = await api(`${base(email)}/reviews?limit=20`);
      if (!current(ticket,identity)) return;
      const card = document.createElement('article');
      card.className = 'detail-panel revision-review-card';
      card.email = email; card.revisions = [...item.revisions.values()].sort((a,b) => b.number-a.number);
      const approvedNumber = card.revisions.find(r => r.id === history.effective.revision_id)?.number;
      card.innerHTML = `<h2>${escapeHtml(item.name)}</h2><p data-effective-summary>${history.effective.approval ? `Aprobada/efectiva: revisión ${escapeHtml(approvedNumber || 'registrada')}${history.effective.usable ? '' : ' · uso bloqueado'}` : effectiveLabel(history.effective)}</p>
        <label>Revisión que querés revisar<select data-review-revision>${card.revisions.map(r => `<option value="${escapeHtml(r.id)}">Revisión ${escapeHtml(r.number)}</option>`).join('')}</select></label>
        <button class="button secondary" data-open-revision>Revisar contenido y hash</button><div data-review-preview></div>
        <details><summary>Historial de decisiones</summary><ul data-review-history></ul></details>`;
      renderHistory(card,history.items);
      host.append(card);
      card.querySelector('[data-open-revision]').addEventListener('click',() => preview(card,email,card.querySelector('select').value).catch(onError));
      card.querySelector('[data-review-revision]').addEventListener('change',() => { card.preview=null; card.querySelector('[data-review-preview]').replaceChildren(); });
    }
  }
  async function loadSingle(campaignId, email, revisionId, latestId, count) {
    reset(); campaign=campaignId;
    try { pending=JSON.parse(sessionStorage.getItem(pendingKey()) || 'null'); } catch (_) { pending=null; }
    const ticket=epoch, identity=scope();
    const card=document.createElement('article');card.className='detail-panel email-content';card.email=email;card.revisions=[];
    card.innerHTML=`<p data-effective-summary></p><label class="version-picker">Versión que estás viendo<select data-review-revision></select></label><div data-review-preview></div>
      <details class="version-history"><summary>Ver historial (${escapeHtml(count)})</summary><div data-version-list></div><button class="button quiet" data-more-versions type="button">Cargar versiones</button>
      <h3>Decisiones registradas</h3><ul data-review-history></ul><button class="button quiet" data-more-decisions type="button" hidden>Más decisiones</button></details>`;
    host.hidden=false;host.append(card);
    let versionOffset=0, decisionOffset=0, selected=revisionId || latestId, loadingVersions=false;
    const select=card.querySelector('[data-review-revision]');
    if(!current(ticket,identity))return;
    const add=revision=>{if(card.revisions.some(r=>r.id===revision.revision_id))return;const r={id:revision.revision_id,number:revision.number||revision.document.number};card.revisions.push(r);const opt=document.createElement('option');opt.value=r.id;opt.textContent=`Versión ${r.number}${r.id===latestId?' · Actual':''}`;select.append(opt);};

    const show=async()=>{await preview(card,email,select.value);if(!current(ticket,identity))return;card.querySelector('[data-version-list]').querySelectorAll('a').forEach(a=>a.setAttribute('aria-current',String(a.dataset.revision===select.value)));};
    select.addEventListener('change',()=>{clearSensitive();card.preview=null;show().catch(onError);});
    const moreVersions=async()=>{
      if(loadingVersions)return;loadingVersions=true;
      try{const result=await api(`${base(email)}/revisions?limit=25&offset=${versionOffset}`);if(!current(ticket,identity))return;
        result.items.forEach(r=>{add(r);const a=document.createElement('a');a.href=HooklightNavigation.href({kind:'revision',id:r.revision_id});a.dataset.revision=r.revision_id;a.textContent=`Versión ${r.number}${r.revision_id===latestId?' · Actual':''} · ${new Date(r.captured_at).toLocaleDateString('es-AR')}`;a.addEventListener('click',e=>{e.preventDefault();select.value=r.revision_id;clearSensitive();show().catch(onError);});card.querySelector('[data-version-list]').append(a);});versionOffset+=result.items.length;card.hasMoreVersions=result.has_more;card.querySelector('[data-more-versions]').hidden=!result.has_more;if(result.has_more&&!result.items.length)throw new Error('La lista de versiones está incompleta.');
      }finally{loadingVersions=false;}
    };
    const moreDecisions=async()=>{const result=await api(`${base(email)}/reviews?limit=25&offset=${decisionOffset}`);if(!current(ticket,identity))return;
      const target=card.querySelector('[data-review-history]');if(decisionOffset===0){renderHistory(card,result.items);}else{const fragment=document.createElement('div');fragment.innerHTML=result.items.map(r=>`<li>${escapeHtml(statusLabel(r.decision))} · ${escapeHtml(new Date(r.reviewed_at).toLocaleString('es-AR'))}</li>`).join('');target.append(...fragment.childNodes);}decisionOffset+=result.items.length;card.querySelector('[data-more-decisions]').hidden=!result.has_more;};
    card.querySelector('[data-more-versions]').onclick=()=>moreVersions().catch(onError);
    card.querySelector('[data-more-decisions]').onclick=()=>moreDecisions().catch(onError);
    card.querySelector('.version-history').addEventListener('toggle',()=>{if(card.querySelector('.version-history').open&&versionOffset===0)moreVersions().catch(onError);});
    // Summaries load eagerly for the main picker; bodies load only when viewed.
    do { await moreVersions();if(!current(ticket,identity))return; } while(card.hasMoreVersions);
    card.revisions.sort((a,b)=>a.number-b.number);
    latestId=card.revisions.at(-1)?.id||latestId;
    for(const r of card.revisions){const option=select.querySelector(`option[value="${r.id}"]`);option.textContent=`Versión ${r.number}${r.id===latestId?' · Actual':''}`;select.append(option);}
    selected=revisionId||latestId;select.value=selected;
    if(!select.value)throw new Error('La versión elegida no está disponible.');
    await show();await moreDecisions();
  }
  async function loadInbox(campaignId) {
    reset();campaign=campaignId;host.hidden=false;
    const ticket=epoch,identity=scope();let cursor=null,onlyPending=true;
    const renderPage=async()=>{
      const result=await api('/v1/operator/resources/emails?'+new URLSearchParams({scope:'organization',campaign_id:campaign,include_tests:true,include_archived:true,limit:20,...(onlyPending?{state:'pending'}:{}),...(cursor?{cursor}:{})}));
      if(!current(ticket,identity))return;
      const priority=e=>!e.metadata?.approval||e.metadata.approval.decision==='correction_requested'?0:1;
      host.innerHTML=`<div class="toolbar"><strong>${onlyPending?'Pendientes de revisión':'Todos los correos'}</strong><button data-inbox-filter class="button quiet" type="button">${onlyPending?'Ver todos':'Ver pendientes'}</button></div><div class="review-inbox">${[...result.items].sort((a,b)=>priority(a)-priority(b)).map(e=>`<a class="resource-row kind-email" href="${escapeHtml(HooklightNavigation.href(e))}"><span class="card-icon" aria-hidden="true">✉</span><div><h3>${escapeHtml(e.name)}</h3><p>${escapeHtml(e.metadata.revision_count)} ${e.metadata.revision_count===1?'versión':'versiones'} · ${escapeHtml(statusLabel(e.metadata.approval?.decision||'pending'))}</p></div><span aria-hidden="true">›</span></a>`).join('')||`<p>${onlyPending?'No hay correos pendientes de revisión.':'Esta campaña todavía no tiene correos.'}</p>`}</div>${result.next_cursor?'<button data-inbox-next class="button quiet" type="button">Más correos</button>':''}`;
      host.querySelector('[data-inbox-filter]').onclick=()=>{onlyPending=!onlyPending;cursor=null;renderPage().catch(onError);};
      const next=host.querySelector('[data-inbox-next]');if(next)next.onclick=()=>{cursor=result.next_cursor;renderPage().catch(onError);};
    };await renderPage();
  }
  return {load,loadSingle,loadInbox,reset,clearSensitive};
}
