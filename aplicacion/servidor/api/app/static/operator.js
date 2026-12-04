const state = { token: sessionStorage.getItem("hooklight_operator_token") || "", user: null, overview: null, drafts: [], auth: null, mode: "local_safe" };
const manifestSchedule = createManifestScheduleController({api, context:()=>state, escapeHtml, showMessage});

const authView = document.querySelector("#auth-view");
const appView = document.querySelector("#app-view");
const authMessage = document.querySelector("#auth-message");
const globalMessage = document.querySelector("#global-message");
const actionDialog = document.querySelector("#action-dialog");
let resolveActionDialog = null;
let previewedBrandFile = null;
let draftListRequest = 0;
let contextEpoch = 0;
const pendingRequests = new Set();
function invalidateContext() {
  contextEpoch++;
  for (const controller of pendingRequests) controller.abort();
  pendingRequests.clear(); draftListRequest++;
  revisionReviewer.reset(); campaignCreator.reset(); manifestSchedule.reset();
  if (typeof navigation !== 'undefined') navigation.clearWorkspaces();
  organizationDirectoryRequest++; workbookConflicts.clear();
  state.overview = null; state.drafts = []; previewedBrandFile = null;
  if (typeof clearLiveReview === 'function') { clearLiveReview(); liveTests=[]; }
  document.querySelector('#brand-catalog-file').value='';
  document.querySelector('#brand-catalog-import').disabled=true;
  closeActionDialog(null);
  if (document.querySelector('#draft-dialog').open) document.querySelector('#draft-dialog').close();
  for (const id of ['overview-cards','intake-list','intake-detail','draft-list','revision-review-list','schedule-summary','monitoring-content','audit-list','academy-metrics','academy-recommendations','academy-topic-metrics','organization-alerts','live-review','live-blockers']) document.getElementById(id)?.replaceChildren();
  for (const id of ['draft-campaign-id','monitoring-campaign-id','edit-draft-id','schedule-campaign-id','live-campaign','live-send-confirmation','live-new-recipient','live-test-recipient','live-test-confirmation']) {const node=document.getElementById(id);if(node) node.value='';}
  document.querySelector('#workbook-sync-status').textContent='Consultá Solicitudes para ver el estado de esta organización.';
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
}


function formatDate(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? escapeHtml(value) : parsed.toLocaleString("es-AR", { timeZone: 'America/Argentina/Buenos_Aires', dateStyle: "short", timeStyle: "short" });
}

