const state = { token: sessionStorage.getItem("hooklight_operator_token") || "", user: null, overview: null, drafts: [], auth: null };

const authView = document.querySelector("#auth-view");
const appView = document.querySelector("#app-view");
const authMessage = document.querySelector("#auth-message");
const globalMessage = document.querySelector("#global-message");
const actionDialog = document.querySelector("#action-dialog");
let resolveActionDialog = null;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
}

function formatDate(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? escapeHtml(value) : parsed.toLocaleString("es-AR", { dateStyle: "short", timeStyle: "short" });
}

function statusLabel(value) {
  const labels = {
    pending: "Pendiente", approved: "Aprobado", correction_requested: "Requiere corrección",
    rejected: "Rechazado", draft: "Borrador", scheduled: "Agendada", running: "Activa",
    completed: "Cerrada", cancelled: "Cancelada", authorized: "Autorizada", revoked: "Revocada",
    planned: "Planificada", claimed: "Reservada", sent: "Entregada", open: "Apertura",
    click: "Clic", failed: "Fallida", bounce: "Rebote",
  };
  return labels[value] || value || "—";
}

function showMessage(message, success = false) {
  globalMessage.textContent = message || "";
  globalMessage.classList.toggle("success", success);
}

function requestOperatorInput({ title, description = "", label = "Observaciones", required = false, minLength = 0, confirmLabel = "Confirmar" }) {
  document.querySelector("#action-title").textContent = title;
  document.querySelector("#action-description").textContent = description;
  document.querySelector("#action-label").textContent = label;
  document.querySelector("#confirm-action").textContent = confirmLabel;
  const input = document.querySelector("#action-input");
  input.value = "";
  input.required = required;
  input.minLength = minLength;
  actionDialog.showModal();
  input.focus();
  return new Promise((resolve) => { resolveActionDialog = resolve; });
}

function closeActionDialog(value) {
  if (resolveActionDialog) resolveActionDialog(value);
  resolveActionDialog = null;
  actionDialog.close();
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    endSession();
    throw new Error("La sesión venció. Volvé a ingresar.");
  }
  if (!response.ok) {
    let message = `No se pudo completar la acción (${response.status}).`;
    try { message = (await response.json()).detail || message; } catch (_) { /* respuesta sin JSON */ }
    throw new Error(message);
  }
  const contentType = response.headers.get("content-type") || "";
  return contentType.includes("application/json") ? response.json() : response;
}

async function sha256Base64Url(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomBase64Url(length = 48) {
  const bytes = crypto.getRandomValues(new Uint8Array(length));
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function beginLogin() {
  authMessage.textContent = "";
  try {
    const config = await fetch("/v1/auth/config").then(async (response) => {
      if (!response.ok) throw new Error("El inicio de sesión todavía no está configurado en LOCAL.");
      return response.json();
    });
    if (!config.operator_redirect_uri) throw new Error("Falta configurar el retorno del panel interno.");
    const verifier = randomBase64Url(64);
    const oauthState = randomBase64Url(32);
    sessionStorage.setItem("hooklight_oidc_verifier", verifier);
    sessionStorage.setItem("hooklight_oidc_state", oauthState);
    const url = new URL(config.authorization_endpoint);
    url.search = new URLSearchParams({
      response_type: "code", client_id: config.client_id, redirect_uri: config.operator_redirect_uri,
      scope: config.scope, state: oauthState, code_challenge: await sha256Base64Url(verifier),
      code_challenge_method: "S256",
    }).toString();
    location.assign(url.toString());
  } catch (error) { authMessage.textContent = error.message; }
}

async function loadAuthCapabilities() {
  const response = await fetch("/v1/auth/capabilities");
  if (!response.ok) throw new Error("No se pudo consultar la configuración de acceso.");
  state.auth = await response.json();
  document.querySelector("#local-login-form").hidden = !state.auth.local_login_enabled;
  document.querySelector("#login-button").hidden = !state.auth.oidc_enabled;
  document.querySelector("#technical-login-panel").hidden = !state.auth.technical_token_enabled;
  if (!state.auth.local_login_enabled && !state.auth.oidc_enabled) {
    authMessage.textContent = "No hay un método de inicio de sesión configurado.";
  }
}

async function localLogin(event) {
  event.preventDefault();
  authMessage.textContent = "";
  const email = document.querySelector("#local-email").value.trim();
  const passwordInput = document.querySelector("#local-password");
  try {
    const response = await fetch("/v1/auth/local-login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password: passwordInput.value }),
    });
    passwordInput.value = "";
    if (!response.ok) throw new Error((await response.json()).detail || "No se pudo iniciar sesión.");
    const body = await response.json();
    setToken(body.access_token);
    await loadSession();
  } catch (error) {
    passwordInput.value = "";
    authMessage.textContent = error.message;
  }
}

async function completeLoginFromCallback() {
  const params = new URLSearchParams(location.search);
  const code = params.get("code");
  if (!code) return false;
  const receivedState = params.get("state");
  const expectedState = sessionStorage.getItem("hooklight_oidc_state");
  const verifier = sessionStorage.getItem("hooklight_oidc_verifier");
  if (!receivedState || receivedState !== expectedState || !verifier) throw new Error("El retorno de identidad no es válido.");
  const config = await fetch("/v1/auth/config").then((response) => response.json());
  const result = await fetch("/v1/auth/exchange", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, code_verifier: verifier, redirect_uri: config.operator_redirect_uri }),
  });
  if (!result.ok) throw new Error((await result.json()).detail || "No se pudo abrir la sesión interna.");
  const body = await result.json();
  setToken(body.access_token);
  history.replaceState({}, document.title, "/operator/");
  sessionStorage.removeItem("hooklight_oidc_state");
  sessionStorage.removeItem("hooklight_oidc_verifier");
  return true;
}

