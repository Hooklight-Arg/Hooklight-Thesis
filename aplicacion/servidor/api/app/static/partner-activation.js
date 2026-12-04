/* B4 · Activación de la cuenta del administrador de un partner nuevo.
   Misma tarjeta y mismo flujo que el recupero de contraseña de Partner; el token llega en el
   fragmento (#token=…) y se saca de la barra apenas se lee. */
(() => {
  const $ = selector => document.querySelector(selector);
  const match = location.hash.match(/token=([A-Za-z0-9_-]{43})/);
  const token = match && match[1];
  if (match) history.replaceState({}, '', location.pathname);

  const css = document.createElement('link');
  css.rel = 'stylesheet'; css.href = '/partner/partner.css';
  document.head.append(css);

  const themeKey = 'hooklight_partner_theme';
  const read = () => { try { return localStorage.getItem(themeKey); } catch (_) { return null; } };
  const setTheme = theme => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(themeKey, theme); } catch (_) { /* sin almacenamiento */ }
    $('#theme').textContent = theme === 'dark' ? 'Activar tema claro' : 'Activar tema oscuro';
  };
  setTheme(read() || 'light');
  $('#theme').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');

  async function post(action, data) {
    const response = await fetch('/v1/partner-enrollment/activation/' + action, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data),
      referrerPolicy: 'no-referrer', cache: 'no-store'});
    let result = null;
    try { result = await response.json(); } catch (_) { /* sin cuerpo */ }
    if (!response.ok) {
      const error = new Error(result && typeof result.detail === 'string' ? result.detail : 'Revisá los datos e intentá nuevamente.');
      error.status = response.status;
      throw error;
    }
    return result;
  }

  // Ojito para mostrar u ocultar la contraseña (mismo ícono que el login de Partner).
  const EYE = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path data-password-slash d="m3 3 18 18" hidden/></svg>';
  const revealers = [];
  document.querySelectorAll('input[data-reveal]').forEach(input => {
    const wrap = document.createElement('div');
    wrap.className = 'password-field'; wrap.style.position = 'relative';
    input.before(wrap); wrap.append(input);
    input.style.width = '100%'; input.style.paddingRight = '50px';
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'password-toggle'; button.innerHTML = EYE;
    button.style.cssText = 'position:absolute;right:3px;top:50%;transform:translateY(-50%);display:grid;place-items:center;width:40px;height:40px;padding:0;border:0;border-radius:6px;background:transparent;color:var(--muted);cursor:pointer';
    const set = visible => {
      input.type = visible ? 'text' : 'password';
      const label = visible ? 'Ocultar contraseña' : 'Mostrar contraseña';
      button.setAttribute('aria-label', label); button.title = label;
      button.setAttribute('aria-pressed', String(visible));
      button.querySelector('[data-password-slash]').hidden = !visible;
    };
    button.addEventListener('click', event => { event.preventDefault(); set(input.type === 'password'); input.focus(); });
    set(false);
    wrap.append(button);
    revealers.push(() => set(false));
  });

  const form = $('#activation-form'), message = $('#message');
  const fail = error => {
    message.classList.remove('success');
    message.textContent = error.message;
    if (error.status === 410) form.hidden = true;
  };

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const fields = new FormData(form), button = form.querySelector('button[type=submit]');
    button.disabled = true; message.textContent = '';
    try {
      await post('complete', {token, new_password: fields.get('new_password'), confirmation: fields.get('confirmation')});
      form.reset(); revealers.forEach(hide => hide()); form.hidden = true;
      $('#title').textContent = '¡Cuenta activada!';
      $('#intro').textContent = 'Ya podés entrar a tu panel de partner con tu correo y la contraseña que elegiste.';
      message.classList.add('success'); message.textContent = '';
      $('#enter').hidden = false;
      try { sessionStorage.removeItem('hooklight_partner_token'); } catch (_) { /* sin almacenamiento */ }
    } catch (error) { fail(error); } finally { button.disabled = false; }
  });

  if (!token) {
    fail({message: 'Este enlace no es válido. Pedile a Hooklight uno nuevo.', status: 410});
    return;
  }
  post('check', {token}).then(result => {
    $('#account').textContent = result.email;
    $('#account-line').hidden = false;
    form.hidden = false;
  }).catch(fail);
})();
