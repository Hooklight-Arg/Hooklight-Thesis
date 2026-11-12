let livePreview = null;
let liveTests = [];
let liveBusy = false;

async function loadLiveTests() {
  const result = await api('/v1/operator/live-tests');
  liveTests = result.items;
  const select = document.querySelector('#live-campaign');
  const previous = select.value;
  select.innerHTML = liveTests.map(item => `<option value="${escapeHtml(item.campaign_id)}">${escapeHtml(HooklightNavigation.human({kind:'campaign',name:item.name}))} · ${escapeHtml(statusLabel(item.state))}</option>`).join('');
  if (liveTests.some(item => item.campaign_id === previous)) select.value = previous;
  if (state.user.role === 'analyst' && liveTests.length) {
    document.querySelector('#monitoring-campaign-id').value = liveTests[0].campaign_id;
    await loadMonitoring(liveTests[0].campaign_id);
  }
}

async function selectedLiveCampaign() {
  const id = document.querySelector('#live-campaign').value;
  const selected = liveTests.find(item => item.campaign_id === id);
  if (!selected) throw new Error('Seleccioná una prueba nueva.');
  if (selected.organization_id !== state.user.organization_id) {
    navigation.open({kind:'campaign',id},'live');
    // The canonical route resolves ownership and switches the backend token.
    // Stop this action before it can reuse the previous Organization.
    throw new DOMException('Resolviendo el contexto de la prueba', 'AbortError');
  }
  return id;
}

function clearLiveReview() {
  livePreview = null;
  document.querySelector('#live-approve').disabled = true;
  document.querySelector('#live-client').disabled = true;
  document.querySelector('#live-send-button').disabled = true;
  document.querySelector('#live-send-confirmation').value = '';
}

async function reviewLiveTest() {
  clearLiveReview();
  const id = await selectedLiveCampaign();
  const preview = await api(`/v1/operator/live-tests/${encodeURIComponent(id)}/preview`);
  livePreview = preview;
  document.querySelector('#monitoring-campaign-id').value = id;
  const c = preview.content;
  const target = document.querySelector('#live-review');
  target.innerHTML = `<h2>${escapeHtml(HooklightNavigation.human({kind:'campaign',name:preview.campaign_name}))}</h2><p><strong>Destinatario único:</strong> ${escapeHtml(c.recipient)}</p><p><strong>Remitente efectivo:</strong> ${escapeHtml(c.sender_name)} &lt;${escapeHtml(c.sender_email)}&gt;</p><p><strong>Asunto:</strong> ${escapeHtml(c.subject)}</p><p><strong>Origen:</strong> ${escapeHtml(c.generation_mode)} · ${escapeHtml(c.provider || 'fallback')} · ${escapeHtml(c.model || 'sin modelo')}</p><p><strong>Transporte previsto: MAILGUN REAL</strong> · modo actual ${escapeHtml(preview.runtime_mode)} · ${escapeHtml(preview.state)}</p><p><strong>URL pública:</strong> ${escapeHtml(preview.tracking_base_url || 'Pendiente de túnel; los marcadores del borrador no son enlaces enviables')}</p><p>Previsualización aislada: no carga el píxel ni registra clics.</p><iframe sandbox title="Correo exacto de la prueba, vista sin tracking" style="width:100%;height:420px;border:1px solid #d6dce5"></iframe><details><summary>Ver HTML y CTA del mensaje</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details>`;
  target.querySelector('iframe').srcdoc = safePreviewDocument(preview.html_preview);
  target.querySelector('pre').textContent = preview.html_preview;
  document.querySelector('#live-blockers').textContent = preview.blocking_reasons.join(' · ') || 'Requisitos completos. El envío requiere tu confirmación escrita.';
  document.querySelector('#live-approve').disabled = preview.state !== 'draft' || c.generation_mode !== 'ai_provider';
  document.querySelector('#live-client').disabled = false;
  document.querySelector('#live-send-button').disabled = !preview.send_enabled;
}

async function runLive(action) {
  if (liveBusy) return;
  liveBusy = true;
  try { await action(); } catch (error) { handleError(error); }
  finally { liveBusy = false; }
}