function setToken(token) {
  state.token = token.trim();
  sessionStorage.setItem("hooklight_operator_token", state.token);
}

function endSession() {
  state.token = "";
  state.user = null;
  sessionStorage.removeItem("hooklight_operator_token");
  appView.hidden = true;
  authView.hidden = false;
}

async function loadSession() {
  state.user = await api("/v1/auth/me");
  if (!["platform_admin", "campaign_manager", "approver", "analyst"].includes(state.user.role)) throw new Error("La cuenta no tiene acceso al panel operativo.");
  document.querySelector("#operator-identity").textContent = `${state.user.email} · ${state.user.role}`;
  await loadOrganizations();
  authView.hidden = true;
  appView.hidden = false;
  await loadOverview();
}

async function loadOrganizations() {
  const result = await api("/v1/auth/organizations");
  const select = document.querySelector("#organization-select");
  select.innerHTML = result.organizations.map((item) => `<option value="${escapeHtml(item.organization_id)}" ${item.organization_id === result.selected_organization_id ? "selected" : ""}>${escapeHtml(item.organization_name)}</option>`).join("");
}

async function switchOrganization(organizationId) {
  const result = await api("/v1/auth/organization", { method: "POST", body: JSON.stringify({ organization_id: organizationId }) });
  setToken(result.access_token);
  state.user = result.user;
  document.querySelector("#operator-identity").textContent = `${state.user.email} · ${state.user.role}`;
  showMessage(`Contexto cambiado a ${state.user.organization_name}.`, true);
  await loadOverview();
}

async function loadOverview() {
  const result = await api("/v1/operator/overview");
  state.overview = result;
  const metrics = [
    [result.counts.pending_intakes, "Solicitudes pendientes"], [result.counts.pending_systems, "Sistemas por revisar"],
    [result.counts.pending_drafts, "Borradores pendientes"], [result.counts.open_campaigns, "Campañas abiertas"],
    [result.counts.individual_count, "Personas autorizadas"], [result.counts.shared_count, "Casillas compartidas"],
  ];
  document.querySelector("#overview-cards").innerHTML = metrics.map(([value, label]) => `<article class="metric-card"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></article>`).join("");
  document.querySelector("#guard-status").textContent = result.guard.campaign_active
    ? "Guard está bloqueado porque Simulator tiene una campaña activa."
    : result.guard.analysis_enabled ? "Guard está habilitado para esta organización." : "Guard está deshabilitado para esta organización.";
}

function activateSection(name) {
  showMessage("");
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.section === name));
  document.querySelectorAll(".panel-section").forEach((section) => section.classList.toggle("active", section.id === `section-${name}`));
  document.querySelector("#sidebar").classList.remove("open");
  document.querySelector("#menu-button").setAttribute("aria-expanded", "false");
  if (name === "intakes") loadIntakes().catch(handleError);
  if (name === "academy") loadAcademy().catch(handleError);
  if (name === "guard") loadGuard().catch(handleError);
  if (name === "audit") loadAudit().catch(handleError);
}

