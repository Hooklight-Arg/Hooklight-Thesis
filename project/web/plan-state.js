/* Shared, URL-safe selection model; prices always come from the existing catalogs. */
(function(root) {
  const products = ['verify', 'guard', 'academy', 'simulator'];
  const aliases = {simulation: 'simulator'};
  const audiences = {persona: 'persona', person: 'persona', empresa: 'empresa', company: 'empresa', partner: 'partner'};
  const plans = {gratis: 'free', free: 'free', plus: 'plus', pro: 'pro', sueltos: 'sueltos',
    referido: 'referred', referred: 'referred', partner_referred: 'referred', revendedor: 'reseller', reseller: 'reseller', partner_reseller: 'reseller'};
  function normalize(input = {}) {
    const aud = audiences[input.aud] || 'empresa';
    const rawProducts = Array.isArray(input.productos) ? input.productos : String(input.productos || '').split(',');
    const selected = products.filter(code => rawProducts.map(p => aliases[p] || p).includes(code) && (aud !== 'persona' || ['verify', 'guard'].includes(code)));
    const allowed = aud === 'persona' ? ['free', 'plus', 'sueltos'] : aud === 'empresa' ? ['pro', 'sueltos'] : ['referred', 'reseller'];
    let plan = plans[input.plan];
    if (!allowed.includes(plan)) plan = selected.length && aud !== 'partner' ? 'sueltos' : allowed[0];
    if (plan === 'sueltos' && !selected.length) plan = allowed[0];
    const size = Number(input.tramo);
    return {aud, plan, tramo: Number.isInteger(size) && size >= 1 && size <= 1000000 ? size : 10,
      productos: plan === 'sueltos' ? selected : []};
  }
  function read(url) {
    const params = url.searchParams;
    let selected = params.get('productos') || '';
    let aud = params.get('aud');
    let plan = params.get('plan');
    const contact = params.get('contact');
    if (!aud) aud = ['referred', 'reseller'].includes(plans[plan]) || contact?.startsWith('partner_') ? 'partner'
      : ['free', 'plus'].includes(plans[plan]) || contact === 'plus' || params.has('addons') ? 'persona' : 'empresa';
    if (!plan && ['plus', 'pro', 'partner_referred', 'partner_reseller'].includes(contact)) plan = contact;
    if (!selected && params.has('company_products')) selected = params.get('company_products');
    if (!selected && params.has('addons')) {
      try {
        const addons = JSON.parse(params.get('addons'));
        selected = ['verify', 'guard'].filter(code => Number(addons[code === 'verify' ? 'verify_pack_30' : 'guard_pack_60']) > 0).join(',');
      } catch { /* Malformed links cannot create an entitlement. */ }
    }
    if (!params.size && url.hash === '#plan-gratis') { aud = 'persona'; plan = 'free'; }
    return normalize({aud, plan, productos: selected, tramo: params.get('tramo') || params.get('company_size') || params.get('pro_size')});
  }
  function href(input) {
    const state = normalize(input);
    const params = new URLSearchParams({aud: state.aud, plan: state.plan});
    if (state.aud === 'empresa') params.set('tramo', state.tramo);
    if (state.productos.length) params.set('productos', state.productos.join(','));
    return '/planes?' + params + '#resumen-suscripcion';
  }
  function contactParams(input) {
    const s = normalize(input);
    const p = new URLSearchParams();
    if (s.plan === 'free') return p;
    if (s.plan === 'referred' || s.plan === 'reseller') p.set('contact', 'partner_' + s.plan);
    else if (s.plan !== 'sueltos') {
      p.set('contact', s.plan);
      if (s.plan === 'pro') p.set('pro_size', s.tramo);
    } else if (s.aud === 'persona') {
      p.set('contact', s.productos[0]);
      p.set('addons', JSON.stringify(Object.fromEntries(s.productos.map(code => [code === 'verify' ? 'verify_pack_30' : 'guard_pack_60', 1]))));
    } else {
      p.set('contact', s.productos[0]);
      p.set('company_size', s.tramo);
      p.set('company_products', s.productos.map(code => code === 'simulator' ? 'simulation' : code).join(','));
    }
    return p;
  }
  function summary(input, data) {
    const s = normalize(input);
    const byCode = (list, code) => list?.find(row => row.code === code);
    const model = {state: s, details: [], advice: null, comparison: null, contact: s.plan !== 'free', ready: false};
    if (s.aud === 'partner') {
      const plan = byCode(data.partners, s.plan);
      if (!plan || plan.price_usd == null) return model;
      return {...model, ready: true, name: plan.name, price: Number(plan.price_usd),
        details: [`${plan.commission_percent}% de comisión`, plan.pays_console ? 'Consola Partner incluida en la modalidad.' : 'Sin costo de consola.']};
    }
    if (s.aud === 'empresa') {
      const quote = data.company;
      if (!quote || quote.personas !== s.tramo) return model;
      const chosen = s.plan === 'pro' ? quote.products : quote.products.filter(p => s.productos.includes(p.code === 'simulation' ? 'simulator' : p.code));
      const total = quote.contact_required ? null : chosen.reduce((sum, p) => sum + Number(p.price_usd), 0);
      return {...model, ready: true, name: s.plan === 'pro' ? 'Pro' : chosen.map(p => p.name).join(' + '),
        price: quote.contact_required ? null : s.plan === 'pro' ? Number(quote.pro_price_usd) : total,
        details: [`Para ${quote.team_label}`, ...chosen.map(p => p.name)], comparison: quote.comparison,
        advice: s.plan === 'sueltos' && total !== null && total >= Number(quote.pro_price_usd)
          ? {state: {...s, plan: 'pro', productos: []}, name: 'Pro', price: Number(quote.pro_price_usd)} : null};
    }
    if (s.plan !== 'sueltos') {
      const plan = byCode(data.plans, s.plan);
      if (!plan || plan.price_usd == null) return model;
      return {...model, ready: true, name: plan.name, price: Number(plan.price_usd),
        details: ['Verify y Guard', s.plan === 'plus' ? 'Sin tope comercial, con los límites técnicos de seguridad existentes.' : 'Usá el registro Gratis que ya conocés.']};
    }
    const selected = s.productos.map(code => byCode(data.addons, code === 'verify' ? 'verify_pack_30' : 'guard_pack_60'));
    const plus = byCode(data.plans, 'plus');
    if (!plus || selected.some(p => !p)) return model;
    const total = selected.reduce((sum, p) => sum + Number(p.price_usd), 0);
    return {...model, ready: true, name: selected.map(p => p.name).join(' + '), price: total,
      details: selected.map(p => `${p.name}: ${p.quota} ${p.product_code === 'verify' ? 'consultas' : 'revisiones'} por mes`),
      advice: data.currentPlan !== 'plus' && total >= Number(plus.price_usd)
        ? {state: {...s, plan: 'plus', productos: []}, name: plus.name, price: Number(plus.price_usd)} : null};
  }
  const api = {normalize, read, href, contactParams, summary};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.HooklightPlanState = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
