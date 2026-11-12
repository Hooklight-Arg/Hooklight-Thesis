const statusElement = document.querySelector("#status");
const detailElement = document.querySelector("#detail");
const pauseNotice = document.querySelector(".pause-notice");
const loginButton = document.querySelector("#login");
const logoutButton = document.querySelector("#logout");
const localForm = document.querySelector("#local-login");
document.querySelector("#environment").textContent = self.HOOKLIGHT_GUARD_CONFIG.environment;

async function refresh() {
  setBusy(true);
  const response = await chrome.runtime.sendMessage({ type: "HOOKLIGHT_AUTH_STATUS" }).catch(() => null);
  setBusy(false);
  if (!response?.ok || !response.data?.authenticated) {
    pauseNotice.hidden = true;
    detailElement.hidden = false;
    detailElement.classList.remove("blocked");
    statusElement.textContent = "Iniciá sesión para usar Hooklight.";
    detailElement.textContent = response?.error || "El acceso requiere una cuenta personal u organizacional autorizada.";
    const capabilities = await chrome.runtime.sendMessage({type: "HOOKLIGHT_AUTH_CAPABILITIES"}).catch(() => null);
    localForm.hidden = !capabilities?.data?.local_login_enabled;
    loginButton.hidden = !capabilities?.data?.oidc_enabled;
    logoutButton.hidden = true;
    return;
  }

  const user = response.data.user;
  statusElement.textContent = user.email;
  const { available, permission_enabled, campaign_active, blocked_reason } = response.data;
  const paused = permission_enabled && campaign_active;
  pauseNotice.hidden = !paused;
  detailElement.hidden = paused;
  detailElement.textContent = available
    ? `Listo para analizar un correo elegido en ${user.organization_name}.`
    : !permission_enabled
      ? "Guard no está disponible con tu plan."
      : blocked_reason || "Guard no está disponible para esta cuenta.";
  detailElement.classList.toggle("blocked", !response.data.available);
  loginButton.hidden = true;
  localForm.hidden = true;
  logoutButton.hidden = false;
}

loginButton.addEventListener("click", async () => {
  setBusy(true);
  statusElement.textContent = "Abriendo inicio de sesión seguro…";
  const response = await chrome.runtime.sendMessage({ type: "HOOKLIGHT_LOGIN" }).catch(() => null);
  if (!response?.ok) {
    setBusy(false);
    statusElement.textContent = "No se pudo iniciar sesión.";
    detailElement.textContent = response?.error || "Intentá nuevamente.";
    loginButton.hidden = false;
    return;
  }
  await refresh();
});

logoutButton.addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "HOOKLIGHT_LOGOUT" });
  await refresh();
});

function setBusy(busy) {
  loginButton.disabled = busy;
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
  if (!response?.ok) { setBusy(false); detailElement.textContent = response?.error || "No se pudo ingresar."; return; }
  await refresh();
});

refresh();