async function loadGuard() {
  const status = await api("/v1/guard/status");
  const dot = document.querySelector("#guard-status-dot");
  dot.className = `status-dot ${status.available ? "available" : "blocked"}`;
  document.querySelector("#guard-status-title").textContent = status.available ? "Guard disponible" : (status.campaign_active ? "Bloqueado por Simulator" : "Guard deshabilitado");
  document.querySelector("#guard-status").textContent = status.available
    ? "La extensión puede analizar únicamente el correo que la persona elija."
    : status.blocked_reason;
  const mayManage = ["platform_admin", "campaign_manager"].includes(state.user.role);
  document.querySelector('[data-action="enable-guard"]').disabled = !mayManage || status.available || status.campaign_active;
  document.querySelector('[data-action="disable-guard"]').disabled = !mayManage || !status.permission_enabled;
  document.querySelector("#guard-control-help").textContent = status.campaign_active
    ? "Primero debe finalizar o desactivarse la campaña de Simulator."
    : "Cada cambio queda registrado en la auditoría de la organización.";
}

async function updateGuardAuthorization(enabled) {
  const reason = await requestOperatorInput({
    title: enabled ? "Habilitar Guard" : "Deshabilitar Guard",
    label: "Motivo de la autorización",
    required: true,
    minLength: 5,
    confirmLabel: enabled ? "Habilitar" : "Deshabilitar",
  });
  if (reason === null) return;
  const result = await api("/v1/operator/guard/authorization", {
    method: "POST",
    body: JSON.stringify({ enabled, confirmation: enabled ? "HABILITAR" : "DESHABILITAR", reason }),
  });
  showMessage(result.message, true);
  await Promise.all([loadGuard(), loadOverview()]);
}

async function loadAcademy() {
  const result = await api("/v1/academy/organization/overview");
  const metrics = [
    [result.active_learners, "Participantes activos"],
    [result.completion_percent + "%", "Ejercicios completados"],
    [result.simulator_click_rate_percent + "%", "Interacción agregada Simulator"],
    [(result.verify_risk_counts.Alto || 0) + (result.verify_risk_counts.Critico || 0), "Análisis Verify de riesgo alto"],
  ];
  document.querySelector("#academy-metrics").innerHTML = metrics.map(([value, label]) => `<article class="metric-card"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></article>`).join("");
  const recommendations = document.querySelector("#academy-recommendations");
  recommendations.className = "academy-recommendations";
  recommendations.innerHTML = result.recommendations.map((item) => `<article class="academy-recommendation"><strong>${escapeHtml(item.lesson_slug.replaceAll("-", " "))}</strong><span>${escapeHtml(item.source)} · ${escapeHtml(item.reason)}</span></article>`).join("");
  const topics = document.querySelector("#academy-topic-metrics");
  if (!result.lesson_metrics.length) {
    topics.className = "empty-state";
    topics.textContent = "Todavía no hay progreso registrado.";
    return;
  }
  topics.className = "";
  topics.innerHTML = result.lesson_metrics.map((item) => `<div class="academy-topic-row"><span>${escapeHtml(item.lesson_slug.replaceAll("-", " "))}</span><strong>${escapeHtml(item.completed_exercises)} / ${escapeHtml(item.attempted_exercises)}</strong></div>`).join("");
}

async function loadIntakes() {
  const result = await api("/v1/operator/intakes");
  const list = document.querySelector("#intake-list");
  if (!result.items.length) { list.innerHTML = '<div class="empty-state">No hay solicitudes para esta organización.</div>'; return; }
  list.innerHTML = result.items.map((item) => `<button class="list-item" data-intake-id="${escapeHtml(item.id)}"><strong>${escapeHtml(item.campaign_id || "Solicitud institucional")}</strong><span>${statusLabel(item.operator_review_status)} · ${escapeHtml(item.individual_count)} persona(s) · ${escapeHtml(item.shared_mailbox_count)} casilla(s)</span><span>${formatDate(item.created_at)}</span></button>`).join("");
}