function statusLabel(value) {
  const labels = {
    pending: "Pendiente", approved: "Aprobado", correction_requested: "Requiere corrección",
    rejected: "Rechazado", draft: "Borrador", scheduled: "Agendada", running: "Activa",
    completed: "Finalizada", cancelled: "Cancelada", authorized: "Autorizada", revoked: "Revocada",
    planned: "Planificada", claimed: "Reservada", sent: "Enviado / aceptado", open: "Apertura",
    armed: "Prueba habilitada", reserved: "Envío reservado", accepted_unconfirmed: "Aceptación pendiente de confirmar", failed_or_uncertain: "Resultado pendiente de revisión",
    click: "Clic", failed: "Fallida", bounce: "Rebote", manual_success: "Cierre exitoso",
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
  // A row may use a server-authorized tenant token without replacing the
  // GLOBAL session. The original session/epoch still owns cancellation.
  const {authorizationToken, ...fetchOptions} = options;
  const headers = new Headers(options.headers || {});
  if (authorizationToken || state.token) headers.set("Authorization", `Bearer ${authorizationToken || state.token}`);
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const epoch = contextEpoch, token = state.token;
  const controller = new AbortController(); pendingRequests.add(controller);
  try {
    const response = await fetch(path, { ...fetchOptions, headers, signal: controller.signal });
    const contentType = response.headers.get("content-type") || "";
    const body = contentType.includes("application/json") ? await response.json() : response;
    if (epoch !== contextEpoch || token !== state.token) throw new DOMException('Respuesta de contexto anterior', 'AbortError');
    if (response.status === 401) {
      endSession();
      const message = body.detail === 'La sesión venció. Volvé a ingresar.'
        ? 'La sesión venció. Volvé a ingresar.'
        : 'La sesión ya no es válida. Volvé a ingresar.';
      authMessage.textContent = message;
      const error = new Error(message); error.status = 401; throw error;
    }
    if (!response.ok) {
      const error = new Error(typeof body.detail === 'string' ? body.detail : body.detail?.message || `No se pudo completar la acción (${response.status}).`);
      error.status=response.status;throw error;
    }
    return body;
  } finally { pendingRequests.delete(controller); }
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
    sessionStorage.removeItem('hooklight_oidc_return_route');
    if (location.hash) { HooklightNavigation.route(location.hash);sessionStorage.setItem('hooklight_oidc_return_route',location.hash); }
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
  const providerNames = {google: 'Google', microsoft: 'Microsoft', apple: 'Apple'};
  const provider = state.auth.operator_identity_provider;
  const providerButton = document.querySelector('#login-button');
  providerButton.replaceChildren();
  if (providerNames[provider]) {
    const icon = document.createElement('img');
    icon.src = '/operator/sso-' + (provider === 'apple' ? 'apple-black' : provider) + '.svg?v=20261202-2';
    icon.alt = ''; icon.width = 20; icon.height = 20;
    providerButton.append(icon);
  }
  providerButton.append(document.createTextNode('Continuar con ' + (providerNames[provider] || 'tu cuenta')));
  const passwordAvailable = state.auth.operator_password_login_enabled ?? state.auth.local_login_enabled;
  const passwordForm = document.querySelector('#local-login-form');
  passwordForm.hidden = false;
  for (const control of passwordForm.querySelectorAll('input, button')) control.disabled = !passwordAvailable;
  document.querySelector('#password-availability').hidden = passwordAvailable;
  document.querySelector('#auth-divider').hidden = !state.auth.oidc_enabled;
  document.querySelector('#password-help-button').hidden = !(state.auth.operator_password_recovery_enabled ?? passwordAvailable);
  document.querySelector("#login-button").hidden = !state.auth.oidc_enabled;
  document.querySelector("#technical-login-panel").hidden = !state.auth.technical_token_enabled;
  if (!passwordAvailable && !state.auth.oidc_enabled) {
    authMessage.textContent = "No hay un método de inicio de sesión configurado.";
  }
}

async function loadRuntimeMode() {
  const response = await fetch("/health/ready", { cache: "no-store" });
  const runtime = await response.json();
  state.mode = runtime.mode || "unknown";
  const notice = document.querySelector("#runtime-mode-notice");
  notice.hidden = true;
  notice.replaceChildren();
  const liveForm = document.querySelector("#live-test-authorization");
  const count = document.querySelector("#emails-per-participant");
  if (state.mode === "local_live_test") {
    liveForm.hidden = true;
    count.value = "1";
    count.max = "1";
  } else {
    liveForm.hidden = true;
    count.max = "32";
  }
}

function offerToSaveLocalLogin(form) {
  // The browser owns storage and consent. Never persist passwords in app storage.
  if (typeof PasswordCredential === 'undefined' || !navigator.credentials?.store) return;
  try {
    const credential = new PasswordCredential(form);
    navigator.credentials.store(credential).catch(() => {});
  } catch (_) { /* Native autocomplete remains available if unsupported. */ }
}

const hideLocalPassword = bindPasswordVisibility(document.querySelector('#local-password'), document.querySelector('#toggle-local-password'));

async function localLogin(event) {
  event.preventDefault();
  authMessage.textContent = "";
  const email = document.querySelector("#local-email").value.trim();
  const passwordInput = document.querySelector("#local-password");
  hideLocalPassword();
  try {
    const response = await fetch(state.auth.operator_password_login_enabled ? '/v1/auth/operator-login' : '/v1/auth/local-login', {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password: passwordInput.value, context: 'auto' }),
    });
    if (!response.ok) throw new Error((await response.json()).detail || "No se pudo iniciar sesión.");
    const body = await response.json();
    offerToSaveLocalLogin(document.querySelector('#local-login-form'));
    setToken(body.access_token);
    await loadSession();
  } catch (error) {
    authMessage.textContent = error.message;
  } finally {
    passwordInput.value = "";
  }
}

const providerLabel = () => ({google: 'Google', microsoft: 'Microsoft', apple: 'Apple'})[state.auth?.operator_identity_provider] || '';

async function completeLoginFromCallback() {
  const params = new URLSearchParams(location.search);
  const code = params.get("code");
  if (!code && !params.has("error")) return false;
  const receivedState = params.get("state");
  const expectedState = sessionStorage.getItem("hooklight_oidc_state");
  const verifier = sessionStorage.getItem("hooklight_oidc_verifier");
  const returnRoute = sessionStorage.getItem('hooklight_oidc_return_route') || '';
  // El código sirve una sola vez: la dirección y los datos temporales se limpian pase lo que pase.
  history.replaceState({}, document.title, "/operator/" + returnRoute);
  for (const key of ['hooklight_oidc_return_route', 'hooklight_oidc_state', 'hooklight_oidc_verifier']) sessionStorage.removeItem(key);
  const provider = providerLabel();
  if (!code) throw new Error("Cancelaste el ingreso con " + (provider || "tu cuenta") + ". Podés volver a intentar.");
  if (!receivedState || receivedState !== expectedState || !verifier) throw new Error("El ingreso no se pudo completar. Volvé a intentar.");
  const config = await fetch("/v1/auth/config").then((response) => response.json());
  const result = await fetch("/v1/auth/exchange", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, code_verifier: verifier, redirect_uri: config.operator_redirect_uri, context: 'auto' }),
  });
  if (result.status === 403) throw new Error("Esa cuenta" + (provider ? " de " + provider : "") + " no tiene acceso al Panel operativo. Probá con otra cuenta o pedile acceso a un administrador.");
  if (!result.ok) throw new Error((await result.json()).detail || "No se pudo abrir la sesión interna.");
  const body = await result.json();
  setToken(body.access_token);
  if (returnRoute) HooklightNavigation.route(returnRoute);
  return true;
}

