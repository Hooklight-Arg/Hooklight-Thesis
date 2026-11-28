importScripts("guard_config.js");

const API_BASE_URL = self.HOOKLIGHT_GUARD_CONFIG.apiBaseUrl;
const SESSION_KEY = "hooklightSession";
const RESULT_KEY = "hooklightLastAnalysis";

// session storage is private to trusted extension contexts. Notify already-open
// Webmail tabs explicitly after login/logout instead of relying on content access.
chrome.storage.onChanged?.addListener((changes, area) => {
  if (area !== "session" || !changes[SESSION_KEY]) return;
  chrome.tabs?.query({url: ["https://mail.google.com/*", "https://outlook.office.com/*", "https://outlook.live.com/*"]}).then(tabs => Promise.all(
    tabs.map(tab => chrome.tabs.sendMessage(tab.id, {type: "HOOKLIGHT_SESSION_CHANGED"}).catch(() => {}))
  )).catch(() => {});
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (["HOOKLIGHT_LOCAL_LOGIN", "HOOKLIGHT_ACCOUNT_LOGIN", "HOOKLIGHT_PRODUCT_CONTEXT"].includes(message?.type)
      && _sender.url !== chrome.runtime.getURL("popup.html")) {
    sendResponse({ok: false, error: "El ingreso solo se permite desde el panel de Guard."});
    return false;
  }
  const handlers = {
    HOOKLIGHT_LOCAL_LOGIN: () => localLogin(message.payload),
    HOOKLIGHT_PRODUCT_CONTEXT: () => productContext(message.payload),
    HOOKLIGHT_AUTH_CAPABILITIES: authCapabilities,
    HOOKLIGHT_AUTH_STATUS: authStatus,
    HOOKLIGHT_LOGIN: login,
    HOOKLIGHT_ACCOUNT_LOGIN: loginWithPublicAccount,
    HOOKLIGHT_LOGOUT: logout,
    HOOKLIGHT_ANALYZE_EMAIL: () => analyzeEmail(message.payload),
  };
  const handler = handlers[message?.type];
  if (!handler) return false;

  handler()
    .then((data) => sendResponse({ ok: true, data }))
    .catch((error) => sendResponse({ ok: false, network_error: error instanceof TypeError,
      error: error.message || "No se pudo completar la solicitud." }));
  return true;
});

async function authCapabilities() {
  const [response, account] = await Promise.all([
    fetch(`${API_BASE_URL}/auth/capabilities`),
    fetch(`${API_BASE_URL}/auth/account/capabilities`).then(result => result.ok ? result.json() : null).catch(() => null),
  ]);
  if (!response.ok) throw new Error("No se pudo comprobar el acceso de Guard.");
  return { ...(await response.json()), guard_web_origin: account?.guard_web_origin };
}

async function localLogin(payload) {
  const capabilities = await authCapabilities();
  if (capabilities.environment !== "local" || !capabilities.local_login_enabled) throw new Error("El ingreso LOCAL no esta habilitado.");
  const response = await fetch(`${API_BASE_URL}/auth/local-login`, {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({email: payload.email, password: payload.password, context: "products"}),
  });
  const exchange = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(exchange.detail || "No se pudo ingresar.");
  await chrome.storage.session.remove(RESULT_KEY);
  await chrome.storage.session.set({[SESSION_KEY]: {
    access_token: exchange.access_token, expires_at: Date.now() + exchange.expires_in * 1000, user: exchange.user,
  }});
  return authStatus();
}

async function authStatus() {
  const session = await readSession();
  if (!session) return { authenticated: false, available: false, permission_enabled: false, campaign_active: false };
  const guard = await fetchGuardStatus(session);
  const contexts = ["platform_admin","campaign_manager","approver","analyst"].includes(session.user.role) ? await fetch(`${API_BASE_URL}/subscriber/contexts`, {
    headers: {Authorization: `Bearer ${session.access_token}`},
  }).then(response => response.ok ? response.json() : null) : null;
  return {
    authenticated: true,
    ...guard,
    user: session.user,
    contexts,
    last_analysis: guard.available ? (await chrome.storage.session.get(RESULT_KEY))[RESULT_KEY] || null : null,
  };
}

async function productContext(value) {
  const session = await readSession();
  if (!session) throw new Error("Volvé a iniciar sesión.");
  const internal = value === "internal";
  const response = await fetch(`${API_BASE_URL}${internal ? "/auth/context/internal-products" : "/auth/context/team-support"}`, {
    method: "POST", headers: {Authorization: `Bearer ${session.access_token}`, "Content-Type": "application/json"},
    body: internal ? undefined : JSON.stringify({organization_id: value}),
  });
  const exchange = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(exchange.detail || "No se pudo cambiar de cuenta.");
  await chrome.storage.session.remove(RESULT_KEY);
  await chrome.storage.session.set({[SESSION_KEY]: {
    access_token: exchange.access_token, expires_at: Date.now() + exchange.expires_in * 1000, user: exchange.user,
  }});
  return authStatus();
}