async function loadIntakeDetail(id, revealIndividuals = false, reason = "") {
  const [detail, recipientData] = await Promise.all([
    api(`/v1/operator/intakes/${encodeURIComponent(id)}`),
    api(`/v1/operator/intakes/${encodeURIComponent(id)}/recipients?include_individual_detail=${revealIndividuals}${reason ? `&reason=${encodeURIComponent(reason)}` : ""}`),
  ]);
  const intake = detail.intake;
  const systems = detail.systems.map((system) => `<article class="detail-field"><small>Sistema autorizado</small><strong>${escapeHtml(system.submitted_name)}</strong><span class="status ${escapeHtml(system.approval_status)}">${statusLabel(system.approval_status)}</span><p>${escapeHtml(system.declared_usage || "Sin uso declarado")}</p><div><button class="button approve" data-system-id="${escapeHtml(system.id)}" data-system-action="approved">Aprobar</button> <button class="button secondary" data-system-id="${escapeHtml(system.id)}" data-system-action="correction_requested">Corregir</button> <button class="button danger" data-system-id="${escapeHtml(system.id)}" data-system-action="rejected">Rechazar</button></div></article>`).join("");
  const recipients = recipientData.recipients.map((recipient) => `<tr><td>${recipient.recipient_type === "shared_mailbox" ? "Casilla compartida" : "Persona"}</td><td>${escapeHtml(recipient.shared_mailbox_label || recipient.name)}</td><td>${escapeHtml(recipient.email || "Oculto por defecto")}</td><td>${escapeHtml(recipient.shared_mailbox_usage_scope || recipient.area || "—")}</td></tr>`).join("");
  document.querySelector("#intake-detail").innerHTML = `<div class="section-heading"><div><p class="eyebrow">SOLICITUD</p><h2>${escapeHtml(intake.campaign_id || intake.id)}</h2></div><span class="status ${escapeHtml(intake.operator_review_status)}">${statusLabel(intake.operator_review_status)}</span></div><div class="detail-grid"><div class="detail-field"><small>Representante</small><strong>${escapeHtml(intake.contact_name)}</strong><span>${escapeHtml(intake.contact_role)}</span></div><div class="detail-field"><small>Período autorizado</small><strong>${formatDate(intake.allowed_start_date)}</strong><span>hasta ${formatDate(intake.allowed_end_date)}</span></div></div><div><button class="button approve" data-intake-review="approved" data-intake-id="${escapeHtml(id)}">Aprobar solicitud</button> <button class="button secondary" data-intake-review="correction_requested" data-intake-id="${escapeHtml(id)}">Pedir corrección</button> <button class="button danger" data-intake-review="rejected" data-intake-id="${escapeHtml(id)}">Rechazar</button></div><h3>Destinatarios</h3>${!revealIndividuals && intake.individual_detail_allowed ? `<button class="button quiet" data-reveal-recipients="${escapeHtml(id)}">Ver detalle individual con motivo</button>` : ""}<div class="table-wrap"><table><thead><tr><th>Tipo</th><th>Referencia</th><th>Dirección</th><th>Área o proceso</th></tr></thead><tbody>${recipients}</tbody></table></div><h3>Marcas y sistemas</h3><div class="card-list">${systems || '<div class="empty-state">No hay sistemas asociados.</div>'}</div>`;
}

async function reviewIntakeAction(id, action) {
  const notes = await requestOperatorInput({ title: "Confirmar decisión sobre la solicitud", label: "Observaciones (opcional)" });
  if (notes === null) return;
  await api(`/v1/operator/intakes/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify({ action, notes }) });
  showMessage("La decisión sobre la solicitud quedó registrada.", true);
  await loadIntakeDetail(id);
  await loadIntakes();
}

async function reviewSystemAction(id, action) {
  const notes = await requestOperatorInput({ title: "Confirmar decisión sobre el sistema", label: "Observaciones (opcional)" });
  if (notes === null) return;
  await api(`/v1/operator/systems/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify({ action, notes }) });
  showMessage("La decisión sobre el sistema quedó auditada.", true);
}