function setToken(token) {
  if(state.user && state.token!==token.trim()) invalidateContext();
  state.token = token.trim();
  sessionStorage.setItem("hooklight_operator_token", state.token);
}

function endSession() {
  navigation.reset(); invalidateContext();
  revisionReviewer.reset();
  campaignCreator.reset();
  manifestSchedule.reset();
  organizationDirectoryRequest += 1;
  organizationDirectoryOffset = 0;
  document.querySelector('#organization-show-tests').checked = false;
  document.querySelector('#organization-show-archived').checked = false;
  document.querySelector('#organization-alerts').replaceChildren();
  state.token = "";
  state.user = null;
  sessionStorage.removeItem("hooklight_operator_token");
  for(const key of ['hooklight_oidc_return_route','hooklight_oidc_state','hooklight_oidc_verifier']) sessionStorage.removeItem(key);
  appView.hidden = true;
  authView.hidden = false;
  document.querySelector('#local-email').focus();
  document.querySelector('#workbook-sync-status').textContent = '';
  document.querySelector('#intake-list').replaceChildren();
  document.querySelector('#intake-detail').textContent = 'Seleccioná una solicitud para revisar su alcance.';
}

function setAuthPending(pending) {
  document.querySelector('#auth-entry').hidden = pending;
  document.querySelector('#auth-progress').hidden = !pending;
  document.querySelector('.auth-brand h1').textContent = pending ? 'Comprobando tu acceso…' : 'Ingresá al panel';
  document.querySelector('.auth-brand p').textContent = pending ? 'Esperá un momento mientras abrimos tu sesión.' : 'Acceso para el equipo de Hooklight.';
  authView.setAttribute('aria-busy', String(pending));
}

function handleSessionLoadError(error) {
  if (error.name === 'AbortError') return;
  // api() clears rejected credentials on 401. A failed load or temporary
  // outage must not erase the stored session when returning to the panel.
  appView.hidden = true;
  authView.hidden = false;
  authMessage.textContent = state.token
    ? `No se pudo cargar el panel. Se conservó tu sesión; recargá para reintentar. ${error.message}`
    : error.message;
}

async function loadSession() {
  state.user = await api("/v1/auth/me");
  if (!["platform_admin", "campaign_manager", "approver", "analyst"].includes(state.user.role)) {
    // Una sesión válida de otro panel no se conserva acá: un solo aviso y el camino correcto.
    const partner = state.user.role.startsWith('partner_');
    state.token = ""; state.user = null; sessionStorage.removeItem("hooklight_operator_token");
    throw new Error(partner ? "Esa cuenta es de Partner: ingresá con el enlace «Ingresá en Partner» de abajo." : "Esa cuenta no tiene acceso al Panel operativo. Probá con otra cuenta o pedile acceso a un administrador.");
  }
  document.querySelector("#operator-identity").textContent = `${state.user.email} · ${({platform_admin:'Administrador',campaign_manager:'Gerente de campañas',approver:'Aprobador',analyst:'Analista'})[state.user.role] || 'Cuenta autorizada'}`;
  // Obtain GLOBAL explicitly from the backend for an admin entrance. Deep links
  // are resolved afterwards; no stored Organization is silently reused.
  if (state.user.role === 'platform_admin' && state.user.organization_id) {
    const result = await api('/v1/auth/context/global', {method:'POST'});
    setToken(result.access_token); state.user=result.user;
  }
  const query = new URLSearchParams(location.search);
  if (!location.hash && query.get('campaign')) history.replaceState({},'', '/operator/#/'+(query.get('organization')?'organizations/'+encodeURIComponent(query.get('organization'))+'/':'')+'campaigns/'+encodeURIComponent(query.get('campaign')));
  else if (!location.hash && query.get('organization')) history.replaceState({},'', '/operator/#/organizations/'+encodeURIComponent(query.get('organization')));
  else if (!location.hash) history.replaceState({},'','#/');
  authView.hidden = true; appView.hidden = false;
  applyRoleCapabilities();
  await navigation.render();
}

function applyRoleCapabilities() {
  const manager = ['platform_admin','campaign_manager'].includes(state.user.role);
  document.querySelector('#brand-catalog-file').closest('article').hidden=state.user.role!=='platform_admin';
  document.querySelector('#catalog-administration-link').hidden=state.user.role!=='platform_admin';
  for(const id of ['generate-drafts','close-results']) document.getElementById(id).hidden=!manager;
  for(const id of ['activate-campaign','deactivate-campaign']) document.getElementById(id).hidden=!['platform_admin','approver'].includes(state.user.role);
  document.querySelectorAll('[data-draft-action],#save-draft').forEach(node=>node.hidden=!['platform_admin','approver'].includes(state.user.role));
  document.querySelectorAll('[data-schedule-action]').forEach(node=>node.hidden=!manager);
}

