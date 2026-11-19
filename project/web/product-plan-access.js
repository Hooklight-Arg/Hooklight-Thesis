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
  const guardStatus = document.querySelector('[data-guard-access]');
  const academyStatus = document.querySelector('[data-academy-access]');

  let token = sessionStorage.getItem(key);
  let session = null;
  let epoch = 0;
  let passwordEnabled = false;
  let busy = false;

  const dialog = document.createElement('dialog');
  dialog.id = 'product-account-dialog';
  dialog.className = 'product-account-dialog';
  dialog.setAttribute('aria-labelledby', 'product-account-title');
  dialog.innerHTML = `
    <div class="product-account-heading">
      <h2 id="product-account-title">Iniciar sesión</h2>
      <button type="button" data-account-close class="product-account-close" aria-label="Cerrar" autofocus>×</button>
    </div>
    <form data-account-login hidden>
      <label>Correo <input name="email" type="email" required autocomplete="username"></label>
      <label>Contraseña <input name="password" type="password" required autocomplete="current-password"></label>
      <button type="submit" class="button button-primary">Ingresar</button>
    </form>
    <div data-account-details hidden>
      <p class="product-account-email" data-account-email></p>
      <dl>
        <div><dt>Cuenta activa</dt><dd data-account-active></dd></div>
        <div><dt>Tu plan</dt><dd data-account-plan></dd></div>
      </dl>
      <label data-account-picker hidden>Cambiar de cuenta <select data-account-context></select></label>
      <button type="button" class="product-account-logout" data-account-logout>Cerrar sesión</button>
    </div>
    <p data-account-feedback class="product-account-feedback" role="status">Consultando el acceso…</p>
    <p class="product-account-legal"><a href="/privacidad.html">Política de privacidad</a> · <a href="/terminos.html">Términos de uso</a></p>
  `;
  document.body.append(dialog);

  const select = dialog.querySelector('[data-account-context]');
  const form = dialog.querySelector('form');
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
    trigger.textContent = user ? initials(user.email) : 'Iniciar sesión';
    trigger.classList.toggle('is-signed-in', Boolean(user));
    trigger.setAttribute('aria-label', user ? 'Mi cuenta (' + user.email + ')' : 'Iniciar sesión');
    dialog.querySelector('h2').textContent = user ? 'Mi cuenta' : 'Iniciar sesión';
    form.hidden = Boolean(user) || !passwordEnabled;
    dialog.querySelector('[data-account-details]').hidden = !user;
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
    showStatus(guardStatus);
    const academyCopy = session?.ent.products.includes('academy')
      ? 'Tu plan: ' + plan + ' · Podés practicar con Academy.'
      : 'Tu plan actual no incluye Academy.';
    showStatus(academyStatus, user ? academyCopy : '');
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

  async function showGuardStatus() {
    if (!guardStatus || !session) return;
    const version = epoch;
    try {
      const status = await call('/v1/guard/status');
      confirmCurrent(version);
      let copy = 'Tu cuenta no tiene acceso a Guard.';
      if (status.available) copy = 'Guard está activo para tu cuenta.';
      else if (status.campaign_active) copy = 'Guard está en pausa mientras tu organización realiza una simulación.';
      showStatus(guardStatus, copy);
    } catch {
      if (version === epoch) showStatus(guardStatus, 'Por ahora no pudimos confirmar si Guard está disponible.');
    }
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
    void showGuardStatus();
  }

  function setBusy(value) {
    busy = value;
    for (const control of [select, logout, supportBack, form.elements.email, form.elements.password, form.querySelector('button')]) {
      control.disabled = value;
    }
  }

  const ready = (async () => {
    try {
      const capabilities = await call('/v1/auth/capabilities', {}, null);
      passwordEnabled = capabilities.local_login_enabled;
      feedback.textContent = passwordEnabled ? '' : 'Si necesitás acceder con tu cuenta, escribinos.';
    } catch {
      feedback.textContent = 'No pudimos comprobar el acceso. Volvé a cargar la página.';
    }
    if (token) {
      try {
        await refreshSession();
        feedback.textContent = '';
        return;
      } catch (error) {
        if (token) feedback.textContent = 'No pudimos recuperar tu sesión. Volvé a ingresar.';
      }
    }
    render();
  })();

  trigger.addEventListener('click', () => {
    if (!dialog.open) dialog.showModal();
    trigger.setAttribute('aria-expanded', 'true');
    if (!form.hidden && !busy) form.elements.email.focus();
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    trigger.setAttribute('aria-expanded', 'false');
    form.elements.password.value = '';
    trigger.focus();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!passwordEnabled || busy) return;
    const { email, password } = form.elements;
    setBusy(true);
    feedback.textContent = 'Ingresando…';
    try {
      const body = JSON.stringify({ email: email.value, password: password.value, context: 'products' });
      const result = await call('/v1/auth/local-login', { method: 'POST', body }, null);
      writeToken(result.access_token);
      await refreshSession();
      changeProductContext();
      feedback.textContent = '';
      if (dialog.open) close.focus();
    } catch (error) {
      if (error.status === 401) feedback.textContent = 'Correo o contraseña incorrectos.';
      else if (error.status === 403) feedback.textContent = 'Tu cuenta no tiene acceso desde esta página.';
      else if (error.status === 429) feedback.textContent = 'Hiciste varios intentos. Esperá un momento antes de volver a probar.';
      else feedback.textContent = 'No pudimos iniciar sesión. Volvé a intentar.';
    } finally {
      password.value = '';
      setBusy(false);
    }
  });

  async function switchAccount(value) {
    if (!session || busy || !value || value === activeContext(session.user)) return;
    const context = value === 'internal' ? 'internal-products' : value === 'personal' ? 'personal' : null;
    const route = context ? '/v1/auth/context/' + context
      : session.contexts.internal ? '/v1/auth/context/team-support' : '/v1/auth/organization';
    setBusy(true);
    feedback.textContent = 'Cambiando de cuenta…';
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
      if (!session) changeProductContext();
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
  logout.addEventListener('click', () => {
    forgetSession();
    feedback.textContent = '';
    dialog.close();
  });

  window.HooklightProductAccess = {
    ready,
    state: () => ({ user: session?.user || null, ent: session?.ent || null }),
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