async function loadDrafts(campaignId) {
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts`);
  state.drafts = result.items;
  const list = document.querySelector("#draft-list");
  if (!state.drafts.length) { list.className = "card-list empty-state"; list.textContent = "Todavía no hay borradores para esta campaña."; return; }
  list.className = "card-list";
  list.innerHTML = state.drafts.map((draft) => `<article class="draft-card" data-draft-card="${escapeHtml(draft.id)}"><div class="draft-head"><input class="draft-check" type="checkbox" value="${escapeHtml(draft.id)}"><div><h3>Variante ${escapeHtml(draft.variant_number)} · ${escapeHtml(draft.subject)}</h3><p>${escapeHtml(draft.recipient_type === "shared_mailbox" ? `Casilla: ${draft.recipient_label}` : `Área: ${draft.recipient_label || "sin informar"}`)}</p><span class="status ${escapeHtml(draft.approval_status)}">${statusLabel(draft.approval_status)}</span></div><button class="button quiet" data-toggle-draft="${escapeHtml(draft.id)}">Revisar</button></div><div class="draft-body"><p><strong>Remitente:</strong> ${escapeHtml(draft.sender_name)} &lt;${escapeHtml(draft.sender_email)}&gt;</p><p><strong>Escenario:</strong> ${escapeHtml(draft.scenario)}</p><iframe sandbox title="Previsualización segura del borrador"></iframe><p><button class="button secondary" data-edit-draft="${escapeHtml(draft.id)}">Corregir contenido</button></p></div></article>`).join("");
}

async function generateDrafts() {
  const campaignId = document.querySelector("#draft-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts/generate`, { method: "POST" });
  showMessage(`${result.persisted} borradores guardados en modo LOCAL seguro.`, true);
  await loadDrafts(campaignId);
}

function openDraftEditor(id) {
  const draft = state.drafts.find((item) => item.id === id);
  if (!draft) return;
  document.querySelector("#edit-draft-id").value = draft.id;
  document.querySelector("#edit-subject").value = draft.subject;
  document.querySelector("#edit-sender-name").value = draft.sender_name;
  document.querySelector("#edit-sender-email").value = draft.sender_email;
  document.querySelector("#edit-html-body").value = draft.html_body;
  document.querySelector("#edit-landing-html").value = draft.landing_html;
  document.querySelector("#edit-notes").value = "";
  document.querySelector("#draft-dialog").showModal();
}

async function saveDraft(event) {
  event.preventDefault();
  const id = document.querySelector("#edit-draft-id").value;
  const payload = {
    subject: document.querySelector("#edit-subject").value,
    sender_name: document.querySelector("#edit-sender-name").value,
    sender_email: document.querySelector("#edit-sender-email").value,
    html_body: document.querySelector("#edit-html-body").value,
    landing_html: document.querySelector("#edit-landing-html").value,
    notes: document.querySelector("#edit-notes").value || null,
  };
  await api(`/v1/operator/drafts/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(payload) });
  document.querySelector("#draft-dialog").close();
  await loadDrafts(document.querySelector("#draft-campaign-id").value.trim());
  showMessage("El borrador fue corregido y volvió a revisión.", true);
}

async function reviewDraftBatch(action) {
  const ids = [...document.querySelectorAll(".draft-check:checked")].map((input) => input.value);
  if (!ids.length) throw new Error("Seleccioná al menos un borrador.");
  const notes = await requestOperatorInput({ title: "Confirmar decisión por lote", label: "Observaciones (opcional)" });
  if (notes === null) return;
  const campaignId = document.querySelector("#draft-campaign-id").value.trim();
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts/review`, { method: "POST", body: JSON.stringify({ draft_ids: ids, action, notes }) });
  showMessage(`${result.changed} borradores actualizados.${result.campaign_ready ? " La campaña quedó lista para agendar." : ""}`, true);
  await loadDrafts(campaignId);
}

async function scheduleAction(action) {
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  const payload = { emails_per_participant: Number(document.querySelector("#emails-per-participant").value), randomization_seed: "hooklight-operator-v1" };
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/schedule/${action}`, { method: "POST", body: JSON.stringify(payload) });
  const rows = result.deliveries.slice(0, 100).map((delivery) => `<tr><td>${delivery.recipient_type === "shared_mailbox" ? escapeHtml(delivery.recipient_label) : "Persona autorizada"}</td><td>${escapeHtml(delivery.sequence_number)}</td><td>${formatDate(delivery.scheduled_at)}</td><td>${statusLabel(delivery.status)}</td></tr>`).join("");
  document.querySelector("#schedule-summary").className = "detail-panel";
  document.querySelector("#schedule-summary").innerHTML = `<h2>${action === "confirm" ? "Agenda confirmada y desactivada" : "Previsualización"}</h2><p><strong>${escapeHtml(result.scheduled_email_count)}</strong> entregas · cierre ${formatDate(result.results_close_at)}</p>${result.warnings.map((warning) => `<p class="message">${escapeHtml(warning.message)}</p>`).join("")}<div class="table-wrap"><table><thead><tr><th>Destinatario</th><th>Secuencia</th><th>Horario</th><th>Estado</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  showMessage(action === "confirm" ? "La agenda se guardó con ejecución desactivada." : "Previsualización calculada sin guardar ni enviar.", true);
}

