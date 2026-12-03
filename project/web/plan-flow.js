/* Two levels, using the existing cards, registration modal and contact form. */
(() => {
  const S = window.HooklightPlanState;
  if (!S || !document.getElementById('planes')) return;
  const isPage = document.body.hasAttribute('data-subscription-page');
  if (isPage) {
    const summary = document.getElementById('resumen-suscripcion');
    if (summary) {
      const home = document.createElement('a');
      home.className = 'plan-card-cta subscription-home';
      home.href = '/';
      home.textContent = 'Volver a la página principal';
      summary.append(home);
    }
  }
  const base = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765' ? 'http://127.0.0.1:8010' : location.origin);
  const data = {};
  const errors = new Set();
  let state = S.read(new URL(location.href));
  let position = isPage;
  const usd = n => 'USD ' + new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2}).format(n);
  const audiences = {persona: ['Personas', 'personas'], empresa: ['Empresas', 'empresas'], partner: ['Partners', 'consultoras']};
  function href(input) {
    const url = new URL(S.href(input), location.origin);
    const referral = new URL(location.href).searchParams.get('ref');
    if (referral) url.searchParams.set('ref', referral);
    return url.pathname + url.search + url.hash;
  }
  function teamSize() {
    const tier = document.querySelector('[name="tramo-pro"]:checked');
    const size = tier?.value === '101' ? document.getElementById('pro-size')?.valueAsNumber : Number(tier?.value);
    return Number.isInteger(size) && size >= (tier?.value === '101' ? 101 : 1) && size <= 1000000 ? size : null;
  }
  function staticLinks() {
    document.querySelectorAll('[data-plan-choice]').forEach(link => {
      const aud = link.dataset.planAudience;
      const size = teamSize();
      link.href = href({aud, plan: link.dataset.planChoice, tramo: size || 10});
      if (aud === 'empresa' && size === null) link.setAttribute('aria-disabled', 'true');
      else link.removeAttribute('aria-disabled');
    });
  }
  function applyAudience() {
    const ids = {persona: 'personas', empresa: 'empresas', partner: 'partners'};
    Object.entries(ids).forEach(([aud, id]) => {
      const selected = state.aud === aud;
      const tab = document.getElementById('tab-' + id);
      const panel = document.getElementById('planes-' + id);
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      panel.hidden = !selected;
      if (selected) {
        document.getElementById('plans-title').textContent = panel.dataset.title;
        document.getElementById('plans-subtitle').textContent = panel.dataset.subtitle;
      }
    });
    if (state.plan === 'sueltos') document.getElementById(state.aud === 'persona' ? 'productos-sueltos-personas' : 'productos-sueltos').open = true;
    if (state.aud === 'empresa') {
      const tier = state.tramo <= 10 ? 10 : state.tramo <= 50 ? 50 : state.tramo <= 100 ? 100 : 101;
      document.querySelector(`[name="tramo-pro"][value="${tier}"]`).checked = true;
      if (state.tramo > 100) document.getElementById('pro-size').value = state.tramo;
    }
  }
  function render() {
    if (!isPage) return;
    const box = document.getElementById('resumen-suscripcion');
    if (!box) return;
    data.currentPlan = window.HooklightProductAccess?.state().ent?.plan?.code;
    const model = S.summary(state, data);
    const badge = box.querySelector('[data-subscription-audience]');
    badge.textContent = audiences[state.aud][0];
    badge.dataset.audience = audiences[state.aud][1];
    const failed = state.aud === 'partner' ? errors.has('partners') : state.aud === 'persona'
      ? errors.has('plans') || (state.plan === 'sueltos' && errors.has('addons')) : errors.has('company');
    box.querySelector('[data-subscription-description]').textContent = model.ready ? model.name : failed
      ? 'No pudimos confirmar el precio. Podés contactarnos para consultar.' : 'Consultando los precios de tu selección…';
    box.querySelector('[data-subscription-price]').textContent = model.ready ? model.price === null ? 'Contactanos' : usd(model.price) : failed ? 'A consultar' : 'Cargando…';
    box.querySelector('[data-subscription-period]').textContent = model.ready && model.price !== null ? state.plan === 'free' ? 'Para siempre' : '/ mes' : '';
    const list = box.querySelector('[data-subscription-details]');
    list.replaceChildren(...model.details.map(detail => {
      const item = document.createElement('li'); item.textContent = detail; return item;
    }));
    const comparison = box.querySelector('[data-subscription-comparison]');
    comparison.hidden = !model.comparison;
    if (model.comparison) {
      const percent = new Intl.NumberFormat('es-AR', {maximumFractionDigits: 0}).format(model.comparison.savings_percent);
      comparison.textContent = Number(model.comparison.savings_percent) > 0
        ? `Con Pro pagás ~${percent}% menos que con los cuatro sueltos del mismo tramo (${usd(model.comparison.standalone_total_usd)} / mes).`
        : `Los cuatro sueltos del mismo tramo suman ${usd(model.comparison.standalone_total_usd)} / mes.`;
    }
    const advice = box.querySelector('[data-subscription-advice]');
    advice.hidden = !model.advice;
    if (model.advice) {
      advice.querySelector('p').textContent = model.advice.name === 'Plus'
        ? `Por casi lo mismo, el Plus te da todo ilimitado. ${usd(model.advice.price)} / mes, con los topes técnicos diarios de seguridad.`
        : `Te conviene ${model.advice.name}: ${usd(model.advice.price)} / mes para el mismo equipo.`;
      advice.querySelector('a').href = href(model.advice.state);
      advice.querySelector('a').textContent = 'Elegir ' + model.advice.name;
    }
    box.querySelector('[data-subscription-signup]').hidden = state.plan !== 'free';
    const next = box.querySelector('[data-subscription-contact]');
    next.hidden = !model.contact;
    next.textContent = model.price === null || state.aud !== 'persona' ? 'Contactar' : 'Continuar con el alta';
    document.getElementById('contacto').hidden = state.plan === 'free';
    if (position && (model.ready || failed)) {
      position = false;
      Promise.resolve(document.fonts?.ready).then(() => requestAnimationFrame(() => {
        box.focus({preventScroll: true});
        box.scrollIntoView({block: 'start'});
        window.scrollBy(0, -(document.querySelector('.site-header')?.offsetHeight || 0) - 12);
      }));
    }
  }
  function choose(input, {replace = false, scroll = true, notify = true} = {}) {
    state = S.normalize(input);
    if (!isPage) return;
    position = scroll;
    history[replace ? 'replaceState' : 'pushState'](null, '', href(state));
    applyAudience();
    if (notify) window.dispatchEvent(new CustomEvent('hooklight-plan-state', {detail: state}));
    window.dispatchEvent(new Event('hooklight-contact-intent'));
    render();
  }
  window.HooklightPlanFlow = {
    isPage, href, state: () => state, choose,
    contactParams: () => isPage ? S.contactParams(state) : null,
    contactChoice(value) {
      const fixed = {plus: ['persona', 'plus'], pro: ['empresa', 'pro'], partner_referred: ['partner', 'referred'], partner_reseller: ['partner', 'reseller']};
      if (fixed[value]) { choose({aud: fixed[value][0], plan: fixed[value][1], tramo: state.tramo}, {scroll: false}); return true; }
      if (['verify', 'guard', 'academy', 'simulator'].includes(value)) {
        choose({aud: ['academy', 'simulator'].includes(value) ? 'empresa' : state.aud === 'empresa' ? 'empresa' : 'persona',
          plan: 'sueltos', tramo: state.tramo, productos: [value]}, {scroll: false}); return true;
      }
      return false;
    },
    teamSize(size) {
      if (!isPage || state.aud !== 'empresa' || state.tramo === size) return;
      choose({...state, tramo: size}, {replace: true, scroll: false, notify: false});
    },
    companyPending() { if (isPage) { data.company = null; errors.delete('company'); render(); } },
    companyQuote(quote) { data.company = quote; errors.delete('company'); render(); },
    companyError() { errors.add('company'); render(); },
  };
  document.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!link) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || !/^\/planes\/?$/.test(url.pathname)) return;
    if (link.getAttribute('aria-disabled') === 'true') { event.preventDefault(); return; }
    if (!isPage || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    choose(S.read(url));
  }, true);
  window.addEventListener('hooklight-plan-audience', event => {
    if (isPage && event.detail !== state.aud) choose({aud: event.detail, tramo: state.tramo}, {scroll: false});
  });
  window.addEventListener('hooklight-product-context', render);
  window.addEventListener('popstate', () => {
    if (!isPage) return;
    state = S.read(new URL(location.href));
    applyAudience();
    window.dispatchEvent(new CustomEvent('hooklight-plan-state', {detail: state}));
    window.dispatchEvent(new Event('hooklight-contact-intent'));
    render();
  });
  document.querySelectorAll('[name="tramo-pro"], #pro-size').forEach(input => {
    input.addEventListener('input', staticLinks); input.addEventListener('change', staticLinks);
  });
  if (isPage) { applyAudience(); render(); }
  staticLinks();
  for (const [key, path] of [['plans', '/v1/verify/plans'], ['addons', '/v1/plans/addons'], ['partners', '/v1/plans/partners']]) {
    fetch(base + path).then(async response => {
      if (!response.ok) throw new Error();
      const rows = await response.json();
      if (!Array.isArray(rows)) throw new Error();
      data[key] = rows;
      if (key === 'partners') rows.forEach(plan => {
        document.querySelectorAll(`[data-partner-commission="${plan.code}"]`).forEach(node => { node.textContent = plan.commission_percent + '%'; });
        document.querySelectorAll(`[data-partner-price="${plan.code}"]`).forEach(node => { node.textContent = usd(plan.price_usd); });
      });
      render();
    }).catch(() => { errors.add(key); render(); });
  }
})();
