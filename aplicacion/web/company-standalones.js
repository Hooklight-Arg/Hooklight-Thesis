/* One quote updates Pro and every team offer together, at the same size. */
(() => {
  const panel = document.getElementById('productos-sueltos');
  const quote = document.querySelector('[data-pro-quote]');
  if (!panel || !quote) return;
  const base = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765'
      ? 'http://127.0.0.1:8010' : location.origin);
  const output = quote.querySelector('output');
  const size = quote.querySelector('#pro-size');
  const custom = quote.querySelector('#tramo-pro-mas');
  const retry = quote.querySelector('.plan-quote-retry');
  const summary = panel.querySelector('[data-company-summary]');
  const comparison = panel.querySelector('[data-company-comparison]');
  const request = panel.querySelector('[data-company-request]');
  const contact = document.querySelector('[data-contact-addon-notice]');
  const chosen = new Set();
  const number = new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2});
  const percent = new Intl.NumberFormat('es-AR', {maximumFractionDigits: 0});
  const usd = value => `USD ${number.format(value)}`;
  let result = null;
  let controller;
  let timer;
  let sequence = 0;

  function contactHref(codes, pro = false) {
    if (window.HooklightPlanFlow) return window.HooklightPlanFlow.href({aud: 'empresa', plan: pro ? 'pro' : 'sueltos', tramo: result.personas,
      productos: codes.map(code => code === 'simulation' ? 'simulator' : code)});
    const url = new URL(location.pathname, location.origin);
    const first = result.products.find(product => product.code === codes[0]);
    url.searchParams.set('contact', pro ? 'pro' : first?.contact_topic || 'other');
    if (pro) url.searchParams.set('pro_size', result.personas);
    else {
      url.searchParams.set('company_size', result.personas);
      url.searchParams.set('company_products', codes.join(','));
    }
    url.hash = 'contacto';
    return url.pathname + url.search + url.hash;
  }
  function renderSelection() {
    if (!result) return;
    const selected = result.products.filter(product => chosen.has(product.code));
    panel.querySelectorAll('[data-company-add]').forEach(link => {
      link.hidden = false;
      link.href = contactHref([...new Set([...chosen, link.dataset.companyAdd])]);
    });
    panel.querySelectorAll('[data-company-remove]').forEach(button => { button.hidden = !chosen.has(button.dataset.companyRemove); });
    request.hidden = !selected.length;
    request.href = contactHref([...chosen]);
    summary.textContent = !selected.length ? 'Elegí uno o varios productos para tu equipo.' : result.contact_required
      ? `Productos elegidos: ${selected.map(p => p.name).join(', ')}. Contactanos para cotizar.`
      : `Sueltos elegidos: ${usd(selected.reduce((sum, p) => sum + Number(p.price_usd), 0))} / mes, para ${result.team_label}.`;
    const text = comparison.querySelector('p');
    const link = comparison.querySelector('a');
    link.href = contactHref([], true);
    link.textContent = result.contact_required ? 'Contactanos por Pro' : 'Quiero Pro';
    comparison.hidden = false;
    if (result.contact_required) text.textContent = 'Más de 100 empleados: contactanos para cotizar Pro y los productos sueltos.';
    else if (Number(result.comparison.savings_percent) > 0) {
      text.textContent = `Con el Pro pagás ~${percent.format(result.comparison.savings_percent)}% menos que contratando los cuatro sueltos para ${result.team_label}. Sueltos: ${usd(result.comparison.standalone_total_usd)} / mes. Pro: ${usd(result.pro_price_usd)} / mes.`;
    } else text.textContent = `Los cuatro sueltos suman ${usd(result.comparison.standalone_total_usd)} / mes. Pro cuesta ${usd(result.pro_price_usd)} / mes, para ${result.team_label}.`;
    const params = window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams;
    if (contact && params.has('company_products') && Number(params.get('company_size')) === result.personas) {
      contact.replaceChildren(summary.cloneNode(true), comparison.cloneNode(true));
      contact.hidden = false;
    }
  }
  function pending(message) {
    result = null;
    window.HooklightPlanFlow?.companyPending();
    output.dataset.state = 'message';
    output.textContent = message;
    panel.querySelectorAll('[data-company-price]').forEach(node => { node.textContent = message; });
    panel.querySelectorAll('[data-company-team]').forEach(node => { node.textContent = 'Precio por equipo'; });
    panel.querySelectorAll('[data-company-add]').forEach(link => { link.hidden = true; });
    comparison.hidden = request.hidden = true;
    if (contact && (window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams).has('company_products')) contact.hidden = true;
    summary.textContent = message;
  }
  function refresh(delay = 0) {
    const current = ++sequence;
    clearTimeout(timer);
    controller?.abort();
    retry.hidden = true;
    quote.querySelector('.plan-quote-size').hidden = !custom.checked;
    const people = custom.checked ? size.valueAsNumber : Number(quote.querySelector('[name="tramo-pro"]:checked').value);
    if (!Number.isSafeInteger(people) || people < (custom.checked ? 101 : 1) || people > 1000000) {
      size.setAttribute('aria-invalid', 'true');
      pending('Ingresá una cantidad entera de 101 a 1.000.000.');
      return;
    }
    size.removeAttribute('aria-invalid');
    window.HooklightPlanFlow?.teamSize(people);
    pending('Calculando cotización…');
    controller = new AbortController();
    const {signal} = controller;
    timer = setTimeout(async () => {
      try {
        const response = await fetch(base + `/v1/plans/company/quote?personas=${people}`, {signal});
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (current !== sequence || signal.aborted) return;
        if (data.currency !== 'USD' || data.personas !== people || !Array.isArray(data.products) || data.products.length !== 4 ||
            (!data.contact_required && (data.pro_price_usd == null || !Number.isFinite(Number(data.pro_price_usd)) || !data.comparison ||
              data.products.some(p => p.price_usd == null || !Number.isFinite(Number(p.price_usd)))))) throw new Error();
        result = data;
        window.HooklightPlanFlow?.companyQuote(data);
        quote.querySelector('[data-contact-need="pro"]').href = contactHref([], true);
        output.textContent = result.contact_required ? 'Contactanos' : usd(result.pro_price_usd);
        output.dataset.state = result.contact_required ? 'message' : 'price';
        result.products.forEach(product => {
          const card = panel.querySelector(`[data-company-product="${product.code}"]`);
          card.querySelector('[data-company-price]').textContent = result.contact_required ? 'Contactanos' : `${usd(product.price_usd)} / mes`;
          card.querySelector('[data-company-team]').textContent = `para ${result.team_label}`;
        });
        renderSelection();
      } catch {
        if (signal.aborted || current !== sequence) return;
        pending('La cotización no está disponible en este momento.');
        retry.hidden = false;
        window.HooklightPlanFlow?.companyError();
      }
    }, delay);
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('#productos-sueltos [data-company-add]');
    if (!link || !result || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    chosen.add(link.dataset.companyAdd);
    renderSelection();
  }, true);
  panel.querySelectorAll('[data-company-remove]').forEach(button => button.addEventListener('click', () => {
    chosen.delete(button.dataset.companyRemove);
    if (window.HooklightPlanFlow?.isPage) {
      window.HooklightPlanFlow.choose({aud: 'empresa', plan: 'sueltos', tramo: result?.personas,
        productos: [...chosen].map(code => code === 'simulation' ? 'simulator' : code)}, {replace: true, scroll: false});
      return;
    }
    if (result && new URL(location.href).searchParams.has('company_products')) {
      history.replaceState(null, '', contactHref([...chosen]));
      window.dispatchEvent(new Event('hooklight-contact-intent'));
    }
    renderSelection();
  }));
  function restore() {
    const params = window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams;
    chosen.clear();
    (params.get('company_products') || '').split(',').filter(code => ['verify', 'guard', 'academy', 'simulation'].includes(code)).forEach(code => chosen.add(code));
    const pageState = window.HooklightPlanFlow?.isPage ? window.HooklightPlanFlow.state() : null;
    const value = pageState?.aud === 'empresa' ? pageState.tramo : Number(params.get('company_size'));
    if (Number.isInteger(value) && value >= 1 && value <= 1000000) {
      const tier = value <= 10 ? '10' : value <= 50 ? '50' : value <= 100 ? '100' : '101';
      quote.querySelector(`[name="tramo-pro"][value="${tier}"]`).checked = true;
      if (value > 100) size.value = value;
    }
    if (result && result.personas === (Number.isInteger(value) && value > 0 ? value : 10)) {
      window.HooklightPlanFlow?.companyQuote(result);
      renderSelection();
    }
    else refresh();
  }
  quote.querySelector('.plan-tramos').addEventListener('change', () => refresh());
  size.addEventListener('input', () => refresh(250));
  retry.addEventListener('click', () => refresh());
  window.addEventListener('popstate', restore);
  window.addEventListener('hooklight-plan-state', restore);
  window.addEventListener('hooklight-contact-ready', renderSelection);
  restore();
})();