async function activateCampaign() {
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const notes = await requestOperatorInput({
    title: "Activación humana explícita",
    description: "Esta acción autoriza la campaña para su ventana programada. Confirmar la agenda no realiza esta activación.",
    label: "Motivo o referencia de aprobación (opcional)",
    confirmLabel: "Autorizar campaña",
  });
  if (notes === null) return;
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/activate`, { method: "POST", body: JSON.stringify({ confirmation: "ACTIVAR", notes }) });
  showMessage(`Activación registrada. Estado: ${statusLabel(result.status)}.`, true);
}

async function deactivateCampaign() {
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const reason = await requestOperatorInput({ title: "Desactivar campaña", label: "Motivo", required: true, minLength: 5, confirmLabel: "Desactivar" });
  if (reason === null) return;
  await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/deactivate`, { method: "POST", body: JSON.stringify({ reason }) });
  showMessage("La campaña quedó desactivada y no puede reclamar nuevas entregas.", true);
}

async function loadMonitoring(campaignId) {
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/monitoring`);
  const eventCards = ["sent", "open", "click", "bounce"].map((type) => {
    const item = result.events.find((event) => event.event_type === type) || { events: 0, recipients: 0 };
    return `<article class="metric-card"><strong>${escapeHtml(item.events)}</strong><span>${statusLabel(type)} · ${escapeHtml(item.recipients)} destinatario(s)</span></article>`;
  }).join("");
  const metricRows = result.recipient_metrics.map((item) => `<tr><td>${item.recipient_type === "shared_mailbox" ? "Casilla" : "Personas"}</td><td>${escapeHtml(item.reporting_group)}</td><td>${escapeHtml(item.sent_recipients)}</td><td>${escapeHtml(item.open_recipients)}</td><td>${escapeHtml(item.click_recipients)}</td><td>${escapeHtml(item.bounced_recipients)}</td></tr>`).join("");
  document.querySelector("#monitoring-content").className = "";
  document.querySelector("#monitoring-content").innerHTML = `<div class="detail-panel"><h2>${escapeHtml(result.campaign.name)}</h2><p>${statusLabel(result.campaign.status)} · tracking ${statusLabel(result.campaign.tracking_status)} · cierre ${formatDate(result.campaign.results_close_at)}</p></div><div class="metric-grid">${eventCards}</div><div class="table-wrap"><table><thead><tr><th>Tipo</th><th>Área o proceso</th><th>Entregados</th><th>Aperturas</th><th>Clics</th><th>Rebotes</th></tr></thead><tbody>${metricRows}</tbody></table></div>`;
}

async function downloadReport() {
  const campaignId = document.querySelector("#monitoring-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const response = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/report.pdf`);
  const blob = await response.blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `hooklight-informe-final-${campaignId}.pdf`;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function loadAudit() {
  const result = await api("/v1/operator/audit");
  const target = document.querySelector("#audit-list");
  if (!result.items.length) { target.className = "table-wrap empty-state"; target.textContent = "Todavía no hay acciones registradas."; return; }
  target.className = "table-wrap";
  target.innerHTML = `<table><thead><tr><th>Fecha</th><th>Operador</th><th>Acción</th><th>Recurso</th></tr></thead><tbody>${result.items.map((item) => `<tr><td>${formatDate(item.occurred_at)}</td><td>${escapeHtml(item.actor_email)}<br><small>${escapeHtml(item.actor_role)}</small></td><td>${escapeHtml(item.action)}</td><td>${escapeHtml(item.resource_type)} · ${escapeHtml(item.resource_id || "—")}</td></tr>`).join("")}</tbody></table>`;
}

function handleError(error) { showMessage(error.message || "Ocurrió un error inesperado."); }

