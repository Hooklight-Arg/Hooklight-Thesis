/* B4 · Inscripción de partners (formulario público abierto por la invitación de Hooklight).
   Reutiliza la lógica del formulario institucional: selects encadenados de ubicación (mismo
   catálogo), lectura del logo como miniatura PNG y lectura obligatoria del documento antes de
   aceptar. El token llega en el fragmento (#invite=…) y se saca de la barra apenas se lee. */
(() => {
  const $ = selector => document.querySelector(selector);
  const form = $('#enroll-form'), state = $('#state'), status = $('#status');
  const match = location.hash.match(/invite=([A-Za-z0-9_-]{43})/);
  const token = match && match[1];
  if (match) history.replaceState({}, '', location.pathname);

  // Ubicación: mismo catálogo y misma lógica que intake.js.
  const locations = window.HooklightLocations || {};
  const country = $('#country'), province = $('#province'), department = $('#department');
  function fillSelect(select, values, placeholder) {
    select.replaceChildren(new Option(placeholder, '', true, true));
    select.options[0].disabled = true;
    values.forEach(value => select.add(new Option(value, value)));
    select.disabled = false;
  }
  Object.keys(locations).forEach(name => country.add(new Option(name, name)));
  country.addEventListener('change', () => {
    fillSelect(province, Object.keys(locations[country.value] || {}), 'Pulse para seleccionar');
    department.replaceChildren(new Option('Primero seleccione una provincia', ''));
    department.disabled = true;
  });
  province.addEventListener('change', () => {
    fillSelect(department, locations[country.value]?.[province.value] || [], 'Pulse para seleccionar');
    suggestLocalities();
  });

  // Localidad: sugerencias oficiales (Georef AR) según el departamento; si no figura, se escribe igual.
  // Lista propia (no <datalist>) para que se vea como el resto del formulario y se filtre al escribir.
  const localities = window.HooklightLocalities || {}, suggestions = $('#locality-suggestions'), localityHelp = $('#locality-help');
  const localityInput = $('#locality');
  const plain = text => text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  let available = [], shown = [], active = -1;
  function closeList() { suggestions.hidden = true; localityInput.setAttribute('aria-expanded', 'false'); localityInput.removeAttribute('aria-activedescendant'); active = -1; }
  function mark(index) {
    active = index;
    [...suggestions.children].forEach((item, i) => item.setAttribute('aria-selected', String(i === index)));
    const item = suggestions.children[index];
    if (item && item.id) { localityInput.setAttribute('aria-activedescendant', item.id); item.scrollIntoView({block: 'nearest'}); }
  }
  function openList() {
    if (!available.length) { closeList(); return; }
    const typed = plain(localityInput.value.trim());
    shown = typed ? available.filter(name => plain(name).includes(typed)) : available.slice();
    suggestions.replaceChildren(...(shown.length ? shown.map((name, i) => {
      const item = document.createElement('li');
      item.id = 'locality-option-' + i; item.setAttribute('role', 'option'); item.setAttribute('aria-selected', 'false');
      item.textContent = name;
      item.addEventListener('mousedown', event => { event.preventDefault(); choose(name); });
      return item;
    }) : [Object.assign(document.createElement('li'), {className: 'empty', textContent: 'No está en la lista: dejala escrita así.'})]));
    suggestions.hidden = false; localityInput.setAttribute('aria-expanded', 'true'); active = -1;
  }
  function choose(name) { localityInput.value = name; closeList(); }
  localityInput.addEventListener('focus', openList);
  localityInput.addEventListener('click', openList);
  localityInput.addEventListener('input', openList);
  localityInput.addEventListener('blur', closeList);
  localityInput.addEventListener('keydown', event => {
    if (event.key === 'Escape') { closeList(); return; }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (suggestions.hidden) openList();
      if (!shown.length) return;
      mark(event.key === 'ArrowDown' ? Math.min(shown.length - 1, active + 1) : Math.max(0, active - 1));
    } else if (event.key === 'Enter' && !suggestions.hidden && active >= 0) {
      event.preventDefault(); choose(shown[active]);
    }
  });
  function suggestLocalities() {
    available = localities[country.value]?.[province.value]?.[department.value] || [];
    closeList();
    localityHelp.textContent = !department.value ? 'Elegí primero el departamento para ver las localidades.'
      : available.length ? 'Tocá el campo para ver las localidades de ' + department.value + ', o escribí la tuya si no está.'
      : 'Escribí el nombre de tu localidad.';
  }
  country.addEventListener('change', suggestLocalities);
  department.addEventListener('change', () => {
    const locality = form.elements.locality;
    if (locality.value && !(localities[country.value]?.[province.value]?.[department.value] || []).includes(locality.value)) locality.value = '';
    suggestLocalities();
  });

  // Logo: misma lectura que el formulario institucional (miniatura PNG de hasta 128 px).
  const logoInput = $('#organization-logo');
  let organizationLogo = null, logoReading = false, logoTicket = 0;
  function clearLogo() {
    logoTicket++; organizationLogo = null; logoReading = false;
    logoInput.value = ''; logoInput.setCustomValidity('');
    $('#organization-logo-preview').hidden = true;
    $('#organization-logo-preview').removeAttribute('src');
    $('[data-logo-placeholder]').hidden = false;
    $('#remove-organization-logo').hidden = true;
    $('#organization-logo-status').textContent = '';
  }
  $('#remove-organization-logo').onclick = clearLogo;
  logoInput.addEventListener('change', async () => {
    const file = logoInput.files[0], ticket = ++logoTicket;
    organizationLogo = null; logoInput.setCustomValidity('');
    $('#organization-logo-preview').hidden = true;
    $('[data-logo-placeholder]').hidden = false;
    if (!file) { clearLogo(); return; }
    logoReading = true;
    $('#remove-organization-logo').hidden = false;
    $('#organization-logo-status').textContent = 'Leyendo logo…';
    try {
      if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) throw new Error('El logo debe ser PNG, JPG o WebP.');
      if (file.size > 2 * 1024 * 1024) throw new Error('El logo puede pesar hasta 2 MB.');
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error('No se pudo leer el logo.'));
        reader.readAsDataURL(file);
      });
      const image = await new Promise((resolve, reject) => {
        const img = new Image(); img.onload = () => resolve(img); img.onerror = () => reject(new Error('No se pudo leer el logo.')); img.src = data;
      });
      if (image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 4000000)
        throw new Error('El logo debe tener hasta 4 millones de píxeles y 4096 píxeles por lado.');
      if (ticket !== logoTicket) return;
      const scale = Math.min(1, 128 / image.naturalWidth, 128 / image.naturalHeight), canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
      organizationLogo = canvas.toDataURL('image/png');
      const preview = $('#organization-logo-preview'); preview.src = organizationLogo; preview.hidden = false;
      $('[data-logo-placeholder]').hidden = true;
      $('#organization-logo-status').textContent = 'Logo listo.';
    } catch (error) {
      if (ticket !== logoTicket) return;
      logoInput.setCustomValidity(error.message);
      $('#organization-logo-status').textContent = error.message;
    } finally { if (ticket === logoTicket) logoReading = false; }
  });

  // Términos: hay que abrirlos antes de aceptarlos, como el documento informativo institucional.
  const accepts = form.elements.accepts_terms;
  const opened = () => {
    accepts.disabled = false;
    $('#terms-status').textContent = 'Términos abiertos: ya podés aceptarlos.';
    $('#terms-status').classList.add('opened');
  };
  $('#terms-link').addEventListener('click', opened);
  form.querySelector('[data-terms]').addEventListener('click', opened);

  async function post(path, body) {
    const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body), referrerPolicy: 'no-referrer', cache: 'no-store'});
    let result = null;
    try { result = await response.json(); } catch (_) { /* respuesta sin cuerpo */ }
    if (!response.ok) {
      const error = new Error(result && typeof result.detail === 'string' ? result.detail
        : 'No se pudo completar. Revisá los datos e intentá de nuevo.');
      error.status = response.status;
      throw error;
    }
    return result;
  }
  const show = (text, tone = '') => { state.textContent = text; state.className = 'state-message ' + tone; state.hidden = !text; };

  // Después de enviar: fuera el formulario y el aviso de lectura; quedan la confirmación y las descargas.
  function finished(result) {
    form.hidden = true; show('');
    $('#terms-block').hidden = true; $('#lead').hidden = true;
    $('#done-email').textContent = result.contact_email || '';
    const receipt = $('#download-receipt');
    if (result.receipt_pdf_base64) {
      receipt.href = 'data:application/pdf;base64,' + result.receipt_pdf_base64;
      receipt.download = result.receipt_filename || 'constancia_inscripcion_partner.pdf';
      receipt.hidden = false;
    }
    $('#done').hidden = false;
    window.scrollTo({top: 0, behavior: 'smooth'});
  }

  async function start() {
    if (!token) { show('Este enlace no es válido. Pedile a Hooklight una invitación nueva.', 'error'); return; }
    try {
      const data = await post('/v1/partner-enrollment/open', {token});
      if (data.already_submitted) { finished(data); return; }
      form.elements.contact_email.value = data.contact_email || '';
      if (data.contact_name) form.elements.contact_name.value = data.contact_name;
      show('');
      $('#terms-block').hidden = false;
      form.hidden = false;
    } catch (error) { show(error.message, 'error'); }
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    status.className = ''; status.textContent = '';
    if (logoReading) { status.textContent = 'Esperá a que termine de leerse el logo.'; return; }
    if (accepts.disabled) { status.textContent = 'Abrí los Términos del Programa antes de aceptarlos.'; return; }
    if (!form.reportValidity()) return;
    const fields = form.elements, value = name => fields[name].value.trim() || null;
    const body = {
      partner_type: fields.partner_type.value,
      token, legal_name: value('legal_name'), cuit: value('cuit'), website: value('website'), industry: value('industry'),
      country: fields.country.value, province: fields.province.value, department: fields.department.value,
      locality: value('locality'), logo: organizationLogo, contact_name: value('contact_name'),
      contact_role: value('contact_role'), contact_email: value('contact_email'), contact_phone: value('contact_phone'),
      accepts_terms: fields.accepts_terms.checked, declares_authority: fields.declares_authority.checked};
    const button = form.querySelector('[type=submit]');
    button.disabled = true; status.className = 'working'; status.textContent = 'Enviando…';
    try {
      const result = await post('/v1/partner-enrollment/submit', body);
      finished(result);
    } catch (error) {
      status.className = ''; status.textContent = error.message;
      if (error.status === 410) { form.hidden = true; show(error.message, 'error'); }
      if (error.status === 409) { form.hidden = true; show(error.message, 'success'); }
    } finally { button.disabled = false; }
  });

  start();
})();