async function login() {
  const configResponse = await fetch(`${API_BASE_URL}/auth/config`, { method: "GET" });
  if (!configResponse.ok) throw new Error(`No se pudo iniciar sesión (HTTP ${configResponse.status}).`);
  const config = await configResponse.json();

  const redirectUri = chrome.identity.getRedirectURL("oidc");
  const state = randomBase64Url(32);
  const verifier = randomBase64Url(64);
  const challenge = await sha256Base64Url(verifier);
  const authorizationUrl = new URL(config.authorization_endpoint);
  authorizationUrl.searchParams.set("response_type", "code");
  authorizationUrl.searchParams.set("client_id", config.client_id);
  authorizationUrl.searchParams.set("redirect_uri", redirectUri);
  authorizationUrl.searchParams.set("scope", config.scope);
  authorizationUrl.searchParams.set("state", state);
  authorizationUrl.searchParams.set("code_challenge", challenge);
  authorizationUrl.searchParams.set("code_challenge_method", "S256");

  const finalUrl = await chrome.identity.launchWebAuthFlow({
    url: authorizationUrl.toString(),
    interactive: true,
  });
  if (!finalUrl) throw new Error("El proveedor de identidad no completó el inicio de sesión.");

  const callback = new URL(finalUrl);
  if (callback.searchParams.get("state") !== state) throw new Error("La respuesta de inicio de sesión no es válida.");
  if (callback.searchParams.get("error")) throw new Error("El inicio de sesión fue rechazado.");
  const code = callback.searchParams.get("code");
  if (!code) throw new Error("El proveedor de identidad no devolvió una autorización.");

  const exchangeResponse = await fetch(`${API_BASE_URL}/auth/exchange`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, code_verifier: verifier, redirect_uri: redirectUri, context: "products" }),
  });
  const exchange = await exchangeResponse.json().catch(() => ({}));
  if (!exchangeResponse.ok) throw new Error(exchange.detail || "Hooklight no autorizó esta cuenta.");
  return saveLogin(exchange);
}

async function loginWithPublicAccount() {
  const capabilities = await authCapabilities();
  if (!capabilities.guard_web_origin) throw new Error("El acceso con una cuenta personal no está disponible.");
  const redirectUri = chrome.identity.getRedirectURL("oidc");
  const verifier = randomBase64Url(32);
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  const challenge = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
  const url = new URL("/soluciones/guard.html", capabilities.guard_web_origin);
  url.searchParams.set("guard_redirect", redirectUri);
  url.searchParams.set("guard_challenge", challenge);
  const finalUrl = await chrome.identity.launchWebAuthFlow({ url: url.href, interactive: true });
  const callback = finalUrl && new URL(finalUrl);
  if (!callback || callback.href.split("#")[0] !== redirectUri) throw new Error("La respuesta de Guard no es válida.");
  const code = new URLSearchParams(callback.hash.slice(1)).get("code");
  if (!code) throw new Error("Hooklight no autorizó esta cuenta.");
  const response = await fetch(`${API_BASE_URL}/auth/account/guard/redeem`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: code, verifier, redirect_uri: redirectUri }),
  });
  const exchange = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(exchange.detail || "Hooklight no autorizó esta cuenta.");
  return saveLogin(exchange);
}

async function saveLogin(exchange) {
  const session = {
    access_token: exchange.access_token,
    expires_at: Date.now() + Number(exchange.expires_in || 0) * 1000,
    user: exchange.user,
  };
  await chrome.storage.session.remove(RESULT_KEY);
  await chrome.storage.session.set({ [SESSION_KEY]: session });
  return authStatus();
}

async function logout() {
  await chrome.storage.session.remove(SESSION_KEY);
  await chrome.storage.session.remove(RESULT_KEY);
  return { authenticated: false, available: false, permission_enabled: false, campaign_active: false };
}

async function analyzeEmail(payload) {
  const session = await readSession();
  if (!session) throw new Error("Iniciá sesión en la extensión de Hooklight.");
  const guard = await fetchGuardStatus(session);
  if (!guard.available) throw new Error(guard.blocked_reason || "Guard no está disponible.");

  const response = await fetch(`${API_BASE_URL}/emails/analyze`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${session.access_token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (response.status === 401) {
    await chrome.storage.session.remove(SESSION_KEY);
    await chrome.storage.session.remove(RESULT_KEY);
    throw new Error("La sesión venció. Volvé a iniciar sesión en Hooklight.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Hooklight respondió HTTP ${response.status}.`);
  if ((await readSession())?.access_token !== session.access_token) throw new Error('La cuenta cambió durante el análisis. Vuelva a analizar el correo.');
  // The popup retains only this in-memory session summary, never message text,
  // sender, subject, URLs, attachments or detailed evidence.
  await chrome.storage.session.set({[RESULT_KEY]: {
    risk_level: body.risk_level, risk_score: body.risk_score, suggested_action: body.suggested_action,
  }});
  return body;
}

async function fetchGuardStatus(session) {
  const response = await fetch(`${API_BASE_URL}/guard/status`, {
    method: "GET",
    headers: { "Authorization": `Bearer ${session.access_token}` },
  });
  if (response.status === 401) {
    await chrome.storage.session.remove(SESSION_KEY);
    await chrome.storage.session.remove(RESULT_KEY);
    throw new Error("La sesión venció. Volvé a iniciar sesión en Hooklight.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "No se pudo comprobar el permiso de Guard.");
  return body;
}

async function readSession() {
  const stored = await chrome.storage.session.get(SESSION_KEY);
  const session = stored[SESSION_KEY];
  if (!session?.access_token || Number(session.expires_at || 0) <= Date.now() + 10000) {
    await chrome.storage.session.remove(SESSION_KEY);
    await chrome.storage.session.remove(RESULT_KEY);
    return null;
  }
  return session;
}

function randomBase64Url(size) {
  const bytes = crypto.getRandomValues(new Uint8Array(size));
  return bytesToBase64Url(bytes);
}

async function sha256Base64Url(value) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return bytesToBase64Url(new Uint8Array(digest));
}

function bytesToBase64Url(bytes) {
  let binary = "";
  bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}