document.querySelector("#login-button").addEventListener("click", beginLogin);
document.querySelector("#local-login-form").addEventListener("submit", localLogin);
document.querySelector("#action-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = document.querySelector("#action-input");
  if (!input.reportValidity()) return;
  closeActionDialog(input.value.trim());
});
document.querySelector("#cancel-action").addEventListener("click", () => closeActionDialog(null));
actionDialog.addEventListener("cancel", (event) => { event.preventDefault(); closeActionDialog(null); });
document.querySelector("#technical-login").addEventListener("click", async () => {
  const token = document.querySelector("#technical-token").value.trim();
  if (!token) { authMessage.textContent = "Ingresá un token temporal."; return; }
  setToken(token);
  try { await loadSession(); } catch (error) { endSession(); authMessage.textContent = error.message; }
});
document.querySelector("#logout-button").addEventListener("click", endSession);
document.querySelector("#organization-select").addEventListener("change", (event) => switchOrganization(event.target.value).catch(handleError));
document.querySelector("#menu-button").addEventListener("click", (event) => { const open = document.querySelector("#sidebar").classList.toggle("open"); event.currentTarget.setAttribute("aria-expanded", String(open)); });
document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => activateSection(button.dataset.section)));
document.addEventListener("click", (event) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "refresh-overview") loadOverview().catch(handleError);
  if (action === "load-intakes") loadIntakes().catch(handleError);
  if (action === "load-academy") loadAcademy().catch(handleError);
  if (action === "load-guard") loadGuard().catch(handleError);
  if (action === "enable-guard") updateGuardAuthorization(true).catch(handleError);
  if (action === "disable-guard") updateGuardAuthorization(false).catch(handleError);
  if (action === "load-audit") loadAudit().catch(handleError);
  const intakeButton = event.target.closest("[data-intake-id]:not([data-intake-review])");
  if (intakeButton) loadIntakeDetail(intakeButton.dataset.intakeId).catch(handleError);
  const intakeReview = event.target.closest("[data-intake-review]");
  if (intakeReview) reviewIntakeAction(intakeReview.dataset.intakeId, intakeReview.dataset.intakeReview).catch(handleError);
  const systemReview = event.target.closest("[data-system-action]");
  if (systemReview) reviewSystemAction(systemReview.dataset.systemId, systemReview.dataset.systemAction).catch(handleError);
  const reveal = event.target.closest("[data-reveal-recipients]");
  if (reveal) requestOperatorInput({ title: "Consultar detalle individual", label: "Motivo concreto", required: true, minLength: 5, confirmLabel: "Consultar" }).then((reason) => { if (reason !== null) return loadIntakeDetail(reveal.dataset.revealRecipients, true, reason); }).catch(handleError);
  const toggle = event.target.closest("[data-toggle-draft]");
  if (toggle) { const card = document.querySelector(`[data-draft-card="${CSS.escape(toggle.dataset.toggleDraft)}"]`); card.classList.toggle("open"); const draft = state.drafts.find((item) => item.id === toggle.dataset.toggleDraft); const frame = card.querySelector("iframe"); if (frame && !frame.srcdoc) frame.srcdoc = draft.html_body; }
  const edit = event.target.closest("[data-edit-draft]");
  if (edit) openDraftEditor(edit.dataset.editDraft);
  const batch = event.target.closest("[data-draft-action]");
  if (batch) reviewDraftBatch(batch.dataset.draftAction).catch(handleError);
});
document.querySelector("#draft-search").addEventListener("submit", (event) => { event.preventDefault(); loadDrafts(document.querySelector("#draft-campaign-id").value.trim()).catch(handleError); });
document.querySelector("#generate-drafts").addEventListener("click", () => generateDrafts().catch(handleError));
document.querySelector("#select-all-drafts").addEventListener("change", (event) => document.querySelectorAll(".draft-check").forEach((input) => { input.checked = event.target.checked; }));
document.querySelector("#draft-editor").addEventListener("submit", saveDraft);
document.querySelector("#cancel-draft").addEventListener("click", () => document.querySelector("#draft-dialog").close());
document.querySelector("#schedule-form").addEventListener("submit", (event) => { event.preventDefault(); scheduleAction(event.submitter.dataset.scheduleAction).catch(handleError); });
document.querySelector("#activate-campaign").addEventListener("click", () => activateCampaign().catch(handleError));
document.querySelector("#deactivate-campaign").addEventListener("click", () => deactivateCampaign().catch(handleError));
document.querySelector("#monitoring-form").addEventListener("submit", (event) => { event.preventDefault(); loadMonitoring(document.querySelector("#monitoring-campaign-id").value.trim()).catch(handleError); });
document.querySelector("#download-report").addEventListener("click", () => downloadReport().catch(handleError));

(async function boot() {
  try {
    await loadAuthCapabilities();
    await completeLoginFromCallback();
    if (state.token) await loadSession();
  } catch (error) { endSession(); authMessage.textContent = error.message; }
})();
