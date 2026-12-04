/* The header and product pages share the same account for this browser tab. */
(() => {
  const trigger = document.querySelector('[data-product-access]');
  if (!trigger) return;
  trigger.setAttribute('aria-expanded', 'false');

  const splitOrigin = ['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765';
  const base = document.querySelector('meta[name=hooklight-api-base]')?.content ||
    (splitOrigin ? 'http://127.0.0.1:8010' : location.origin);
  const key = 'hooklight_product_token';
  const internalId = '5241b34f-8cf7-5b66-8066-86ea741e0280';

  let token = sessionStorage.getItem(key);
  let session = null;
  let checkingAccess = Boolean(token || location.hash.startsWith('#account-sso'));
  let epoch = 0;
  let passwordEnabled = false;
  let capabilities = {};
  let busy = false;
  let mode = 'login';
  let destination = '/';
  let accountOpener = trigger;
  let guardConnection;
  const providers = {google: 'Google', microsoft: 'Microsoft'};
  const currentPage = () => location.pathname + (document.body.hasAttribute('data-subscription-page') ? location.search : '') + location.hash;
  const safePath = value => {
    if (typeof value !== 'string') return '/';
    let target;
    try { target = new URL(value, location.origin); } catch { return '/'; }
    if (window.HooklightPlanState && target.origin === location.origin && /^\/planes\/?$/.test(target.pathname)) {
      return window.HooklightPlanState.href(window.HooklightPlanState.read(target));
    }
    return /^\/(?!\/)[a-z0-9/._-]*(?:#[a-z0-9_-]+)?$/i.test(value) ? value : '/';
  };

  const navLogout = document.createElement('button');
  navLogout.className = 'nav-account nav-logout';
  navLogout.type = 'button';
  navLogout.textContent = 'Salir';
  navLogout.hidden = true;
  trigger.after(navLogout);

  const dialog = document.createElement('dialog');
  dialog.id = 'product-account-dialog';
  dialog.className = 'product-account-dialog';
  dialog.setAttribute('aria-labelledby', 'product-account-title');
  dialog.innerHTML = `
    <div class="product-account-heading">
      <h2 id="product-account-title">Tu cuenta Hooklight</h2>
      <button type="button" data-account-close class="product-account-close" aria-label="Cerrar" autofocus>×</button>
    </div>
    <div class="product-account-tabs" role="tablist" aria-label="Acceso a Hooklight" hidden>
      <button type="button" id="product-signup-tab" role="tab" aria-controls="product-signup" data-tab="signup">Crear cuenta</button>
      <button type="button" id="product-login-tab" role="tab" aria-controls="product-login" data-tab="login">Iniciar sesión</button>
    </div>
    <p data-account-feedback class="product-account-feedback" role="status">Consultando el acceso…</p>
    <div id="product-signup" role="tabpanel" aria-labelledby="product-signup-tab" hidden></div>
    <div id="product-login" role="tabpanel" aria-labelledby="product-login-tab" hidden></div>
    <div data-account-entry>
      <p class="product-account-intro"></p>
      <div data-account-referral data-referral-fields hidden>
        <label>Código de Partner (opcional)<input name="referral_code" maxlength="64" pattern="[Hh][Ll]-[A-Fa-f0-9]{20}" autocomplete="off" placeholder="HL-…"></label>
        <p data-referral-status role="status"></p>
      </div>
      <div class="product-account-providers" aria-label="Acceso con otra cuenta">
        <button type="button" data-provider="google" hidden disabled>
          <img src="/assets/sso/google.svg" alt="" width="20" height="20">
          <span>Continuar con Google</span>
        </button>
        <button type="button" data-provider="microsoft" hidden disabled>
          <img src="/assets/sso/microsoft.svg" alt="" width="21" height="21">
          <span>Continuar con Microsoft <span class="account-microsoft-accounts">Outlook / Hotmail</span></span>
        </button>
      </div>
      <p class="product-account-divider" data-email-divider>o con tu correo</p>
      <h3 class="product-account-email-title" data-email-title hidden>Crear cuenta con correo y contraseña</h3>
      <p class="product-account-email-help" data-signup-unavailable hidden>El registro no está disponible ahora. Volvé a intentar más tarde.</p>
      <form data-account-login hidden>
        <label>Correo electrónico <input name="email" type="email" required autocomplete="username" maxlength="254"></label>
        <label data-login-password>Contraseña <input name="password" type="password" autocomplete="current-password" maxlength="128"></label>
        <p class="product-account-email-help" data-signup-help hidden>Primero verificá tu correo. Después elegís tu contraseña y activás la cuenta.</p>
        <button type="submit" class="button button-primary">Ingresar</button>
      </form>
      <button type="button" class="product-account-link" data-account-forgot hidden>¿Olvidaste tu contraseña?</button>
    </div>
    <section data-account-step hidden>
      <p data-step-copy class="product-account-intro"></p>
      <form data-step-form hidden></form>
      <button type="button" class="product-account-link" data-account-back>Volver a iniciar sesión</button>
    </section>
    <div data-account-details hidden>
      <p class="product-account-email" data-account-email></p>
      <dl>
        <div><dt>Cuenta activa</dt><dd data-account-active></dd></div>
        <div><dt>Tu plan</dt><dd data-account-plan></dd></div>
      </dl>
      <label data-account-picker hidden>Cambiar de cuenta <select data-account-context></select></label>
      <button type="button" class="product-account-logout" data-account-logout>Salir</button>
    </div>
    <p class="product-account-legal"><a href="/privacidad.html">Política de privacidad</a> · <a href="/terminos.html">Términos de uso</a></p>
  `;
  document.body.append(dialog);
  window.HooklightReferral?.bind(dialog.querySelector('[data-account-referral]'));

  const select = dialog.querySelector('[data-account-context]');
  const form = dialog.querySelector('[data-account-login]');
  const entry = dialog.querySelector('[data-account-entry]');
  const tablist = dialog.querySelector('[role=tablist]');
  const tabs = [...tablist.querySelectorAll('button')];
  const panels = [...dialog.querySelectorAll('[role=tabpanel]')];
  const step = dialog.querySelector('[data-account-step]');
  const stepForm = dialog.querySelector('[data-step-form]');
  const forgot = dialog.querySelector('[data-account-forgot]');
  const close = dialog.querySelector('[data-account-close]');
  const logout = dialog.querySelector('[data-account-logout]');
  const feedback = dialog.querySelector('[data-account-feedback]');

  const support = document.createElement('aside');
  support.className = 'team-support-banner section-shell';
  support.hidden = true;
  support.innerHTML = '<span aria-hidden="true">⚠</span><strong role="status"></strong><button type="button">Volver a Equipo Hooklight</button>';
  document.querySelector('main').prepend(support);
  const supportBack = support.querySelector('button');

  const showStatus = (element, copy = '') => {
    if (!element) return;
    element.textContent = copy;
    element.hidden = !copy;
  };

  function changeProductContext() {
    window.dispatchEvent(new Event('hooklight-product-context'));
  }

  function writeToken(value) {
    token = value;
    epoch++;
    if (value) sessionStorage.setItem(key, value);
    else sessionStorage.removeItem(key);
  }

  function forgetSession() {
    writeToken(null);
    session = null;
    render();
    changeProductContext();
  }

  function confirmCurrent(version) {
    if (version !== epoch) throw new DOMException('La cuenta cambió.', 'AbortError');
  }

  async function call(path, options = {}, accessToken = token) {
    const version = epoch;
    const headers = {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: 'Bearer ' + accessToken } : {}),
      ...options.headers,
    };
    const response = await fetch(base + path, { ...options, headers });
    const value = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401 && accessToken && accessToken === token && version === epoch) {
        forgetSession();
        feedback.textContent = 'Tu sesión venció. Volvé a ingresar.';
        throw new Error(feedback.textContent);
      }
      throw Object.assign(new Error(typeof value.detail === 'string' ? value.detail : 'No se pudo completar la solicitud.'), {
        status: response.status,
      });
    }
    return value;
  }

  function initials(email) {
    const parts = email.split('@', 1)[0].match(/\p{L}[\p{L}\p{N}]*/gu) || [];
    return (parts.length > 1 ? parts[0][0] + parts[1][0] : parts[0]?.slice(0, 2) || 'MI')
      .toLocaleUpperCase('es-AR');
  }

  function render() {
    const user = session?.user;
    const plan = session?.ent.plan?.name;
    trigger.textContent = checkingAccess ? 'Comprobando tu acceso…' : user ? initials(user.email) : 'Iniciar sesión / Registrate';
    trigger.classList.toggle('is-signed-in', Boolean(user));
    trigger.title = user?.email || '';
    trigger.setAttribute('aria-label', checkingAccess ? 'Comprobando tu acceso' : user ? 'Mi cuenta (' + user.email + ')' : 'Iniciar sesión / Registrate');
    trigger.setAttribute('aria-busy', String(checkingAccess));
    navLogout.hidden = !user;
    renderEntry();
    dialog.querySelector('[data-account-details]').hidden = !user || !step.hidden;
    dialog.querySelector('[data-account-email]').textContent = user?.email || '';
    dialog.querySelector('[data-account-active]').textContent = user?.organization_name || 'Mi cuenta personal';
    dialog.querySelector('[data-account-plan]').textContent = plan || 'Sin plan activo';

    const options = session ? buildOptions(session.user, session.contexts) : [];
    select.replaceChildren();
    for (const [id, name] of options) select.add(new Option(name, id));
    if (user) select.value = activeContext(user);
    dialog.querySelector('[data-account-picker]').hidden = options.length < 2;

    support.hidden = !user?.support;
    support.querySelector('strong').textContent = user?.support
      ? 'Modo soporte · Estás viendo el plan de ' + user.organization_name + ' · Tu uso no descuenta ni cuenta para el cliente'
      : '';
  }

  function activeContext(user) {
    if (user.organization_id === internalId) return 'internal';
    return user.organization_id || 'personal';
  }

  function buildOptions(user, contexts) {
    const options = [];
    if (contexts.internal) options.push(['internal', contexts.team_name]);
    if (contexts.personal && !contexts.internal) options.push(['personal', 'Mi cuenta personal']);
    for (const org of contexts.organizations) {
      if (org.organization_id !== internalId) options.push([org.organization_id, org.organization_name]);
    }
    const current = activeContext(user);
    if (!options.some(([id]) => id === current)) {
      options.unshift([current, user.organization_name || 'Mi cuenta personal']);
    }
    return options;
  }

  async function refreshSession() {
    let version = epoch;
    let user = await call('/v1/auth/me');
    const contexts = await call('/v1/subscriber/contexts');
    confirmCurrent(version);

    if (contexts.internal && !user.support && user.organization_id !== internalId) {
      const result = await call('/v1/auth/context/internal-products', { method: 'POST' });
      confirmCurrent(version);
      writeToken(result.access_token);
      version = epoch;
      user = await call('/v1/auth/me');
    }
    const ent = await call('/v1/entitlements/me');
    confirmCurrent(version);
    session = { user, ent, contexts };
    render();
  }

  function setBusy(value) {
    busy = value;
    for (const control of [...dialog.querySelectorAll('input, button:not([data-account-close]), select'), navLogout, supportBack]) {
      control.disabled = value;
    }
    if (!value) renderEntry();
  }

  function renderEntry() {
    dialog.setAttribute('aria-busy', String(checkingAccess));
    entry.hidden = checkingAccess;
    if (checkingAccess) {
      dialog.querySelector('h2').textContent = 'Comprobando tu acceso…';
      tablist.hidden = true;
      for (const panel of panels) panel.hidden = true;
      step.hidden = true;
      dialog.querySelector('[data-account-details]').hidden = true;
      feedback.textContent = 'Esperá un momento mientras abrimos tu sesión.';
      return;
    }
    const isTab = mode === 'login' || mode === 'signup';
    const signedIn = Boolean(session);
    const signup = mode === 'signup';
    const referralFlow = Boolean(window.HooklightReferral?.code()) || location.pathname.endsWith('/partner.html') || accountOpener?.hasAttribute('data-partner-signup');
    dialog.querySelector('[data-account-referral]').hidden = !signup || signedIn || !referralFlow;
    dialog.querySelector('h2').textContent = isTab
      ? (signedIn ? 'Mi cuenta' : 'Tu cuenta Hooklight')
      : step.dataset.title;
    step.hidden = isTab;
    tablist.hidden = !isTab || signedIn;
    for (const [index, tab] of tabs.entries()) {
      const selected = isTab && tab.dataset.tab === mode;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      panels[index].hidden = !selected || signedIn;
      if (selected && entry.parentNode !== panels[index]) panels[index].append(entry);
    }
    const choices = entry.querySelector('[aria-label="Acceso con otra cuenta"]');
    choices.hidden = !Object.keys(providers).some(provider => capabilities.providers?.[provider]);
    for (const button of choices.querySelectorAll('button')) {
      const available = Boolean(capabilities.providers?.[button.dataset.provider]);
      button.hidden = !available;
      button.disabled = busy || !available;
      button.title = available ? '' : 'Todavía no disponible';
    }
    entry.querySelector('.product-account-intro').textContent = signup
      ? 'Empezá con el plan Gratis.' : 'Ingresá con el método que usaste al crear tu cuenta.';
    const emailAvailable = signup ? capabilities.email_signup : capabilities.email_login || passwordEnabled;
    form.hidden = !emailAvailable;
    entry.querySelector('[data-email-title]').hidden = !signup || !emailAvailable;
    // Si hay un proveedor para crear la cuenta, no se anuncia lo que falta: queda una sola indicación.
    const unavailable = entry.querySelector('[data-signup-unavailable]');
    unavailable.hidden = !signup || emailAvailable || !choices.hidden;
    unavailable.textContent = 'El registro no está disponible ahora. Volvé a intentar más tarde.';
    for (const control of form.querySelectorAll('input, button')) control.disabled = busy || !emailAvailable;
    form.querySelector('[data-signup-help]').hidden = !signup;
    entry.querySelector('[data-email-divider]').hidden = !emailAvailable || choices.hidden;
    form.querySelector('[data-login-password]').hidden = signup;
    form.elements.password.required = !signup;
    form.querySelector('button').textContent = signup ? 'Enviar enlace de verificación' : 'Iniciar sesión';
    forgot.hidden = signup || !capabilities.email_signup;
  }

  function showTab(tab, message = '', focus = true) {
    mode = tab;
    stepForm.replaceChildren();
    form.elements.password.value = '';
    feedback.textContent = message;
    render();
    if (focus && !session && !checkingAccess) dialog.querySelector('[data-tab="' + tab + '"]').focus();
  }

  function showStep(title, copy, fields = '', action = null) {
    mode = 'step';
    step.dataset.title = title;
    step.querySelector('[data-step-copy]').textContent = copy;
    stepForm.innerHTML = fields;
    stepForm.hidden = !action;
    stepForm.onsubmit = action ? event => {
      event.preventDefault();
      if (!busy) {
        const data = new FormData(stepForm);
        void perform(() => action(data));
      }
    } : null;
    feedback.textContent = '';
    render();
    if (!busy) (stepForm.querySelector('input, button') || close).focus();
  }

  function openAccount(tab = 'login', target = currentPage(), opener = trigger) {
    destination = safePath(target);
    if (!dialog.open) {
      accountOpener = opener;
      dialog.showModal();
      accountOpener.setAttribute('aria-expanded', 'true');
    }
    showTab(tab);
  }

  let focusAfter = null;
  const focusWhenReady = element => { if (busy) focusAfter = element; else element.focus(); };

  async function perform(action) {
    setBusy(true);
    feedback.textContent = checkingAccess ? 'Esperá un momento mientras abrimos tu sesión.' : 'Un momento…';
    try {
      await action();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      setBusy(false);
      // Los botones vuelven a estar activos recién acá: el foco pedido durante la espera se aplica ahora.
      if (focusAfter && dialog.open && !focusAfter.hidden) focusAfter.focus();
      focusAfter = null;
      handleAccountHash();
      if (mode === 'step' && dialog.open && !dialog.contains(document.activeElement)) {
        (stepForm.querySelector('input, button') || close).focus();
      }
    }
  }

  const postAccount = (path, body) => call('/v1/auth/account' + path,
    { method: 'POST', body: JSON.stringify(body) }, null);
  const postRecovery = (path, body) => call('/v1/password-recovery/account/' + path,
    { method: 'POST', body: JSON.stringify(body) }, null);
  const emailField = '<label>Correo electrónico <input name="email" type="email" required autocomplete="username" maxlength="254"></label>';
  const passwordFields = `
    <label>Nueva contraseña <input name="password" type="password" required autocomplete="new-password" minlength="8" maxlength="128" aria-describedby="account-password-rule"></label>
    <small id="account-password-rule">Al menos 8 caracteres, con letras y números.</small>
    <label>Confirmá tu contraseña <input name="confirmation" type="password" required autocomplete="new-password" minlength="8" maxlength="128"></label>
  `;
  const submitButton = text => '<button type="submit" class="button button-primary">' + text + '</button>';

  async function acceptSession(result, target) {
    writeToken(result.access_token);
    await refreshSession();
    checkingAccess = false;
    render();
    changeProductContext();
    if (guardConnection) {
      showGuardConnect();
      return;
    }
    if (dialog.open) dialog.close();
    target = safePath(target);
    if (target !== currentPage()) location.assign(target);
    else if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }

  function guidance(result) {
    if (result.return_to) destination = safePath(result.return_to);
    if (result.status === 'collision') {
      const method = providers[result.method];
      const copy = result.different_account ? 'Ya tenés cuenta. Iniciá sesión con la cuenta de ' + method + ' que usaste al registrarte.'
        : method ? 'Ya tenés cuenta. Iniciá sesión con ' + method + '.'
        : result.method === 'email' ? 'Ya tenés cuenta. Iniciá sesión con tu correo y contraseña.'
        : 'Ya tenés cuenta. Ingresá con tu método de acceso original.';
      showTab('login', copy);
      if (method && capabilities.providers?.[result.method]) focusWhenReady(entry.querySelector('[data-provider="' + result.method + '"]'));
      else if (result.method === 'email' && !form.hidden) focusWhenReady(form.elements.email);
    } else if (result.status === 'use_signup') {
      const method = providers[result.method];
      const available = method && capabilities.providers?.[result.method];
      showTab('signup', method
        ? 'Esa cuenta de ' + method + ' todavía no está registrada.' + (available ? ' Tocá «Continuar con ' + method + '» para crearla.' : '')
        : 'Esa cuenta todavía no está registrada. Elegí cómo crearla.', false);
      if (available) focusWhenReady(entry.querySelector('[data-provider="' + result.method + '"]'));
    } else if (result.status === 'use_login') {
      showTab('login', 'Tu cuenta ya está activa. Iniciá sesión con tu proveedor.');
    } else if (result.status === 'unavailable') {
      showTab('login', 'Esta cuenta no está disponible. Consultá con soporte.');
    } else {
      showTab('login', 'No pudimos completar el acceso con el proveedor. Volvé a intentar.');
    }
  }

  function showInbox(message) {
    showStep('Revisá tu correo', message);
  }

  function showRecovery() {
    const email = form.elements.email.value;
    showStep('Recuperá tu contraseña', 'Te enviaremos un enlace para elegir una nueva contraseña.',
      emailField + submitButton('Enviar enlace de recuperación'), async data => {
        const result = await postRecovery('request', { email: data.get('email') });
        showInbox(result.message);
      });
    stepForm.elements.email.value = email;
  }

  function localProof(state) {
    const key = 'hooklight-account-proof:' + state;
    try {
      const proof = JSON.parse(localStorage.getItem(key));
      return proof?.expires > Date.now() ? proof.verifier : null;
    } catch {
      return null;
    }
  }

  function forgetProof(state) {
    if (state) localStorage.removeItem('hooklight-account-proof:' + state);
  }

  async function launchProvider(provider) {
    if (!providers[provider] || !capabilities.providers?.[provider]) return;
    const referralInput = dialog.querySelector('[name=referral_code]');
    if (mode === 'signup' && !referralInput.reportValidity()) return;
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    const verifier = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
    const browser_challenge = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
    const result = await postAccount('/oauth/' + provider + '/start', { browser_challenge, intent: mode, return_to: destination,
      ...(mode === 'signup' && referralInput.value.trim() ? {referral_code:referralInput.value.trim()} : {}) });
    const authorization = new URL(result.authorization_url);
    const origins = { google: 'https://accounts.google.com', microsoft: 'https://login.microsoftonline.com' };
    if (authorization.origin !== origins[provider]) throw new Error('El proveedor de acceso no está disponible.');
    const state = authorization.searchParams.get('state');
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith('hooklight-account-proof:') && !localProof(key.split(':')[1])) localStorage.removeItem(key);
    }
    localStorage.setItem('hooklight-account-proof:' + state, JSON.stringify({ verifier, expires: Date.now() + 4_200_000 }));
    location.assign(authorization.href);
  }

  async function finishProvider(state, email) {
    const verifier = localProof(state);
    if (!verifier) throw new Error('Abrí el acceso en el navegador donde lo iniciaste.');
    const result = await postAccount('/oauth/finish', { token: state, verifier, email });
    if (result.status !== 'signed_in') checkingAccess = false;
    if (result.status === 'email_required') {
      showStep('Confirmá tu correo', 'Verificá la dirección que vas a usar en Hooklight.', emailField + submitButton('Enviar enlace de verificación'),
        data => finishProvider(state, data.get('email')));
      stepForm.elements.email.value = result.email || '';
    } else if (result.status === 'check_inbox') {
      showInbox(result.message);
    } else {
      forgetProof(state);
      if (result.status === 'signed_in') await acceptSession(result, result.return_to);
      else guidance(result);
    }
  }

  async function confirmLink(token, proofState) {
    const body = { token, browser_verifier: proofState ? localProof(proofState) : null };
    const result = await postAccount('/verify/check', body);
    if (result.status !== 'verified') {
      forgetProof(proofState);
      guidance(result);
      return;
    }
    const withPassword = result.provider === 'email';
    showStep('Correo verificado', 'Confirmaste ' + result.email + (withPassword ? '. Elegí una contraseña para activar tu cuenta.' : '. Activá tu cuenta para continuar.'),
      (withPassword ? passwordFields : '') + submitButton('Activar mi cuenta'), async data => {
        const result = await postAccount('/verify/confirm', { ...body, password: data.get('password'), confirmation: data.get('confirmation') });
        forgetProof(proofState);
        if (result.status === 'signed_in') await acceptSession(result, result.return_to);
        else guidance(result);
      });
  }

  async function resetLink(token) {
    await postRecovery('check', { token });
    showStep('Elegí una contraseña nueva', 'Usala la próxima vez que inicies sesión.',
      passwordFields + submitButton('Guardar contraseña'), async data => {
        await postRecovery('change', { token, new_password: data.get('password'), confirmation: data.get('confirmation') });
        const wasSignedIn = Boolean(session);
        if (wasSignedIn) forgetSession();
        showTab('login', 'Contraseña actualizada. Ya podés iniciar sesión.');
      });
  }

  function followAccountLink() {
    const fragment = new URLSearchParams(location.hash.slice(1));
    const capability = fragment.get('account-verify') || fragment.get('account-reset');
    const oauthState = fragment.get('account-sso') || '';
    if (!capability && !oauthState && !fragment.has('account-sso-error')) return;
    history.replaceState(null, '', location.pathname + location.search);
    openAccount();
    if (capability && fragment.has('account-verify')) void perform(() => confirmLink(capability, fragment.get('account-proof')));
    else if (capability) void perform(() => resetLink(capability));
    else if (oauthState) void perform(async () => {
      try { await finishProvider(oauthState); }
      finally { checkingAccess = false; render(); }
    });
    else { checkingAccess = false; guidance({}); }
  }

  function handleAccountHash() {
    if (!busy && location.hash.startsWith('#account-')) followAccountLink();
  }

  function readGuardConnection() {
    const params = new URLSearchParams(location.search);
    const redirect_uri = params.get('guard_redirect');
    const browser_challenge = params.get('guard_challenge');
    const bridgeKey = 'hooklight-guard-connect';
    if (redirect_uri || browser_challenge) {
      params.delete('guard_redirect');
      params.delete('guard_challenge');
      history.replaceState(null, '', location.pathname + (params.size ? '?' + params : '') + location.hash);
      if (/^https:\/\/[a-p]{32}\.chromiumapp\.org\/oidc\/?$/.test(redirect_uri || '') &&
          /^[a-f0-9]{64}$/.test(browser_challenge || '')) {
        sessionStorage.setItem(bridgeKey, JSON.stringify({ redirect_uri, browser_challenge, expires: Date.now() + 600_000 }));
      }
    }
    try {
      const pending = JSON.parse(sessionStorage.getItem(bridgeKey));
      if (pending?.expires > Date.now()) return pending;
    } catch { /* Expired or invalid connection requests can be restarted from Guard. */ }
    sessionStorage.removeItem(bridgeKey);
    return null;
  }

  function showGuardConnect() {
    if (!dialog.open) openAccount();
    const { redirect_uri, browser_challenge } = guardConnection;
    showStep('Conectá tu cuenta con Guard', 'Vas a conectar ' + session.user.email + ' con la extensión de Gmail.',
      submitButton('Conectar Guard'), async () => {
        const result = await call('/v1/auth/account/guard/connect', {
          method: 'POST', body: JSON.stringify({ redirect_uri, browser_challenge }),
        });
        if (!result.redirect_url.startsWith(redirect_uri + '#code=')) throw new Error('La respuesta de Guard no es válida.');
        sessionStorage.removeItem('hooklight-guard-connect');
        location.assign(result.redirect_url);
      });
  }

  const ready = (async () => {
    render();
    try {
      const [account, legacy] = await Promise.allSettled([
        call('/v1/auth/account/capabilities', {}, null), call('/v1/auth/capabilities', {}, null),
      ]);
      capabilities = account.value || {};
      passwordEnabled = Boolean(legacy.value?.local_login_enabled);
      feedback.textContent = account.status === 'rejected' && legacy.status === 'rejected'
        ? 'No pudimos comprobar el acceso. Volvé a cargar la página.' : '';
    } catch { capabilities = {}; }
    if (token) {
      try {
        await refreshSession();
        feedback.textContent = '';
      } catch {
        if (token) feedback.textContent = 'No pudimos recuperar tu sesión. Volvé a ingresar.';
      }
    }
    if (!location.hash.startsWith('#account-sso')) checkingAccess = false;
    render();
    guardConnection = readGuardConnection();
    if (location.hash.startsWith('#account-')) handleAccountHash();
    else if (guardConnection) {
      openAccount();
      if (session) showGuardConnect();
      else feedback.textContent = 'Iniciá sesión para conectar tu cuenta personal con Guard.';
    }
  })();
  window.addEventListener('hashchange', () => { void ready.then(handleAccountHash); });

  trigger.addEventListener('click', () => openAccount());
  document.querySelectorAll('[data-product-signup]').forEach(signupTrigger => {
    signupTrigger.addEventListener('click', () => openAccount('signup', signupTrigger.dataset.productSignup, signupTrigger));
  });
  for (const tab of tabs) tab.addEventListener('click', () => showTab(tab.dataset.tab));
  tablist.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    showTab(event.key === 'Home' ? 'signup' : event.key === 'End' ? 'login' : mode === 'signup' ? 'login' : 'signup');
  });
  forgot.addEventListener('click', showRecovery);
  step.querySelector('[data-account-back]').addEventListener('click', () => showTab('login'));
  entry.querySelectorAll('[data-provider]').forEach(button => button.addEventListener('click', () => {
    if (!busy && !button.hidden && !button.disabled) void perform(() => launchProvider(button.dataset.provider));
  }));
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    accountOpener.setAttribute('aria-expanded', 'false');
    form.elements.password.value = '';
    stepForm.replaceChildren();
    accountOpener.focus();
  });

  form.addEventListener('submit', event => {
    event.preventDefault();
    if (busy) return;
    if (mode === 'signup' ? !capabilities.email_signup : !(capabilities.email_login || passwordEnabled)) return;
    const { email, password } = form.elements;
    void perform(async () => {
      if (mode === 'signup') {
        const referralInput = dialog.querySelector('[name=referral_code]');
        if (!referralInput.reportValidity()) return;
        const result = await postAccount('/register', { email: email.value, return_to: destination,
          ...(referralInput.value.trim() ? {referral_code:referralInput.value.trim()} : {}) });
        showInbox(result.message);
        return;
      }
      const credentials = { email: email.value, password: password.value };
      try {
        let result;
        if (capabilities.email_login) {
          try {
            result = await postAccount('/login', credentials);
          } catch (error) {
            if (error.status !== 401 || !passwordEnabled) throw error;
          }
        }
        if (!result && passwordEnabled) {
          result = await call('/v1/auth/local-login', {
            method: 'POST', body: JSON.stringify({ ...credentials, context: 'products' }),
          }, null);
        }
        if (!result) throw new Error('El acceso por correo no está disponible.');
        await acceptSession(result, destination);
      } finally {
        password.value = '';
      }
    });
  });

  async function switchAccount(value) {
    if (!session || busy || !value || value === activeContext(session.user)) return;
    const context = value === 'internal' ? 'internal-products' : value === 'personal' ? 'personal' : null;
    const route = context ? '/v1/auth/context/' + context
      : session.contexts.internal ? '/v1/auth/context/team-support' : '/v1/auth/organization';
    setBusy(true);
    feedback.textContent = 'Cambiando de cuenta…';
    window.dispatchEvent(new Event('hooklight-product-changing'));
    try {
      const body = context ? undefined : JSON.stringify({ organization_id: value });
      const result = await call(route, { method: 'POST', body });
      writeToken(result.access_token);
      session = null;
      await refreshSession();
      changeProductContext();
      feedback.textContent = 'Cuenta actualizada.';
    } catch (error) {
      render();
      changeProductContext();
      feedback.textContent = error.status === 403
        ? (context ? 'Tu cuenta no tiene acceso a esa opción.' : 'Tu cuenta no puede entrar a esa organización desde este menú.')
        : 'No pudimos cambiar de cuenta. Volvé a intentar.';
    } finally {
      setBusy(false);
      if (dialog.open && !dialog.querySelector('[data-account-picker]').hidden) select.focus();
    }
  }

  select.addEventListener('change', () => switchAccount(select.value));
  supportBack.addEventListener('click', () => switchAccount('internal'));
  function signOut() {
    forgetSession();
    showTab('login', '', false);
    if (dialog.open) dialog.close();
    else trigger.focus();
  }
  logout.addEventListener('click', signOut);
  navLogout.addEventListener('click', signOut);

  window.HooklightProductAccess = {
    ready,
    open: openAccount,
    state: () => ({ user: session?.user || null, ent: session?.ent || null, pending: Boolean(token && !session) }),
    capabilities: () => ({ guard_install_url: capabilities.guard_install_url || null }),
    async refresh() {
      await ready;
      if (token) await refreshSession();
    },
    async read(path, options = {}) {
      await ready;
      const version = epoch;
      if (token && !session) throw new Error('No pudimos comprobar tu cuenta. Volvé a iniciar sesión.');
      const result = await call(path, { ...options, method: 'GET' });
      confirmCurrent(version);
      if (path === '/v1/entitlements/me' && session) {
        session.ent = result;
        render();
      }
      return result;
    },
    async request(path, options = {}) {
      await ready;
      const version = epoch;
      const accessToken = token;
      if (accessToken && !session) throw new Error('No pudimos comprobar tu cuenta. Volvé a iniciar sesión.');
      const product = path.includes('/academy/') ? 'academy' : 'verify';
      const clientSupport = session?.user.support;
      if (product === 'academy' && !session) throw new Error('Iniciá sesión para ver tus prácticas.');
      if (session) {
        const ent = await call('/v1/entitlements/me', {}, accessToken);
        confirmCurrent(version);
        session.ent = ent;
        dialog.querySelector('[data-account-plan]').textContent = ent.plan?.name || 'Sin plan activo';
        if (!ent.products.includes(product)) {
          throw new Error('Tu plan no incluye este producto. Podés elegir otra cuenta desde el menú.');
        }
      }
      if (product === 'academy') path = path.replace('/v1/academy/', '/v1/subscriber/academy/');
      const result = await call(path, options, accessToken);
      confirmCurrent(version);
      if (product === 'verify' && clientSupport) {
        if (path.endsWith('/quota')) return { ...result, support: true };
        if (result.quota) return { ...result, quota: { ...result.quota, support: true } };
      }
      return result;
    },
  };
})();
