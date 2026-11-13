(() => {
  const [, panel, , token] = location.pathname.split('/');
  const partner = panel === 'partner';
  const login = '/' + panel + '/';
  const root = '/v1/password-recovery/' + panel;
  const themeKey = partner ? 'hooklight_partner_theme' : 'hooklight_operator_theme';
  const $ = selector => document.querySelector(selector);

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
