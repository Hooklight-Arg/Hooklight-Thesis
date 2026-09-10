const statusElement = document.querySelector("#status");
const detailElement = document.querySelector("#detail");
const loginButton = document.querySelector("#login");
const logoutButton = document.querySelector("#logout");

async function refresh() {
  setBusy(true);
  const response = await chrome.runtime.sendMessage({ type: "HOOKLIGHT_AUTH_STATUS" }).catch(() => null);
  setBusy(false);
  if (!response?.ok || !response.data?.authenticated) {
    statusElement.textContent = "Iniciá sesión para usar Hooklight.";
    detailElement.textContent = "El acceso sólo se habilita para organizaciones autorizadas.";
    loginButton.hidden = false;
    logoutButton.hidden = true;
    return;
  }

  const user = response.data.user;
  statusElement.textContent = user.email;
  detailElement.textContent = response.data.analysis_enabled
    ? `Análisis defensivo habilitado para ${user.organization_name}.`
    : "El detector permanecerá desactivado hasta que Hooklight finalice la simulación y la organización contrate su habilitación.";
  loginButton.hidden = true;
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
}

refresh();