async function loadOrganizations() {
  const requestNumber = ++organizationDirectoryRequest;
  const token = state.token;
  const organizationId = state.user.organization_id;
  const params = new URLSearchParams({
    include_tests: document.querySelector('#organization-show-tests').checked,
    include_archived: document.querySelector('#organization-show-archived').checked,
    limit: 50, offset: organizationDirectoryOffset,
  });
  let result;
  try {
    result = await api(`/v1/auth/organizations?${params}`);
  } catch (error) {
    if (requestNumber === organizationDirectoryRequest) {
      document.querySelector('#organization-directory-count').textContent = 'Filtro sin verificar. Volvé a intentarlo.';
      document.querySelector('#organization-select').disabled = true;
    }
    throw error;
  }
  if (requestNumber !== organizationDirectoryRequest || token !== state.token || organizationId !== state.user?.organization_id) return;
  const select = document.querySelector("#organization-select");
  select.innerHTML = `<option value="${state.user.role === 'platform_admin' ? 'global' : ''}" ${!state.user.organization_id ? 'selected' : ''}>${state.user.role === 'platform_admin' ? 'Hooklight / Global' : 'Elegí una organización'}</option>` + HooklightOrganizationSelector.groups(result).map(group =>
    `<optgroup label="${escapeHtml(group.label)}">${group.items.map(item =>
      `<option value="${escapeHtml(item.organization_id)}" ${item.organization_id === result.selected_organization_id ? 'selected' : ''}>${escapeHtml(HooklightNavigation.human({kind:'organization',name:item.organization_name}))}</option>`
    ).join('')}</optgroup>`).join('');
  select.disabled = !select.options.length;
  document.querySelector('#organization-classification-badge').hidden = true;
  document.querySelector('#organization-directory-count').textContent = `${result.total} organizaciones en este filtro · página ${Math.floor(result.offset / result.limit) + 1}`;
  document.querySelector('#organization-previous').disabled = result.offset === 0;
  document.querySelector('#organization-next').disabled = result.offset + result.limit >= result.total;
  navigation.updateAlerts(result.alerts);
}

let organizationDirectoryOffset = 0;
let organizationDirectoryRequest = 0;
for (const id of ['organization-show-tests', 'organization-show-archived']) {
  document.querySelector(`#${id}`).addEventListener('change', () => {
    organizationDirectoryOffset = 0;
    loadOrganizations().then(()=>navigation.refresh()).catch(handleError);
  });
}
document.querySelector('#organization-previous').addEventListener('click', () => {
  organizationDirectoryOffset = Math.max(0, organizationDirectoryOffset - 50);
  loadOrganizations().catch(handleError);
});
document.querySelector('#organization-next').addEventListener('click', () => {
  organizationDirectoryOffset += 50;
  loadOrganizations().catch(handleError);
});

async function switchOrganization(organizationId) { navigation.selectOrganization(organizationId); }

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
  document.querySelectorAll(".nav-item[data-section]").forEach((button) => button.classList.toggle("active", button.dataset.section === name));
  document.querySelectorAll(".panel-section").forEach((section) => section.classList.toggle("active", section.id === `section-${name}`));
  if (name === "live") loadLiveTests().catch(handleError);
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
  await loadWorkbookSync();
  const result = await api("/v1/operator/intakes");
  const list = document.querySelector("#intake-list");
  if (!result.items.length) { list.innerHTML = '<div class="empty-state">No hay solicitudes para esta organización.</div>'; return; }
  list.innerHTML = result.items.map((item) => `<button class="list-item" data-intake-id="${escapeHtml(item.id)}"><strong>${escapeHtml(item.campaign_id || "Solicitud institucional")}</strong><span>${statusLabel(item.operator_review_status)} · ${escapeHtml(item.individual_count)} persona(s) · ${escapeHtml(item.shared_mailbox_count)} casilla(s)</span><span>${formatDate(item.created_at)}</span></button>`).join("");
}

let workbookConflicts = new Map();
async function loadWorkbookSync() {
  if (state.mode && !state.mode.startsWith('local')) return;
  const panel = document.querySelector('#workbook-sync-status');
  const requestedOrganization = state.user?.organization_id;
  const requestedToken = state.token;
  const result = await api('/v1/operator/workbook-sync');
  if (requestedToken !== state.token || requestedOrganization !== state.user?.organization_id) return;
  workbookConflicts = new Map(result.items.map(item => [item.id, item.conflict]));
  const labels = { updated: 'Actualizado', pending: 'Pendiente', error: 'Error', conflict: 'Pendiente: conflicto manual' };
  panel.innerHTML = `<p>${result.configured ? 'Reintento automático cada 30 segundos. PostgreSQL conserva la solicitud aunque Excel no esté disponible.' : 'Sin archivo configurado. Contactá al administrador LOCAL.'}</p>` + result.items.map(item => {
    const comparison = item.conflict ? `<details><summary>Comparar PostgreSQL y Excel</summary><div class="table-wrap"><table><thead><tr><th>Campo</th><th>PostgreSQL</th><th>Excel</th></tr></thead><tbody>${result.columns.map((column, index) => `<tr><td>${escapeHtml(column)}</td><td>${escapeHtml(item.conflict.database?.[index])}</td><td>${escapeHtml(item.conflict.excel?.[index] ?? '—')}</td></tr>`).join('')}</tbody></table></div></details>` : '';
    const actions = item.conflict && ['platform_admin', 'approver'].includes(state.user?.role) ? `<p><button class="button secondary" data-sync-id="${escapeHtml(item.id)}" data-sync-choice="database">Publicar PostgreSQL en Excel</button> ${item.conflict.excel ? `<button class="button secondary" data-sync-id="${escapeHtml(item.id)}" data-sync-choice="excel">Conservar edición de Excel</button>` : ''}</p><small>Ambas versiones quedan registradas. Conservar Excel no modifica PostgreSQL ni el contexto de generación.</small>` : '';
    const history = item.history?.length ? `<details><summary>Versiones conservadas (${item.history.length})</summary>${item.history.map(entry => `<p>${entry.decision === 'excel' ? 'Se conservó Excel' : 'Se publicó PostgreSQL'} · ${formatDate(entry.at)}</p><div class="table-wrap"><table><thead><tr><th>Campo</th><th>PostgreSQL conservado</th><th>Excel conservado</th></tr></thead><tbody>${result.columns.map((column, index) => `<tr><td>${escapeHtml(column)}</td><td>${escapeHtml(entry.database?.[index])}</td><td>${escapeHtml(entry.excel?.[index] ?? '—')}</td></tr>`).join('')}</tbody></table></div>`).join('')}</details>` : '';
    return `<article class="detail-field"><strong>${escapeHtml(item.submitted_name)} · ${labels[item.status]}</strong><span>${item.brand_id ? 'Vinculado al catálogo' : 'Sin vínculo automático con el catálogo'}</span><p>${escapeHtml(item.message || 'Pendiente del próximo intento.')}</p><small>Última comprobación: ${formatDate(item.checked_at)}</small>${comparison}${actions}${history}</article>`;
  }).join('');
}

