(() => {
  const [, panel, , legacyToken] = location.pathname.split('/');
  const token = new URLSearchParams(location.hash.slice(1)).get('token') || legacyToken;
  const partner = panel === 'partner';
  const login = '/' + panel + '/';
  const root = '/v1/password-recovery/' + panel;
  const themeKey = partner ? 'hooklight_partner_theme' : 'hooklight_operator_theme';
  const $ = selector => document.querySelector(selector);

  // Ojito para mostrar u ocultar la contraseña (mismo ícono que el login de Partner).
  const EYE = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path data-password-slash d="m3 3 18 18" hidden/></svg>';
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
  });

  for (const href of partner ? ['/partner/partner.css'] : ['/operator/operator.css','/operator/operator-ui.css']) {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = href;
    document.head.append(css);
  }
  $('#product').textContent = partner ? 'Partner' : 'Panel operativo';
  $('#recovery-emblem').hidden = !partner;
  if (partner) $('#title').textContent = 'Recuperá tu acceso';
  $('#return-link').href = login;
  $('#retry-link').href = login + 'recupero';
  const setTheme = theme => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(themeKey, theme);
    $('#theme').textContent = theme === 'dark' ? 'Activar tema claro' : 'Activar tema oscuro';
  };
  setTheme(localStorage.getItem(themeKey) || (partner ? 'light' : 'dark'));
  $('#theme').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  if (token) history.replaceState({},'',login + 'recupero');

  async function post(action, data) {
    const response = await fetch(root + '/' + action, {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data),
      referrerPolicy:'no-referrer', cache:'no-store'
    });
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(typeof result.detail === 'string' ? result.detail : 'Revisá los datos e intentá nuevamente.');
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function errorMessage(error) {
    $('#message').textContent = error.message;
    if (error.status === 410) {
      $('#change-form').hidden = true;
      $('#retry-link').hidden = false;
    }
  }

  function bind(form, action, data, success) {
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const button = form.querySelector('button[type=submit]');
      button.disabled = true;
      $('#message').textContent = '';
      $('#message').classList.remove('success');
      try {
        const result = await post(action,data(new FormData(form)));
        form.reset();
        success(result);
      } catch (error) {
        errorMessage(error);
      } finally {
        button.disabled = false;
      }
    });
  }

  bind($('#request-form'),'request',fields => ({email:fields.get('email')}),result => {
    $('#title').textContent = 'Revisá tu correo';
    $('#recovery-intro').hidden = true;
    $('#request-form').hidden = true;
    $('#message').classList.add('success');
    $('#message').textContent = result.message;
  });
  bind($('#change-form'),'change',fields => ({
    token, new_password:fields.get('new_password'), confirmation:fields.get('confirmation')
  }),() => {
    sessionStorage.removeItem(partner ? 'hooklight_partner_token' : 'hooklight_operator_token');
    location.replace(login);
  });

  if (token) {
    $('#title').textContent = 'Creá tu nueva contraseña';
    $('#recovery-intro').textContent = 'Elegí una contraseña nueva para tu cuenta.';
    post('check',{token}).then(() => { $('#change-form').hidden = false; }).catch(error => {
      $('#retry-link').hidden = false;
      errorMessage(error);
    });
  } else {
    $('#request-form').hidden = false;
  }
})();
