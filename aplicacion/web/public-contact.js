/* Keep acquisition context in the link, and send only through the server. */
(() => {
  const form = document.getElementById('contact-form');
  if (!form) return;
  const status = document.getElementById('contact-status');
  const submit = form.querySelector('[type="submit"]');
  const need = form.elements.need;
  const size = form.elements.pro_size;
  const proOption = need.querySelector('[value="pro"]');
  function syncReferral() {
    const fields = form.querySelector('[data-contact-referral]');
    if (fields) fields.hidden = !(need.value.startsWith('partner') || window.HooklightReferral?.code());
  }
  let addonSelection = {};
  const base = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765'
      ? 'http://127.0.0.1:8010' : location.origin);
  const drafts = {
    other: '',
    plus: 'Hola, quiero contratar el plan Plus para uso personal. Me gustaría conocer los pasos para empezar.',
    pro: 'Hola, quiero contratar el plan Pro para mi organización.',
    verify: 'Hola, quiero contratar Verify como producto suelto. Me gustaría conocer los pasos para empezar.',
    guard: 'Hola, quiero contratar Guard como producto suelto para Gmail. Me gustaría conocer los pasos para empezar.',
    academy: 'Hola, quiero contratar Academy como producto suelto para capacitar a mi equipo.',
    simulator: 'Hola, quiero contratar Simulator como producto suelto para realizar simulaciones autorizadas en mi organización.',
    partner: 'Hola, quiero ofrecer Hooklight a mis clientes. Me gustaría conocer el programa de Partners.',
    partner_referred: 'Hola, quiero sumarme como Partner Referido y presentar empresas a Hooklight. Me gustaría conocer los pasos para empezar.',
    partner_reseller: 'Hola, quiero sumarme como Partner Revendedor y gestionar Hooklight para mis clientes. Me gustaría conocer los pasos para empezar.',
  };
  const validSize = value => /^\d+$/.test(value || '') && Number(value) >= 1 && Number(value) <= 1000000;
  const sizeLabel = value => ({10: 'hasta 10', 50: '11–50', 100: '51–100'}[value] || value);
  function draft(choice, people) {
    addonSelection = {};
    document.querySelector('[data-contact-addon-notice]')?.setAttribute('hidden', '');
    size.disabled = choice !== 'pro' || !validSize(people);
    size.value = size.disabled ? '' : people;
    proOption.textContent = size.disabled ? 'Pro' : `Pro · ${sizeLabel(people)} personas`;
    need.value = choice;
    syncReferral();
    form.elements.message.value = drafts[choice] || '';
    if (!size.disabled) form.elements.message.value += ` El tamaño seleccionado es de ${sizeLabel(people)} personas.`;
    status.hidden = true;
  }
  function fromLink() {
    const params = window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams;
    const choice = params.get('contact');
    if (Object.hasOwn(drafts, choice)) {
      draft(choice, params.get('pro_size'));
      try {
        const selection = JSON.parse(params.get('addons') || '{}');
        if (selection && !Array.isArray(selection) && typeof selection === 'object' &&
            Object.keys(selection).length <= 2 && Object.entries(selection).every(([code, count]) =>
              ['verify_pack_30', 'guard_pack_60'].includes(code) && Number.isInteger(count) && count >= 1 && count <= 100)) {
          addonSelection = selection;
          if (Object.keys(selection).length) form.elements.message.value = 'Hola, quiero sumar estos add-ons a mi plan: ' +
            Object.entries(selection).map(([code, count]) => `${count} × ${code === 'verify_pack_30' ? 'Verify suelto (+30 consultas/mes)' : 'Guard suelto (+60 revisiones/mes)'}`).join(', ') +
            '. Entiendo que el equipo de Hooklight debe confirmar el alta.';
        }
      } catch { /* Malformed selections do not request or activate packs. */ }
      const products = (params.get('company_products') || '').split(',').filter(Boolean);
      const companyNames = {verify: 'Verify', guard: 'Guard', academy: 'Academy', simulation: 'Simulator'};
      const companySize = params.get('company_size');
      if (validSize(companySize) && products.length > 0 && products.length <= 4 &&
          new Set(products).size === products.length && products.every(code => Object.hasOwn(companyNames, code))) {
        addonSelection = {};
        form.elements.message.value = `Hola, quiero contratar ${products.map(code => companyNames[code]).join(', ')} para mi equipo de ${sizeLabel(companySize)} empleados. El equipo de Hooklight debe confirmar la cotización y el alta.`;
      }
      if (params.get('intent') === 'trial' && ['academy', 'simulator'].includes(choice)) {
        form.elements.message.value = 'Hola, quiero solicitar una prueba gratis de ' + (choice === 'academy' ? 'Academy' : 'Simulator') + ' para mi organización. Me gustaría conocer las condiciones y los pasos para activarla.';
      }
    }
    window.dispatchEvent(new Event('hooklight-contact-ready'));
  }
  function selectedSize() {
    const tier = document.querySelector('[name="tramo-pro"]:checked');
    const value = tier?.value === '101' ? document.getElementById('pro-size').value : tier?.value;
    return validSize(value) && (tier?.value !== '101' || Number(value) >= 101) ? value : null;
  }
  function updateProLinks() {
    if (window.HooklightPlanFlow) return;
    document.querySelectorAll('[data-contact-need="pro"]').forEach(link => {
      const url = new URL(link.href);
      const value = selectedSize();
      url.searchParams.delete('pro_size');
      if (value) url.searchParams.set('pro_size', value);
      link.href = url.pathname + url.search + url.hash;
    });
  }
  document.querySelectorAll('[name="tramo-pro"], #pro-size').forEach(control => {
    control.addEventListener('input', updateProLinks);
    control.addEventListener('change', updateProLinks);
  });
  updateProLinks();
  document.addEventListener('click', event => {
    const link = event.target.closest('a[data-contact-need]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    if (/^\/planes\/?$/.test(new URL(link.href).pathname)) return;
    event.preventDefault();
    history.pushState(null, '', link.href);
    fromLink();
    document.getElementById('contacto').scrollIntoView();
  });
  need.addEventListener('change', () => {
    if (window.HooklightPlanFlow?.isPage && window.HooklightPlanFlow.contactChoice(need.value)) return;
    draft(need.value, null);
  });
  window.addEventListener('popstate', fromLink);
  window.addEventListener('hooklight-contact-intent', fromLink);
  fromLink();
  syncReferral();

  let profileVersion = 0;
  let autofilled = {};
  async function fillProfile() {
    const version = ++profileVersion;
    for (const key of ['name', 'email']) {
      if (autofilled[key] && form.elements[key].value === autofilled[key]) form.elements[key].value = '';
    }
    autofilled = {};
    const token = sessionStorage.getItem('hooklight_product_token');
    if (!token) return;
    try {
      const response = await fetch(base + '/v1/public/contact/profile', {
        headers: {Authorization: 'Bearer ' + token}, cache: 'no-store',
      });
      if (!response.ok) return;
      const user = await response.json();
      if (version !== profileVersion || token !== sessionStorage.getItem('hooklight_product_token')) return;
      for (const key of ['name', 'email']) {
        if (!form.elements[key].value && typeof user[key] === 'string') {
          form.elements[key].value = user[key];
          autofilled[key] = user[key];
        }
      }
    } catch { /* Contact stays usable when profile lookup is unavailable. */ }
  }
  window.addEventListener('hooklight-product-context', fillProfile);
  Promise.resolve(window.HooklightProductAccess?.ready).then(fillProfile);

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const payload = Object.fromEntries(new FormData(form));
    if (Object.keys(addonSelection).length) payload.addon_selection = addonSelection;
    if (payload.pro_size) payload.pro_size = Number(payload.pro_size);
    payload.privacy_accepted = form.elements.privacy_accepted.checked;
    submit.disabled = true;
    status.hidden = false;
    status.dataset.error = 'false';
    status.textContent = 'Enviando tu consulta…';
    try {
      const response = await fetch(base + form.getAttribute('action'), {
        method: 'POST', headers: {'Content-Type': 'application/json',
          ...(sessionStorage.getItem('hooklight_product_token') ? {Authorization:'Bearer '+sessionStorage.getItem('hooklight_product_token')} : {})}, body: JSON.stringify(payload),
      });
      if (!response.ok) {
        if (response.status === 429) throw new Error('Alcanzaste el límite de consultas. Volvé a intentar más tarde.');
        if ([422, 413].includes(response.status)) throw new Error('Revisá los datos y el largo del mensaje.');
        throw new Error('Por ahora no pudimos enviar tu consulta. Volvé a intentar.');
      }
      const delivered = await response.json().catch(() => null);
      if (delivered?.received !== true) throw new Error('No pudimos confirmar el envío. Volvé a intentar.');
      profileVersion++;
      autofilled = {};
      form.reset();
      if (form.elements.referral_code) form.elements.referral_code.value = window.HooklightReferral?.code() || '';
      size.value = '';
      size.disabled = true;
      proOption.textContent = 'Pro';
      const url = new URL(location.href);
      url.searchParams.delete('contact');
      url.searchParams.delete('pro_size');
      url.searchParams.delete('addons');
      url.searchParams.delete('addon_audience');
      url.searchParams.delete('addon_personas');
      url.searchParams.delete('company_size');
      url.searchParams.delete('company_products');
      addonSelection = {};
      history.replaceState(null, '', url.pathname + url.search + url.hash);
      status.textContent = 'Recibimos tu consulta, te respondemos a la brevedad.';
    } catch (error) {
      status.dataset.error = 'true';
      status.textContent = error instanceof TypeError
        ? 'No pudimos conectarnos. Revisá tu conexión y volvé a intentar.' : error.message;
    } finally {
      submit.disabled = false;
    }
  });
})();