document.querySelector('#workbook-sync-status').addEventListener('click', async event => {
  const button = event.target.closest('[data-sync-id]');
  if (!button) return;
  button.disabled = true;
  try {
    await api(`/v1/operator/workbook-sync/${encodeURIComponent(button.dataset.syncId)}/resolve`, { method: 'POST', body: JSON.stringify({choice: button.dataset.syncChoice, conflict: workbookConflicts.get(button.dataset.syncId)}) });
    await loadWorkbookSync();
  } catch (error) { handleError(error); button.disabled = false; }
});
setInterval(() => {
  if (state.token && document.querySelector('#section-intakes').classList.contains('active')) loadWorkbookSync().catch(handleError);
}, 30000);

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
  const request = ++draftListRequest;
  revisionReviewer.reset();
  const token = state.token, organization = state.user.organization_id;
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts`);
  if (request !== draftListRequest || token !== state.token || organization !== state.user?.organization_id) return;
  await revisionReviewer.loadInbox(campaignId);
  if (request !== draftListRequest || token !== state.token || organization !== state.user?.organization_id) return;
  state.drafts = result.items.filter(draft => draft.model_kind !== 'domain_v1');
  document.querySelector('.batch-bar').hidden = !state.drafts.length;
  const list = document.querySelector("#draft-list");
  list.hidden = !state.drafts.length && result.items.some(draft => draft.model_kind === 'domain_v1');
  if (!state.drafts.length) { list.className = "card-list empty-state"; list.textContent = "Todavía no hay borradores para esta campaña."; return; }
  list.className = "card-list";
  list.innerHTML = state.drafts.map((draft) => `<article class="draft-card" data-draft-card="${escapeHtml(draft.id)}"><div class="draft-head"><input class="draft-check" type="checkbox" value="${escapeHtml(draft.id)}"><div><h3>Variante ${escapeHtml(draft.variant_number)} · ${escapeHtml(draft.subject)}</h3><p>${escapeHtml(draft.recipient_type === "shared_mailbox" ? `Casilla: ${draft.recipient_label}` : `Área: ${draft.recipient_label || "sin informar"}`)}</p><p><strong>Origen:</strong> ${draft.generation_mode === "ai_provider" ? "Groq, sin datos personales" : "Fallback local identificado"}</p><span class="status ${escapeHtml(draft.approval_status)}">${statusLabel(draft.approval_status)}</span></div><button class="button quiet" data-toggle-draft="${escapeHtml(draft.id)}">Revisar</button></div><div class="draft-body"><p><strong>Remitente:</strong> ${escapeHtml(draft.sender_name)} &lt;${escapeHtml(draft.sender_email)}&gt;</p><p><strong>Escenario:</strong> ${escapeHtml(draft.scenario)}</p><iframe sandbox title="Previsualización segura del borrador"></iframe><p><button class="button secondary" data-edit-draft="${escapeHtml(draft.id)}">Corregir contenido</button></p></div></article>`).join("");
  list.querySelectorAll('[data-draft-card]').forEach(card=>{
    const draft=state.drafts.find(item=>item.id===card.dataset.draftCard);
    if(draft.review_classification==='needs_review'){
      card.querySelector('.draft-check').disabled=true;
      const note=document.createElement('p');note.textContent='Excepción · revisión individual obligatoria';card.querySelector('.draft-head > div').append(note);
    }
    if(['platform_admin','approver'].includes(state.user?.role)&&draft.approval_status!=='approved'&&draft.approval_status!=='sent'){
      const button=document.createElement('button');button.className='button approve';button.type='button';button.dataset.approveDraft=draft.id;button.textContent='Aprobar este correo';card.querySelector('.draft-body').append(button);
    }
  });
}

async function generateDrafts() {
  const campaignId = document.querySelector("#draft-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts/generate`, { method: "POST" });
  const source = result.fallback_used ? "Se utilizó el fallback local y quedó identificado." : "Groq generó el contenido sin recibir datos personales.";
  showMessage(`${result.persisted} borradores guardados a través de n8n. ${source}`, true);
  await loadDrafts(campaignId);
}

