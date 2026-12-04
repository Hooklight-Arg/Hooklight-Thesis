/* Referral context is carried to the server; it does not change prices or permissions. */
(() => {
  const key = 'hooklight_partner_referral';
  const base = document.querySelector('meta[name=hooklight-api-base]')?.content ||
    (['127.0.0.1','localhost'].includes(location.hostname) && location.port === '8765' ? 'http://127.0.0.1:8010' : location.origin);
  const incoming = new URL(location.href).searchParams.get('ref');
  if (incoming !== null) sessionStorage.setItem(key,incoming.trim().toUpperCase());
  const bindings = [];
  let version = 0;
  const code = () => sessionStorage.getItem(key)?.trim().toUpperCase() || null;
  const banner = document.createElement('aside');
  banner.className = 'referral-context section-shell';
  banner.setAttribute('role','status');
  banner.hidden = true;
  document.querySelector('main')?.prepend(banner);
  async function validate() {
    const ticket = ++version;
    const value = code();
    if (!value) { banner.hidden = true; for (const item of bindings) item.status.textContent = ''; return; }
    let text;
    try {
      const response = await fetch(base+'/v1/public/partner-referrals/'+encodeURIComponent(value),{cache:'no-store'});
      if (!response.ok) throw new Error();
      const partner = await response.json();
      text = 'Partner de origen: '+partner.partner_name+'. Pagás el mismo precio de lista.';
    } catch { text = 'Revisá el código de Partner. Podés corregirlo o dejarlo vacío para continuar sin referido.'; }
    if (ticket !== version) return;
    banner.textContent = text; banner.hidden = false;
    for (const item of bindings) item.status.textContent = text;
  }
  function bind(root) {
    if (!root || root.dataset.referralBound) return;
    const input = root.querySelector('[name=referral_code]');
    const status = root.querySelector('[data-referral-status]');
    if (!input || !status) return;
    root.dataset.referralBound = 'true';
    input.value = code() || '';
    bindings.push({input,status});
    input.addEventListener('input',()=>{
      const value = input.value.trim().toUpperCase();
      if (value) sessionStorage.setItem(key,value); else sessionStorage.removeItem(key);
      for (const item of bindings) { if (item.input !== input) item.input.value = value; item.status.textContent = ''; }
      version++;
    });
    input.addEventListener('change',validate);
    void validate();
  }
  window.HooklightReferral = {code,bind};
  document.querySelectorAll('[data-referral-fields]').forEach(bind);
  void validate();
})();
