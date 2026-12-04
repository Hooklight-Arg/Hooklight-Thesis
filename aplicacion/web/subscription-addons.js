/* A personal mini-plan is selected at most once, independent of team offers. */
(() => {
  const panel = document.getElementById('productos-sueltos-personas');
  if (!panel) return;
  const base = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765'
      ? 'http://127.0.0.1:8010' : location.origin);
  const summary = panel.querySelector('[data-addon-summary]');
  const notice = panel.querySelector('[data-addon-recommendation]');
  const request = panel.querySelector('[data-addon-request]');
  const contact = document.querySelector('[data-contact-addon-notice]');
  const chosen = new Set();
  let catalog = [];
  let version = 0;
  const usd = value => `USD ${new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2}).format(value)}`;
  const selection = () => Object.fromEntries([...chosen].map(code => [code, 1]));
  function href(selected) {
    if (window.HooklightPlanFlow) return window.HooklightPlanFlow.href({aud: 'persona', plan: 'sueltos',
      productos: Object.keys(selected).map(code => code === 'verify_pack_30' ? 'verify' : 'guard')});
    const url = new URL(location.pathname, location.origin);
    url.searchParams.set('contact', catalog.find(p => p.code === Object.keys(selected)[0])?.product_code || 'verify');
    if (Object.keys(selected).length) url.searchParams.set('addons', JSON.stringify(selected));
    url.hash = 'contacto';
    return url.pathname + url.search + url.hash;
  }
  async function refresh() {
    const current = ++version;
    const selected = selection();
    panel.querySelectorAll('[data-addon-add]').forEach(link => {
      link.href = href({...selected, [link.dataset.addonAdd]: 1});
    });
    panel.querySelectorAll('[data-addon-remove]').forEach(button => {
      button.hidden = !chosen.has(button.dataset.addonRemove);
    });
    request.hidden = !chosen.size;
    request.href = href(selected);
    notice.hidden = true;
    if (!chosen.size) {
      summary.textContent = 'Cada mini-plan se suma una sola vez por cuenta y se renueva cada mes.';
      if (contact && !(window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams).has('company_products')) contact.hidden = true;
      return;
    }
    summary.textContent = 'Comparando los mini-planes elegidos…';
    try {
      await window.HooklightProductAccess?.ready;
      const code = window.HooklightProductAccess?.state().ent?.plan?.code;
      const plan = ['free', 'plus'].includes(code) ? code : 'free';
      const response = await fetch(base + '/v1/plans/addons/recommendation?selection=' + encodeURIComponent(JSON.stringify(selected)) + '&base_plan=' + plan + '&audience=person');
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (current !== version) return;
      summary.textContent = `Sueltos elegidos: ${usd(result.total_usd)} / mes.`;
      if (result.recommended_plan) {
        const recommended = result.recommended_plan;
        notice.querySelector('p').textContent = `Por casi lo mismo, el ${recommended.name} te da todo ilimitado. ${usd(recommended.price_usd)} / mes, con los topes técnicos diarios de seguridad.`;
        if (window.HooklightPlanFlow) notice.querySelector('a').href = window.HooklightPlanFlow.href({aud: 'persona', plan: 'plus'});
        notice.hidden = false;
      }
      if (contact && (window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams).has('addons')) {
        contact.replaceChildren(summary.cloneNode(true));
        if (!notice.hidden) contact.append(notice.cloneNode(true));
        contact.hidden = false;
      }
    } catch {
      if (current === version) summary.textContent = 'No pudimos comparar los precios. Volvé a elegir un mini-plan para reintentar.';
    }
  }
  document.addEventListener('click', event => {
    const link = event.target.closest('#productos-sueltos-personas [data-addon-add]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    chosen.add(link.dataset.addonAdd);
    refresh(); // Update the contact link before its existing click handler reads it.
  }, true);
  panel.querySelectorAll('[data-addon-remove]').forEach(button => button.addEventListener('click', () => {
    chosen.delete(button.dataset.addonRemove);
    if (window.HooklightPlanFlow?.isPage) {
      window.HooklightPlanFlow.choose({aud: 'persona', plan: 'sueltos', productos: [...chosen].map(code => code === 'verify_pack_30' ? 'verify' : 'guard')}, {replace: true, scroll: false});
      return;
    }
    if (new URL(location.href).searchParams.has('addons')) {
      history.replaceState(null, '', href(selection()));
      window.dispatchEvent(new Event('hooklight-contact-intent'));
    }
    refresh();
  }));
  function restore() {
    chosen.clear();
    const params = window.HooklightPlanFlow?.contactParams() || new URL(location.href).searchParams;
    try {
      const selected = JSON.parse(params.get('addons') || '{}');
      catalog.forEach(p => { if (Number.isInteger(selected?.[p.code]) && selected[p.code] > 0) chosen.add(p.code); });
      if (params.has('addons') && !window.HooklightPlanFlow?.isPage) {
        history.replaceState(null, '', href(selection()));
        window.dispatchEvent(new Event('hooklight-contact-intent'));
      }
    } catch { /* Invalid links do not select mini-plans. */ }
    refresh();
  }
  fetch(base + '/v1/plans/addons').then(async response => {
    if (!response.ok) throw new Error();
    catalog = await response.json();
    panel.querySelectorAll('[data-addon-add]').forEach(link => {
      const product = catalog.find(p => p.code === link.dataset.addonAdd);
      link.hidden = !product;
      if (!product) return;
      const card = link.closest('.plan-product');
      card.querySelector('.plan-product-price').textContent = `${usd(product.price_usd)} / mes`;
      card.querySelector('[data-addon-quota]').textContent = `${product.quota} ${product.product_code === 'verify' ? 'consultas' : 'revisiones'} por mes`;
    });
    restore();
  }).catch(() => { summary.textContent = 'El catálogo personal no está disponible. Intentá nuevamente más tarde.'; });
  window.addEventListener('popstate', restore);
  window.addEventListener('hooklight-plan-state', restore);
  window.addEventListener('hooklight-product-context', refresh);
})();