async function uploadBrandCatalog(action) {
  const file = document.querySelector("#brand-catalog-file").files[0];
  if (!file) throw new Error("Seleccioná Información de simulación.xlsx.");
  if (action === "import" && file !== previewedBrandFile) throw new Error("Revisá esta versión de la planilla antes de importarla.");
  const result = await api(`/v1/operator/brand-catalog/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
    body: await file.arrayBuffer(),
  });
  const status = document.querySelector("#brand-catalog-status");
  if (action === "preview") {
    previewedBrandFile = file;
    document.querySelector("#brand-catalog-import").disabled = false;
    status.textContent = `${result.brands} marcas autorizadas y ${result.systems_for_organization} sistemas para la organización seleccionada. Ejemplos: ${result.sample.join(", ")}. Revisá el archivo y elegí Importar catálogo.`;
  } else {
    previewedBrandFile = null;
    document.querySelector("#brand-catalog-import").disabled = true;
    status.textContent = `${result.imported_brands} marcas importadas. ${result.systems_needing_review} sistemas nuevos o modificados quedaron pendientes de revisión. Los próximos borradores podrán usar este catálogo.`;
    showMessage(status.textContent, true);
  }
}

async function authorizeLiveTest(event) {
  event.preventDefault();
  if (state.mode !== "local_live_test") throw new Error("La autorización real no está disponible en local_safe.");
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  const recipientEmail = document.querySelector("#live-test-recipient").value.trim().toLowerCase();
  const confirmation = document.querySelector("#live-test-confirmation").value.trim();
  if (!campaignId || !recipientEmail || !confirmation) throw new Error("Completá campaña, destinatario y confirmación escrita.");
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/live-test/authorize`, {
    method: "POST",
    body: JSON.stringify({ recipient_email: recipientEmail, confirmation }),
  });
  showMessage(`Quedó autorizado un máximo de ${result.maximum_messages} correo real para ${result.recipient_email}.`, true);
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

async function reviewDraftBatch(action, individualId=null) {
  const ids = individualId?[individualId]:[...document.querySelectorAll(".draft-check:checked:not(:disabled)")].map((input) => input.value);
  if (!ids.length) throw new Error("Seleccioná al menos un borrador.");
  const notes = await requestOperatorInput({ title: "Confirmar decisión por lote", label: "Observaciones (opcional)" });
  if (notes === null) return;
  const campaignId = document.querySelector("#draft-campaign-id").value.trim();
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/drafts/review`, { method: "POST", body: JSON.stringify({ draft_ids: ids, action, notes }) });
  showMessage(`${result.changed} borradores actualizados.${result.campaign_ready ? " La campaña quedó lista para agendar." : ""}`, true);
  await loadDrafts(campaignId);
}

async function scheduleAction(action) {
  if (await manifestSchedule.action(action)) return;
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  const payload = { emails_per_participant: Number(document.querySelector("#emails-per-participant").value), randomization_seed: "hooklight-operator-v1", local_quick_demo: document.querySelector("#quick-demo").checked };
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/schedule/${action}`, { method: "POST", body: JSON.stringify(payload) });
  const rows = result.deliveries.slice(0, 100).map((delivery) => `<tr><td>${delivery.recipient_type === "shared_mailbox" ? escapeHtml(delivery.recipient_label) : "Persona autorizada"}</td><td>${escapeHtml(delivery.sequence_number)}</td><td>${formatDate(delivery.scheduled_at)}</td><td>${statusLabel(delivery.status)}</td></tr>`).join("");
  document.querySelector("#schedule-summary").className = "detail-panel";
  document.querySelector("#schedule-summary").innerHTML = `<h2>${action === "confirm" ? "Agenda confirmada y desactivada" : "Previsualización"}</h2><p><strong>${escapeHtml(result.scheduled_email_count)}</strong> entregas · cierre ${formatDate(result.results_close_at)}</p>${result.warnings.map((warning) => `<p class="message">${escapeHtml(warning.message)}</p>`).join("")}<div class="table-wrap"><table><thead><tr><th>Destinatario</th><th>Secuencia</th><th>Horario</th><th>Estado</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  showMessage(action === "confirm" ? "La agenda se guardó con ejecución desactivada." : "Previsualización calculada sin guardar ni enviar.", true);
}

async function activateCampaign() {
  const campaignId = document.querySelector("#schedule-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const activationSummary = await manifestSchedule.activationSummary();
  const notes = await requestOperatorInput({
    title: "Activación humana explícita",
    description: activationSummary || "Esta acción autoriza la campaña para su ventana programada. Confirmar la agenda no realiza esta activación.",
    label: "Motivo o referencia de aprobación (opcional)",
    confirmLabel: "Autorizar campaña",
  });
  if (notes === null) return;
  const activationBody = await manifestSchedule.activationRequest(notes) || { confirmation: "ACTIVAR", notes };
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/activate`, { method: "POST", body: JSON.stringify(activationBody) });
  manifestSchedule.activationDone();
  await navigation.refreshExecution();
  const deliveryMessage = result.local_delivery === "sent"
    ? " La primera entrega quedó capturada en Mailpit."
    : result.local_delivery === "failed"
      ? " La captura LOCAL falló y quedó registrada para revisión."
      : "";
  showMessage(`Activación registrada. Estado: ${statusLabel(result.status)}.${deliveryMessage}`, true);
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
    return `<article class="metric-card"><strong>${escapeHtml(item.events)}</strong><span>${type === 'open' ? 'Aperturas registradas (píxel)' : statusLabel(type)} · ${escapeHtml(item.recipients)} destinatario(s)</span></article>`;
  }).join("");
  const deliveryReceipt = (result.provider_events || []).find(item => item.event_type === 'delivered');
  const transportNames = (result.transports || []).map(item => ({mailpit: 'Mailpit (captura local)', mailgun: 'Mailgun'})[item.transport] || item.transport);
  const transportSummary = transportNames.length ? `Transporte registrado: ${transportNames.map(escapeHtml).join(', ')}` : 'Todavía no hay entregas registradas';
  const providerSummary = `<article class="notice safe"><strong>${transportSummary}</strong><span>${deliveryReceipt ? `Entrega confirmada por Mailgun: ${escapeHtml(deliveryReceipt.count)} · ${formatDate(deliveryReceipt.last_at)}` : 'Enviado significa aceptado por el transporte; todavía no acredita recepción.'}</span></article>`;
  const timestamps = [...(result.event_times || []), ...(result.provider_events || []).map(item => ({...item, event_type: 'Mailgun ' + item.event_type}))].map(item => `<tr><td>${escapeHtml(statusLabel(item.event_type))}</td><td>${formatDate(item.first_at)}</td><td>${formatDate(item.last_at)}</td></tr>`).join('');
  const metricRows = result.recipient_metrics.map((item) => `<tr><td>${item.recipient_type === "shared_mailbox" ? "Casilla" : "Personas"}</td><td>${escapeHtml(item.reporting_group)}</td><td>${escapeHtml(item.sent_recipients)}</td><td>${escapeHtml(item.open_recipients)}</td><td>${escapeHtml(item.click_recipients)}</td><td>${escapeHtml(item.bounced_recipients)}</td></tr>`).join("");
  document.querySelector("#monitoring-content").className = "";
  const closeDetail = result.campaign.results_closed_at
    ? `<p><strong>${statusLabel(result.campaign.results_close_mode)}</strong> · ${formatDate(result.campaign.results_closed_at)}<br>${escapeHtml(result.campaign.results_close_reason || "Cierre automático de la ventana autorizada")}</p>`
    : "";
  document.querySelector("#monitoring-content").innerHTML = `<div class="detail-panel"><h2>${escapeHtml(result.campaign.name)}</h2><p>${statusLabel(result.campaign.status)} · modo ${escapeHtml(result.campaign.execution_mode)} · tracking ${result.campaign.tracking_status === "open" ? "abierto" : "cerrado"} · cierre previsto ${formatDate(result.campaign.results_close_at)}</p>${closeDetail}</div>${providerSummary}<div class="metric-grid">${eventCards}</div><p>Horarios de eventos en Buenos Aires.</p><div class="table-wrap"><table><thead><tr><th>Evento</th><th>Primero</th><th>Último</th></tr></thead><tbody>${timestamps}</tbody></table></div><div class="table-wrap"><table><thead><tr><th>Tipo</th><th>Área o proceso</th><th>Enviados</th><th>Aperturas</th><th>Clics</th><th>Rebotes</th></tr></thead><tbody>${metricRows}</tbody></table></div>`;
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

