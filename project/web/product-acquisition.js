/* Product CTAs are projections of the current server-authorized account. */
(() => {
  const names = {verify: 'Verify', guard: 'Guard', academy: 'Academy', simulator: 'Simulator'};
  const anchors = {verify: 'consulta', guard: 'instalar-guard', academy: 'practicas', simulator: 'contactar-simulator'};
  const pageFor = product => '/soluciones/' + product + '.html#' + anchors[product];
  const contactFor = (product, trial = false) => '/index.html?contact=' + product + (trial ? '&intent=trial' : '') + '#contacto';
  const storeUrl = value => /^https:\/\/chromewebstore\.google\.com\/detail\/(?:[a-z0-9-]+\/)?[a-p]{32}\/?$/.test(value || '') ? value : null;
  const renewal = value => {
    const date = new Date(value);
    return Number.isNaN(date.valueOf()) ? '' : ' Próxima disponibilidad: ' + new Intl.DateTimeFormat('es-AR', {
      timeZone: 'America/Argentina/Buenos_Aires', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).format(date) + '.';
  };
  function quotaCopy(product, quota) {
    if (!quota) return 'No pudimos confirmar el saldo.';
    const unit = product === 'guard' ? 'revisiones' : 'consultas';
    if (quota.security_limited) return 'Pausa por límite de seguridad.' + renewal(quota.next_available_at);
    if (quota.limit === null && quota.remaining === null) return 'Sin tope comercial · saldo sin límite.';
    if (!Number.isInteger(quota.remaining) || !Number.isInteger(quota.limit)) return 'No pudimos confirmar el saldo.';
    const period = ({24: 'por día', 168: 'cada 7 días', 720: 'cada 30 días'})[quota.window_hours] || (quota.window_hours ? 'cada ' + quota.window_hours + ' horas' : '');
    return 'Acceso limitado · Saldo: ' + quota.remaining + ' de ' + quota.limit + ' ' + unit + (period ? ' ' + period : '') + '.' +
      (quota.remaining === 0 ? renewal(quota.next_renewal_at || quota.next_available_at) : '');
  }

  function describe(product, account, data = {}, capabilities = {}) {
    const name = names[product];
    const user = account?.user;
    const ent = account?.ent;
    const model = {state: 'guest', status: '', steps: [], primary: {label: 'Probá Verify gratis', href: pageFor(product)}, buy: true};
    const primary = (label, href, intent, target) => { model.primary = {label, href, intent, target}; };
    if (account?.pending || data.loading || data.error) {
      model.state = data.loading ? 'loading' : 'unknown';
      model.status = data.loading ? 'Consultando tu acceso y saldo…' : 'No pudimos confirmar tu acceso y saldo. Volvé a intentar.';
      primary('Volver a consultar', '#', 'retry');
      return model;
    }
    if (!user) {
      model.status = product === 'verify' ? 'Probá Verify gratis antes de crear tu cuenta.' : product === 'guard'
        ? 'Creá tu cuenta gratis para instalar Guard. El plan Gratis incluye 3 revisiones por semana.'
        : 'Creá tu cuenta gratis y solicitá una prueba para tu organización.';
      if (product !== 'verify' || data.quota?.remaining === 0) primary('Crear cuenta gratis', pageFor(product), 'signup');
      if (product === 'guard') primary('Probá Guard gratis', pageFor(product), 'signup');
      if (product === 'academy') primary('Empezá gratis', pageFor(product), 'signup');
      if (product === 'simulator') primary('Pedí una prueba', contactFor(product, true));
      if (product === 'verify' && data.quota?.remaining === 0) model.status = 'Ya usaste tu consulta sin cuenta. Creá tu cuenta gratis para continuar.';
      return model;
    }
    const allowed = ent?.products?.includes(product === 'simulator' ? 'simulation' : product);
    const prefix = 'Tu plan: ' + (ent?.plan?.name || 'Sin plan activo') + ' · ';
    model.buy = !allowed || ent?.plan?.code === 'free';
    if (!allowed) {
      model.state = 'activation';
      model.status = prefix + name + ' no está incluido en tu cuenta activa.';
      model.steps = ['Tu cuenta ya está creada.', 'Pedí la activación a tu organización o consultanos por una prueba.', 'Volvé a esta sección cuando se confirme el acceso.'];
      primary(product === 'academy' || product === 'simulator' ? 'Pedir prueba gratis' : 'Obtener ' + name, contactFor(product, product === 'academy' || product === 'simulator'));
      return model;
    }
    const paid = ent?.plan?.code !== 'free';
    if (product === 'guard') {
      const status = data.guard;
      if (!status || !status.quota || !status.permission_enabled) {
        model.state = 'blocked';
        model.status = prefix + (status?.blocked_reason || 'No pudimos confirmar la disponibilidad de Guard.');
        primary('Volver a consultar', '#', 'retry');
        return model;
      }
      const quota = quotaCopy(product, status.quota);
      if (!status.available || status.campaign_active || status.quota.remaining === 0) {
        model.state = 'blocked';
        model.status = prefix + (status.campaign_active ? 'Guard está en pausa durante la simulación de tu organización. ' : (status.blocked_reason || 'Guard no está disponible.') + ' ') + quota;
        primary('Volver a consultar', '#', 'retry');
        return model;
      }
      model.state = paid ? 'paid' : status.has_used === true ? 'used' : status.has_used === false ? 'unused' : 'ready';
      model.status = prefix + (status.has_used === true ? 'Ya la tenés, usala desde tu Gmail. ' : 'Guard está listo para usar. ') + quota;
      if (status.has_used === true) primary('Abrir Gmail', 'https://mail.google.com/', null, '_blank');
      else {
        const url = storeUrl(capabilities.guard_install_url);
        primary(url ? 'Ir a probarlo' : 'Consultar instalación', url || contactFor(product), url ? 'install' : null, url ? '_blank' : null);
        model.steps = ['En Chrome Web Store, elegí «Agregar a Chrome» y confirmá la instalación.', 'Abrí Gmail en Chrome y abrí la extensión Guard.', 'Iniciá sesión en Guard con tu cuenta Hooklight.', 'Abrí un correo y elegí analizarlo desde Guard.'];
        if (!url) model.status += ' El enlace de la tienda todavía no está disponible.';
      }
    } else if (product === 'verify') {
      const quota = data.quota;
      model.state = paid ? 'paid' : ent.usage?.verify?.has_used === true ? 'used' : ent.usage?.verify?.has_used === false ? 'unused' : 'ready';
      model.status = prefix + (ent.usage?.verify?.has_used ? 'Ya usaste Verify. ' : '') + quotaCopy(product, quota);
      primary(ent.usage?.verify?.has_used ? 'Volver a usar Verify' : 'Empezar a usar Verify', pageFor(product));
      if (!quota || quota.security_limited || quota.remaining === 0) {
        model.state = 'blocked';
        primary('Volver a consultar', '#', 'retry');
      } else if (ent.usage?.verify?.has_used === false) {
        model.steps = ['Tu cuenta ya tiene Verify activo.', 'Pegá el mensaje o enlace que querés revisar y ocultá tus datos privados.', 'Confirmá el envío voluntario y elegí «Analizar situación».'];
      }
    } else if (product === 'academy') {
      const path = data.path;
      if (!path) {
        model.state = 'unknown'; model.status = prefix + 'No pudimos confirmar tu avance.';
        primary('Volver a consultar', '#', 'retry'); return model;
      }
      const used = path.lessons.some(lesson => lesson.attempts > 0 || lesson.completed);
      model.state = paid ? 'paid' : used ? 'used' : 'unused';
      model.status = prefix + 'Sin tope de prácticas · ' + path.completed_lessons + ' de ' + path.total_lessons + ' completadas · ' + Math.max(0, path.total_lessons - path.completed_lessons) + ' pendientes.';
      primary(used ? 'Seguir practicando' : 'Empezar a practicar', pageFor(product));
      if (!used) model.steps = ['Tu cuenta ya tiene Academy activo.', 'Elegí una práctica recomendada para vos.', 'Respondé y leé la explicación para seguir aprendiendo.'];
    } else {
      const used = ent.usage?.simulation?.has_used;
      model.state = paid ? 'paid' : used === true ? 'used' : used === false ? 'unused' : 'ready';
      model.status = prefix + 'Simulator incluido. ' + (used ? 'Tu organización ya inició actividades. ' : '') + 'El alcance y la cantidad de envíos se acuerdan para cada actividad.';
      primary(used ? 'Coordinar próxima simulación' : 'Coordinar primera simulación', contactFor(product));
      if (used === false) model.steps = ['Definí con tu organización quiénes participan y qué quieren evaluar.', 'Acordá el alcance y autorizá la actividad.', 'Coordiná los envíos con Hooklight o tu Partner.'];
    }
    return model;
  }

  if (typeof module !== 'undefined' && module.exports) { module.exports = {describe, quotaCopy}; return; }
  const roots = [...document.querySelectorAll('[data-product-section]')];
  const api = window.HooklightProductAccess;
  if (!roots.length || !api) return;
  let generation = 0;
  const records = {};
  const products = new Set(roots.map(root => root.dataset.productSection));
  for (const root of roots) {
    const box = document.createElement('div');
    box.className = 'product-acquisition';
    box.innerHTML = '<p data-acquisition-status role="status" aria-live="polite"></p><ol data-acquisition-steps hidden></ol><div class="product-acquisition-actions"><a class="button button-primary" data-acquisition-try></a><a class="button button-secondary" data-acquisition-buy></a></div>';
    const point = root.querySelector('.detail-audiences, .solution-summary');
    if (point) point.after(box);
    else root.append(box);
    const product = root.dataset.productSection;
    box.querySelector('[data-acquisition-buy]').href = contactFor(product);
    box.querySelector('[data-acquisition-buy]').textContent = ({verify: 'Quiero más Verify', guard: 'Quiero más Guard', academy: 'Academy para mi equipo', simulator: 'Quiero Simulator'})[product];
    box.querySelector('[data-acquisition-try]').addEventListener('click', event => {
      const intent = event.currentTarget.dataset.intent;
      if (intent === 'signup') { event.preventDefault(); api.open('signup', pageFor(product), event.currentTarget); }
      if (intent === 'retry') { event.preventDefault(); void refresh(); }
      if (intent === 'install') {
        box.querySelector('[data-acquisition-steps]').hidden = false;
        box.querySelector('[data-acquisition-steps]').scrollIntoView({block: 'nearest'});
      }
    });
  }
  function render() {
    for (const root of roots) {
      const product = root.dataset.productSection;
      const model = describe(product, api.state(), records[product], api.capabilities());
      const box = root.querySelector('.product-acquisition');
      box.dataset.state = model.state;
      box.querySelector('[data-acquisition-status]').textContent = model.status;
      const steps = box.querySelector('[data-acquisition-steps]');
      steps.replaceChildren(...model.steps.map(text => { const li = document.createElement('li'); li.textContent = text; return li; }));
      steps.hidden = !model.steps.length || root.hasAttribute('data-acquisition-compact');
      const link = box.querySelector('[data-acquisition-try]');
      link.textContent = model.primary.label;
      link.href = model.primary.href;
      link.dataset.intent = model.primary.intent || '';
      if (model.primary.target) { link.target = model.primary.target; link.rel = 'noopener noreferrer'; }
      else { link.removeAttribute('target'); link.removeAttribute('rel'); }
      link.setAttribute('aria-haspopup', model.primary.intent === 'signup' ? 'dialog' : 'false');
      box.querySelector('[data-acquisition-buy]').hidden = !model.buy;
    }
    // Keep installation guidance in the original "Cómo funciona" section too.
    const install = document.querySelector('[data-guard-install]');
    if (install) {
      const url = storeUrl(api.capabilities().guard_install_url);
      const allowed = api.state().ent?.products?.includes('guard');
      const link = install.querySelector('a');
      link.hidden = !allowed || !url || api.state().pending;
      if (!link.hidden) { link.href = url; link.target = '_blank'; link.rel = 'noopener noreferrer'; }
      install.querySelector('[data-install-status]').textContent = api.state().user
        ? allowed ? 'Agregá Guard desde la tienda, abrí Gmail e iniciá sesión en la extensión.' : 'Tu cuenta activa no incluye Guard.'
        : 'Creá una cuenta gratis o iniciá sesión para instalar Guard.';
    }
  }
  async function refresh() {
    const ticket = ++generation;
    for (const product of products) records[product] = {loading: true};
    render();
    await api.ready;
    if (ticket !== generation) return;
    const current = () => ticket === generation;
    try {
      if (api.state().pending) await api.refresh();
      if (api.state().user) await api.read('/v1/entitlements/me');
      if (!current()) return;
    } catch {
      if (current()) { for (const product of products) records[product] = {error: true}; render(); }
      return;
    }
    await Promise.all([...products].map(async product => {
      try {
        const ent = api.state().ent;
        let data = {};
        if (product === 'guard' && ent?.products.includes('guard')) data.guard = await api.read('/v1/guard/status');
        if (product === 'verify') {
          let visitor = localStorage.getItem('hooklight-verify-visitor');
          if (!visitor) { visitor = crypto.randomUUID(); localStorage.setItem('hooklight-verify-visitor', visitor); }
          data.quota = await api.read('/v1/verify/quota', {headers: {'X-Hooklight-Verify-Visitor': visitor}});
        }
        if (product === 'academy' && ent?.products.includes('academy')) data.path = await api.read('/v1/subscriber/academy/path');
        if (current()) { records[product] = data; render(); }
      } catch {
        if (current()) { records[product] = {error: true}; render(); }
      }
    }));
  }
  window.addEventListener('hooklight-product-context', () => { void refresh(); });
  window.addEventListener('hooklight-product-changing', () => {
    generation++;
    for (const product of products) records[product] = {loading: true};
    render();
  });
  window.addEventListener('hooklight-product-updated', () => { void refresh(); });
  window.addEventListener('focus', () => { void refresh(); });
  void refresh();
})();
