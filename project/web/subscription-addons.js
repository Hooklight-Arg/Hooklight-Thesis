/* Catalog prices and the covering plan are resolved by the server. */
(() => {
  const panel = document.getElementById('productos-sueltos-personas');
  if (!panel) return;
  const base = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (['127.0.0.1', 'localhost'].includes(location.hostname) && location.port === '8765'
      ? 'http://127.0.0.1:8010' : location.origin);
  const controls = [...document.querySelectorAll('[data-addon-quantity]')];
  const summary = panel.querySelector('[data-addon-summary]');
  const notice = panel.querySelector('[data-addon-recommendation]');
  const request = panel.querySelector('[data-addon-request]');
  const contactNotice = document.querySelector('[data-contact-addon-notice]');
  const companySummary = document.querySelector('[data-addon-summary-company]');
  const companyNotice = document.querySelector('[data-addon-recommendation-company]');
  const companyRequest = document.querySelector('[data-addon-request-company]');
  const usd = value => `USD ${new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2}).format(value)}`;
  let catalog = [];
  let version = 0;
  let audience = 'person';
  let personas = 10;
  function mirror() {
    if (!companySummary) return;
    companySummary.textContent = summary.textContent;
    companyNotice.hidden = notice.hidden;
    companyNotice.replaceChildren(...[...notice.childNodes].map(node => node.cloneNode(true)));
    companyRequest.hidden = request.hidden;
    companyRequest.href = request.href;
  }
  const selected = () => Object.fromEntries(controls.filter(el => el.valueAsNumber > 0)
    .map(el => [el.dataset.addonQuantity, el.valueAsNumber]));
  function selectedTeamSize() {
    const tier = document.querySelector('[name="tramo-pro"]:checked');
    const size = tier?.value === '101' ? document.getElementById('pro-size').valueAsNumber : Number(tier?.value);
    return Number.isInteger(size) && size >= 1 && size <= 1000000 ? size : 10;
  }
  function href(selection, targetAudience = audience) {
    const url = new URL(location.pathname, location.origin);
    const codes = Object.keys(selection);
    url.searchParams.set('contact', catalog.find(p => p.code === codes[0])?.product_code || 'verify');
    url.searchParams.set('addons', JSON.stringify(selection));
    url.searchParams.set('addon_audience', targetAudience);
    if (targetAudience === 'company') url.searchParams.set('addon_personas', personas);
    url.hash = 'contacto';
    return url.pathname + url.search + url.hash;
  }
  async function refresh() {
    const current = ++version;
    if (controls.some(el => !Number.isInteger(el.valueAsNumber) || el.valueAsNumber < 0 || el.valueAsNumber > 100)) {
      request.hidden = true;
      notice.hidden = true;
      summary.textContent = 'Ingresá una cantidad entera de 0 a 100 packs.';
      mirror();
      return;
    }
    const selection = selected();
    document.querySelectorAll('[data-addon-add]').forEach(link => {
      const code = link.dataset.addonAdd;
      link.href = href({...selection, [code]: Math.max(1, selection[code] || 0)}, link.closest('#planes-empresas') ? 'company' : 'person');
    });
    request.hidden = !Object.keys(selection).length;
    request.href = href(selection);
    notice.hidden = true;
    if (!Object.keys(selection).length) {
      summary.textContent = 'Elegí cuántos packs querés sumar a tu plan.';
      mirror();
      return;
    }
    summary.textContent = 'Calculando el total mensual…';
    mirror();
    try {
      await window.HooklightProductAccess?.ready;
      const currentPlan = window.HooklightProductAccess?.state().ent?.plan?.code;
      const basePlan = ['free', 'plus', 'pro', 'clients'].includes(currentPlan) ? currentPlan : 'free';
      const response = await fetch(base + '/v1/plans/addons/recommendation?selection=' + encodeURIComponent(JSON.stringify(selection)) + '&base_plan=' + basePlan + '&audience=' + audience + '&personas=' + personas);
      if (!response.ok) throw new Error();
      const result = await response.json();
      if (version !== current) return;
      summary.textContent = `Sueltos elegidos: ${usd(result.total_usd)} / mes.`;
      if (result.recommended_plan) {
        const plan = result.recommended_plan;
        notice.querySelector('p').textContent = plan.code === 'plus'
          ? `Por casi lo mismo, el ${plan.name} te da todo ilimitado. ${usd(plan.price_usd)} / mes, con los topes técnicos diarios de seguridad.`
          : `Te conviene el ${plan.name}: Verify y Guard sin tope comercial. ${usd(plan.price_usd)} / mes. Se mantienen los límites técnicos de seguridad.`;
        notice.querySelector('a').href = `?contact=${encodeURIComponent(plan.code)}${plan.code === 'pro' ? '&pro_size=' + personas : ''}#contacto`;
        notice.querySelector('a').textContent = `Quiero ${plan.name}`;
        notice.querySelector('a').dataset.contactNeed = plan.code;
        notice.hidden = false;
      }
      if (contactNotice && new URL(location.href).searchParams.has('addons')) {
        contactNotice.replaceChildren(summary.cloneNode(true));
        if (!notice.hidden) contactNotice.append(notice.cloneNode(true));
        contactNotice.hidden = false;
      }
      mirror();
    } catch {
      if (version === current) summary.textContent = 'No pudimos comparar los precios. Volvé a elegir los packs para reintentar.';
      mirror();
    }
  }
  controls.forEach(el => el.addEventListener('input', () => {
    audience = el.closest('#planes-empresas') ? 'company' : 'person';
    if (audience === 'company') {
      personas = selectedTeamSize();
    }
    controls.filter(other => other !== el && other.dataset.addonQuantity === el.dataset.addonQuantity).forEach(other => {other.value = el.value;});
    if (!Number.isInteger(el.valueAsNumber) || el.valueAsNumber < 0 || el.valueAsNumber > 100) {
      el.setAttribute('aria-invalid', 'true');
      request.hidden = true;
      version++;
      notice.hidden = true;
      summary.textContent = 'Ingresá una cantidad entera de 0 a 100 packs.';
      mirror();
      return;
    }
    controls.filter(other => other.dataset.addonQuantity === el.dataset.addonQuantity).forEach(other => other.removeAttribute('aria-invalid'));
    refresh();
  }));
  document.addEventListener('click', event => {
    const link = event.target.closest('[data-addon-add]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    const control = controls.find(el => el.dataset.addonQuantity === link.dataset.addonAdd);
    audience = link.closest('#planes-empresas') ? 'company' : 'person';
    personas = selectedTeamSize();
    control.value = Math.max(1, Number(control.value) || 0);
    controls.filter(other => other.dataset.addonQuantity === control.dataset.addonQuantity).forEach(other => {other.value = control.value;});
    control.removeAttribute('aria-invalid');
    const selection = selected();
    link.href = href(selection);
    refresh();
  }, true);
  function restore() {
    const params = new URL(location.href).searchParams;
    audience = params.get('addon_audience') === 'company' ? 'company' : 'person';
    personas = Number(params.get('addon_personas')) || 10;
    let selection = {};
    try { selection = JSON.parse(new URL(location.href).searchParams.get('addons') || '{}'); } catch { /* Ignore malformed links. */ }
    controls.forEach(el => {
      const n = selection?.[el.dataset.addonQuantity];
      el.value = Number.isInteger(n) && n >= 1 && n <= 100 ? n : 0;
    });
    refresh();
  }
  fetch(base + '/v1/plans/addons').then(async response => {
    if (!response.ok) throw new Error();
    catalog = await response.json();
    for (const control of controls) {
      const product = catalog.find(p => p.code === control.dataset.addonQuantity);
      const card = control.closest('.plan-product');
      control.disabled = !product;
      card.querySelector('[data-addon-add]').hidden = !product;
      if (!product) continue;
      card.querySelector('.plan-product-price').textContent = `${usd(product.price_usd)} / mes`;
      card.querySelector('[data-addon-quota]').textContent = `${product.quota} ${product.product_code === 'verify' ? 'consultas' : 'revisiones'} por mes`;
    }
    restore();
  }).catch(() => { summary.textContent = 'El catálogo de sueltos no está disponible. Intentá nuevamente más tarde.'; mirror(); });
  window.addEventListener('popstate', restore);
  window.addEventListener('hooklight-product-context', refresh);
  document.querySelectorAll('[name="tramo-pro"], #pro-size').forEach(control => control.addEventListener('input', () => {
    if (audience !== 'company') return;
    personas = selectedTeamSize();
    refresh();
  }));
  document.querySelectorAll('#tab-personas, #tab-empresas').forEach(tab => tab.addEventListener('click', () => {
    audience = tab.id === 'tab-empresas' ? 'company' : 'person';
    personas = selectedTeamSize();
    refresh();
  }));
})();