async function closeCampaignResults() {
  const campaignId = document.querySelector("#monitoring-campaign-id").value.trim();
  if (!campaignId) throw new Error("Ingresá la campaña.");
  const reason = await requestOperatorInput({
    title: "Cerrar resultados de la demostración",
    description: "Este cierre marca la demostración como completada. No la cancela. Después no se aceptarán nuevas entregas, aperturas ni clics.",
    label: "Motivo del cierre exitoso",
    required: true,
    minLength: 10,
    confirmLabel: "Cerrar resultados",
  });
  if (reason === null) return;
  const result = await api(`/v1/operator/campaigns/${encodeURIComponent(campaignId)}/close-results`, {
    method: "POST",
    body: JSON.stringify({ confirmation: "CERRAR_RESULTADOS", reason }),
  });
  showMessage(`Resultados cerrados correctamente. ${result.stopped_deliveries} entrega(s) futura(s) quedaron detenidas.`, true);
  await loadMonitoring(campaignId);
}

async function loadAudit() {
  const result = await api("/v1/operator/audit");
  const target = document.querySelector("#audit-list");
  if (!result.items.length) { target.className = "table-wrap empty-state"; target.textContent = "Todavía no hay acciones registradas."; return; }
  target.className = "table-wrap";
  target.innerHTML = `<table><thead><tr><th>Fecha</th><th>Operador</th><th>Acción</th><th>Recurso</th></tr></thead><tbody>${result.items.map((item) => `<tr><td>${formatDate(item.occurred_at)}</td><td>${escapeHtml(item.actor_email)}<br><small>${escapeHtml(item.actor_role)}</small></td><td>${escapeHtml(item.action)}</td><td>${escapeHtml(item.resource_type)} · ${escapeHtml(item.resource_id || "—")}</td></tr>`).join("")}</tbody></table>`;
}

