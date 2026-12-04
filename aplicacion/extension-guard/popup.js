const statusElement = document.querySelector("#status");
const detailElement = document.querySelector("#detail");
const pauseNotice = document.querySelector(".pause-notice");
const loginButton = document.querySelector("#login");
const personalLoginButton = document.querySelector("#personal-login");
const logoutButton = document.querySelector("#logout");
const localForm = document.querySelector("#local-login");
const contextSelect = document.querySelector("#product-context");
const contextLabel = document.querySelector("#product-context-label");
const clientPlan = document.querySelector("#client-plan");
const retryConnection = document.querySelector("#retry-connection");
const internalId = "5241b34f-8cf7-5b66-8066-86ea741e0280";
document.querySelector("#environment").textContent = self.HOOKLIGHT_GUARD_CONFIG.environment;

function popupError(value) {
  const text=String(value || '');
  if (/extension context invalidated|context invalidated/i.test(text)) return 'Guard se actualizó. Cerrá y volvé a abrir este popup.';
  if (/contrase[nñ]a|credenciales|password|invalid credentials/i.test(text)) return 'No se pudo ingresar. Revisá el correo y la contraseña.';
  if (/sesion|sesión|session/i.test(text)) return 'La sesión venció. Volvé a iniciar sesión en Guard.';
  if (/plan|permiso|autorizad|forbidden/i.test(text)) return 'Guard no está disponible para esta cuenta. Revisá su acceso.';
  return 'No se pudo conectar con Guard. Verificá la conexión y volvé a intentar.';
}

async function refresh() {
  document.querySelector('#last-analysis').hidden = true;
  setBusy(true);
  retryConnection.hidden = true;
  const response = await chrome.runtime.sendMessage({ type: "HOOKLIGHT_AUTH_STATUS" }).catch(() => null);
  setBusy(false);
  if (!response?.ok || !response.data?.authenticated) {
    contextLabel.hidden = true;
    clientPlan.hidden = true;
    pauseNotice.hidden = true;
    detailElement.hidden = false;
    detailElement.classList.remove("blocked");
    statusElement.textContent = "Iniciá sesión para usar Hooklight.";
    detailElement.textContent = response?.error ? popupError(response.error) : "El acceso requiere una cuenta personal u organizacional autorizada.";
    const capabilities = await chrome.runtime.sendMessage({type: "HOOKLIGHT_AUTH_CAPABILITIES"}).catch(() => null);
    if (!capabilities || capabilities.network_error || response?.network_error) {
      statusElement.textContent = "No se pudo conectar con Hooklight. ¿Está encendido?";
      detailElement.textContent = "";
      retryConnection.hidden = false;
    }
    localForm.hidden = !capabilities?.data?.local_login_enabled;
    loginButton.hidden = !capabilities?.data?.oidc_enabled;
    personalLoginButton.hidden = !capabilities?.data?.guard_web_origin;
    logoutButton.hidden = true;
    return;
  }

  const user = response.data.user;
  const internal = user.organization_id === internalId;
  statusElement.textContent = internal ? user.organization_name : user.email;
  contextLabel.hidden = !response.data.contexts?.internal;
  contextSelect.replaceChildren(new Option(response.data.contexts?.team_name || "Equipo Hooklight", "internal"));
  for (const org of response.data.contexts?.organizations || []) {
    contextSelect.append(new Option(org.organization_name, org.organization_id));
  }
  contextSelect.value = internal ? "internal" : user.organization_id;
  clientPlan.hidden = !user.support;
  clientPlan.querySelector('strong').textContent = user.support ? `Modo soporte · Estás viendo el plan de ${user.organization_name} · Tu uso no descuenta ni cuenta para el cliente` : "";
  const { available, permission_enabled, campaign_active, blocked_reason } = response.data;
  const paused = permission_enabled && campaign_active;
  pauseNotice.hidden = !paused;
  detailElement.hidden = paused;
  detailElement.textContent = available
    ? (user.organization_name ? `Listo para analizar un correo elegido en ${user.organization_name}.` : "Listo para analizar un correo elegido en Gmail.")
    : !permission_enabled
      ? "Guard no está disponible con tu plan."
      : blocked_reason ? popupError(blocked_reason) : "Guard no está disponible para esta cuenta.";
  detailElement.classList.toggle("blocked", !response.data.available);
  loginButton.hidden = true;
  personalLoginButton.hidden = true;
  localForm.hidden = true;
  logoutButton.hidden = false;
  const result = response.data.last_analysis;
  if (result && available) {
    document.querySelector('#last-analysis').hidden = false;
    document.querySelector('#last-analysis-level').textContent = `Último análisis · ${result.risk_level === 'Critico' ? 'Crítico' : result.risk_level} · ${result.risk_score}/100`;
    document.querySelector('#last-analysis-action').textContent = result.suggested_action;
  }
}

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'session' && (changes.hooklightLastAnalysis || changes.hooklightSession)) refresh();
});

retryConnection.addEventListener('click', refresh);

async function changeContext(value) {
  if(contextSelect.disabled)return;
  contextSelect.disabled = true;
  try {
    const result = await chrome.runtime.sendMessage({type: "HOOKLIGHT_PRODUCT_CONTEXT", payload: value});
    await refresh();
    if (!result?.ok) {
      detailElement.hidden = false;
      detailElement.textContent = result?.error ? popupError(result.error) : "No se pudo cambiar de cuenta.";
    }
  } catch {
    detailElement.hidden = false;
    detailElement.textContent = "No se pudo cambiar de cuenta.";
  } finally {
    contextSelect.disabled = false;
  }
}
contextSelect.addEventListener('change',()=>changeContext(contextSelect.value));
clientPlan.querySelector('button').onclick=()=>changeContext('internal');

async function startLogin(type) {
  setBusy(true);
  statusElement.textContent = "Abriendo inicio de sesión seguro…";
  const response = await chrome.runtime.sendMessage({ type }).catch(() => null);
  if (!response?.ok) {
    setBusy(false);
    statusElement.textContent = "No se pudo iniciar sesión.";
    detailElement.textContent = response?.error ? popupError(response.error) : "Intentá nuevamente.";
    return;
  }
  await refresh();
}
loginButton.addEventListener("click", () => startLogin("HOOKLIGHT_LOGIN"));
personalLoginButton.addEventListener("click", () => startLogin("HOOKLIGHT_ACCOUNT_LOGIN"));

logoutButton.addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "HOOKLIGHT_LOGOUT" });
  await refresh();
});

function setBusy(busy) {
  loginButton.disabled = busy;
  personalLoginButton.disabled = busy;
  logoutButton.disabled = busy;
  localForm.querySelector('button').disabled = busy;
}

localForm.addEventListener("submit", async (event) => {
  event.preventDefault(); setBusy(true);
  const password = document.querySelector("#password");
  const payload = {email: document.querySelector("#email").value.trim(), password: password.value};
  password.value = "";
  const response = await chrome.runtime.sendMessage({type: "HOOKLIGHT_LOCAL_LOGIN", payload}).catch(() => null);
  payload.password = "";
  if (!response?.ok) { setBusy(false); detailElement.textContent = response?.error ? popupError(response.error) : "No se pudo ingresar."; return; }
  await refresh();
});

refresh();