document.querySelector('#live-create').addEventListener('submit', event => {
  event.preventDefault();
  runLive(async () => {
    const result = await api('/v1/operator/live-tests', { method:'POST', body:JSON.stringify({recipient_email:document.querySelector('#live-new-recipient').value.trim(),confirmation:'PREPARAR SIN ENVIAR'}) });
    await loadLiveTests();
    document.querySelector('#live-campaign').value = result.campaign_id;
    await selectedLiveCampaign();
    showMessage('Prueba nueva creada sin enviar. Generá el borrador con Groq.', true);
  });
});
document.querySelector('#live-refresh').addEventListener('click', () => runLive(loadLiveTests));
document.querySelector('#live-campaign').addEventListener('change', () => { clearLiveReview(); document.querySelector('#live-review').textContent = 'Pulsá Revisar correo para esta campaña.';const id=document.querySelector('#live-campaign').value;if(id)navigation.open({kind:'campaign',id},'live'); });
document.querySelector('#live-load').addEventListener('click', () => runLive(reviewLiveTest));
document.querySelector('#live-generate').addEventListener('click', () => runLive(async () => {
  const id = await selectedLiveCampaign();
  showMessage('Generando mediante n8n y Groq. Todavía no se envía ningún correo.');
  const result = await api(`/v1/operator/live-tests/${encodeURIComponent(id)}/generate`, {method:'POST'});
  await reviewLiveTest();
  const context = result.catalog_brand_context ? ` Contexto del catálogo: ${result.catalog_brand_context}.` : '';
  const groqUsed = result.generation_modes_used?.includes('ai_provider');
  const status = groqUsed ? 'Contenido generado con Groq.' : 'Groq no produjo un borrador válido; se usó el respaldo local. No se puede aprobar esta prueba Live hasta regenerarla con Groq.';
  showMessage(`${status}${context} Revisá origen y mensaje antes de aprobar.`, groqUsed);
}));
document.querySelector('#live-approve').addEventListener('click', () => runLive(async () => {
  if (!livePreview) return;
  await api(`/v1/operator/live-tests/${encodeURIComponent(livePreview.campaign_id)}/approve`, {method:'POST',body:JSON.stringify({content_hash:livePreview.content_hash,confirmation:'APROBAR CONTENIDO'})});
  await reviewLiveTest();
  showMessage('Contenido aprobado. No se envió correo.', true);
}));
document.querySelector('#live-send').addEventListener('submit', event => {
  event.preventDefault();
  runLive(async () => {
    if (!livePreview?.send_enabled) throw new Error('El envío real está bloqueado.');
    const confirmation = document.querySelector('#live-send-confirmation').value;
    if (confirmation !== `ENVIAR 1 CORREO REAL A ${livePreview.content.recipient}`) throw new Error('La confirmación debe coincidir exactamente con el destinatario mostrado.');
    document.querySelector('#live-send-button').disabled = true;
    const id = livePreview.campaign_id;
    const hash = livePreview.preview_hash;
    livePreview = null;
    try {
      const result = await api(`/v1/operator/live-tests/${encodeURIComponent(id)}/send`, {method:'POST',body:JSON.stringify({preview_hash:hash,confirmation})});
      showMessage(result.delivery === 'sent' ? 'Mailgun aceptó el correo. La entrega al servidor destinatario se confirma por webhook en Monitoreo.' : 'Resultado pendiente o bloqueado. Revisá la evidencia; no reintentes.');
    } finally { document.querySelector('#live-blockers').textContent = 'Solicitud realizada. Consultá Monitoreo; no repitas la acción.'; }
  });
});
document.querySelector('#live-client').addEventListener('click', () => runLive(async () => {
  const id = await selectedLiveCampaign();
  const result = await api(`/v1/operator/live-tests/${encodeURIComponent(id)}/client-session`, {method:'POST'});
  setToken(result.access_token);
  clearLiveReview();
  history.replaceState({},'',`#/campaigns/${encodeURIComponent(id)}?tab=monitoring`);
  await loadSession();
  showMessage('Sesión del cliente ficticio: solo resultados e informe de su organización. Para volver a Admin, salí e ingresá con tu cuenta.', true);
}));