function handleError(error) { if(error.name !== "AbortError") showMessage(error.message || "Ocurrió un error inesperado."); }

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
  try { await loadSession(); } catch (error) { handleSessionLoadError(error); }
});
document.querySelector("#logout-button").addEventListener("click", endSession);
document.querySelector("#organization-select").addEventListener("change", (event) => switchOrganization(event.target.value).catch(handleError));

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
  if (toggle) { const card = document.querySelector(`[data-draft-card="${CSS.escape(toggle.dataset.toggleDraft)}"]`); card.classList.toggle("open"); const draft = state.drafts.find((item) => item.id === toggle.dataset.toggleDraft); const frame = card.querySelector("iframe"); if (frame && !frame.srcdoc) HooklightInertPreview.mount(frame,draft.html_body); }
  const edit = event.target.closest("[data-edit-draft]");
  if (edit) openDraftEditor(edit.dataset.editDraft);
  const batch = event.target.closest("[data-draft-action]");
  if (batch) reviewDraftBatch(batch.dataset.draftAction).catch(handleError);
  const individual=event.target.closest('[data-approve-draft]');
  if(individual)reviewDraftBatch('approved',individual.dataset.approveDraft).catch(handleError);
});
document.querySelector("#draft-search").addEventListener("submit", (event) => { event.preventDefault(); loadDrafts(document.querySelector("#draft-campaign-id").value.trim()).catch(handleError); });
document.querySelector("#generate-drafts").addEventListener("click", () => generateDrafts().catch(handleError));
document.querySelector("#brand-catalog-file").addEventListener("change", () => {
  previewedBrandFile = null;
  document.querySelector("#brand-catalog-import").disabled = true;
  document.querySelector("#brand-catalog-status").textContent = "Revisá la nueva planilla antes de importarla.";
});
document.querySelector("#brand-catalog-preview").addEventListener("click", () => uploadBrandCatalog("preview").catch(handleError));
document.querySelector("#brand-catalog-import").addEventListener("click", () => uploadBrandCatalog("import").catch(handleError));
document.querySelector("#select-all-drafts").addEventListener("change", (event) => document.querySelectorAll(".draft-check:not(:disabled)").forEach((input) => { input.checked = event.target.checked; }));
document.querySelector("#draft-editor").addEventListener("submit", saveDraft);
document.querySelector("#cancel-draft").addEventListener("click", () => document.querySelector("#draft-dialog").close());
document.querySelector("#schedule-form").addEventListener("submit", (event) => { event.preventDefault(); scheduleAction(event.submitter.dataset.scheduleAction).catch(handleError); });
document.querySelector("#live-test-authorization").addEventListener("submit", (event) => authorizeLiveTest(event).catch(handleError));
document.querySelector("#activate-campaign").addEventListener("click", () => activateCampaign().catch(handleError));
document.querySelector("#deactivate-campaign").addEventListener("click", () => deactivateCampaign().catch(handleError));
document.querySelector("#monitoring-form").addEventListener("submit", (event) => { event.preventDefault(); loadMonitoring(document.querySelector("#monitoring-campaign-id").value.trim()).catch(handleError); });
document.querySelector("#download-report").addEventListener("click", () => downloadReport().catch(handleError));
document.querySelector("#close-results").addEventListener("click", () => closeCampaignResults().catch(handleError));

const campaignCreator = createCampaignController({
  api, context: () => state,
  openDialog: (organization) => navigation.newCampaign(organization),
  openCampaign: (id) => navigation.open({kind:'campaign',id}),
  onCreated: (campaign) => navigation.open({kind:'campaign',id:campaign.id}),
});

const revisionReviewer = createRevisionReviewController({
  api, context: () => state, ask: requestOperatorInput, escapeHtml, statusLabel, onError: handleError,
});

const navigation = createOperatorNavigation({api,state,setToken,invalidate:invalidateContext,activateSection,campaignCreator,loadDrafts,loadMonitoring,loadIntakeDetail,loadOrganizations,escapeHtml,ask:requestOperatorInput,onError:handleError,statusLabel});

(async function boot() {
  setAuthPending(true);
  try {
    await loadRuntimeMode();
    await loadAuthCapabilities();
    await completeLoginFromCallback();
    if (state.token) await loadSession();
  } catch (error) { handleSessionLoadError(error); }
  finally { setAuthPending(false); }
})();

document.querySelector("#quick-demo").addEventListener("change", (e)=>{if(e.target.checked) document.querySelector("#emails-per-participant").value="1";});
