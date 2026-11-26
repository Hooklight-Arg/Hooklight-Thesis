/* Commercial plan labels use the backend's rolling windows. */
(() => {
  const period = hours => ({24: 'por día', 168: 'por semana', 720: 'por mes'})[hours] ?? `cada ${hours} horas`;
  const formatNumber = new Intl.NumberFormat('es-AR', {maximumFractionDigits: 2});
  const formatUsd = value => `USD ${formatNumber.format(value)}`;
  const base = document.querySelector('meta[name=hooklight-api-base]')?.content ||
    (['localhost', '127.0.0.1'].includes(location.hostname) && location.port === '8765'
      ? 'http://127.0.0.1:8010' : location.origin);

  async function fetchJson(path, options) {
    const response = await fetch(base + path, options);
    if (!response.ok) throw new Error('Planes no disponibles');
    return response.json();
  }

  fetchJson('/v1/verify/plans').then(plans => {
    for (const plan of plans) {
      let verify;
      if (plan.verify_limit === null) {
        verify = 'ilimitado';
      } else if (Number.isInteger(plan.verify_limit) && Number.isInteger(plan.verify_window_hours)) {
        verify = `${formatNumber.format(plan.verify_limit)} ${plan.verify_limit === 1 ? 'consulta' : 'consultas'} ${period(plan.verify_window_hours)}`;
      }
      document.querySelectorAll(`[data-verify-plan="${plan.code}"]`).forEach(node => {
        if (!verify) return;
        const prefix = node.dataset.verifyPrefix ?? 'Verify';
        node.textContent = prefix ? `${prefix}: ${verify}` : verify[0].toUpperCase() + verify.slice(1);
      });

      if (plan.price_usd != null) {
        document.querySelectorAll(`[data-plan-price="${plan.code}"]`).forEach(node => {
          node.textContent = formatUsd(plan.price_usd);
        });
      }

      if (Object.hasOwn(plan, 'guard_limit')) {
        let guard = 'sin tope comercial';
        if (plan.guard_available === false) guard = 'no disponible';
        else if (plan.guard_limit != null) {
          guard = `${formatNumber.format(plan.guard_limit)} ${plan.guard_limit === 1 ? 'revisión' : 'revisiones'} ${period(plan.guard_window_hours)}`;
        }
        document.querySelectorAll(`[data-guard-plan="${plan.code}"]`).forEach(node => {
          const prefix = node.dataset.guardPrefix ?? 'Guard';
          node.textContent = prefix ? `${prefix}: ${guard}` : guard[0].toUpperCase() + guard.slice(1);
        });
      }
    }
  }).catch(() => {}); // Keep the catalog copy readable when the API is unavailable.

  const quote = document.querySelector('[data-pro-quote]');
  if (!quote) return;

  const customTier = quote.querySelector('#tramo-pro-mas');
  const sizeField = quote.querySelector('.plan-quote-size');
  const size = quote.querySelector('#pro-size');
  const output = quote.querySelector('output');
  const retry = quote.querySelector('.plan-quote-retry');
  let request;
  let timer;

  function refreshQuote(delay = 0) {
    clearTimeout(timer);
    request?.abort();
    retry.hidden = true;
    sizeField.hidden = !customTier.checked;

    const people = customTier.checked ? size.valueAsNumber
      : Number(quote.querySelector('input[name="tramo-pro"]:checked').value);
    if (customTier.checked && (!Number.isSafeInteger(people) || people < Number(size.min))) {
      size.setAttribute('aria-invalid', 'true');
      output.dataset.state = 'message';
      output.textContent = 'Ingresá una cantidad entera de 101 o más.';
      return;
    }

    size.removeAttribute('aria-invalid');
    output.dataset.state = 'message';
    output.textContent = 'Calculando cotización…';
    request = new AbortController();
    const {signal} = request;

    timer = setTimeout(async () => {
      try {
        const result = await fetchJson(`/v1/plans/pro/quote?personas=${people}`, {signal});
        if (signal.aborted) return;
        const price = Number(result.price_usd);
        if (result.currency !== 'USD' || result.price_usd == null ||
            !Number.isFinite(price) || price < 0 || result.personas !== people) {
          throw new Error('Cotización inválida');
        }
        output.textContent = formatUsd(price);
        delete output.dataset.state;
      } catch {
        if (signal.aborted) return;
        output.textContent = 'La cotización no está disponible en este momento.';
        retry.hidden = false;
      }
    }, delay);
  }

  quote.querySelector('.plan-tramos').addEventListener('change', () => refreshQuote());
  size.addEventListener('input', () => refreshQuote(250));
  retry.addEventListener('click', () => refreshQuote());
  refreshQuote();
})();
