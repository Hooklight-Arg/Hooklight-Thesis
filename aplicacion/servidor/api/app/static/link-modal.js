(function (root) {
  'use strict';

  const icons = {
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
  };
  const icon = name => '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + icons[name] + '</svg>';
  const date = new Intl.DateTimeFormat('es-AR', {
    day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'America/Argentina/Buenos_Aires',
  });

  // Pass the result of the existing link endpoint. The URL is copied only on request.
  function open({ title, intro, url, expiresAt, sentTo, emailed }) {
    const previous = document.activeElement;
    const dialog = document.createElement('dialog');
    dialog.className = 'hooklight-link-modal';
    dialog.setAttribute('aria-label', title);
    dialog.innerHTML = '<h2></h2><p data-intro></p><label>Enlace<div class="hooklight-link-field"><input readonly><button type="button" aria-label="Copiar enlace"></button></div></label><p class="hooklight-link-status" aria-live="polite"></p><p data-delivery></p><p data-expiry></p><footer><button class="button secondary" type="button" autofocus>Cerrar</button></footer>';
    dialog.querySelector('h2').textContent = title;
    dialog.querySelector('[data-intro]').textContent = intro;
    const field = dialog.querySelector('input');
    field.setAttribute('aria-label', 'Enlace');
    field.value = new URL(url, location.origin).href;
    const copy = dialog.querySelector('[aria-label="Copiar enlace"]');
    const close = dialog.querySelector('footer button');
    const status = dialog.querySelector('[aria-live]');
    const delivery = dialog.querySelector('[data-delivery]');
    if (emailed && sentTo) {
      const recipient = document.createElement('strong');
      recipient.textContent = sentTo;
      delivery.append('Enviamos el formulario a ', recipient, '.');
    } else {
      delivery.textContent = emailed ? 'Enviamos el formulario al contacto de la empresa.' :
        'No pudimos enviar el correo. Compartí el enlace a mano.';
    }
    const expiry = dialog.querySelector('[data-expiry]');
    const expiration = expiresAt && new Date(expiresAt);
    expiry.hidden = !expiration || !Number.isFinite(expiration.getTime());
    if (!expiry.hidden) expiry.textContent = 'Vence el ' + date.format(expiration) + '.';

    let reset;
    copy.innerHTML = icon('copy');
    copy.onclick = async () => {
      clearTimeout(reset);
      try {
        await navigator.clipboard.writeText(field.value);
        if (!dialog.open) return;
        copy.innerHTML = icon('check');
        status.textContent = 'Copiado';
        reset = setTimeout(() => {
          copy.innerHTML = icon('copy');
          status.textContent = '';
        }, 2000);
      } catch {
        field.select();
        status.textContent = 'Copiá el enlace seleccionado.';
      }
    };
    close.onclick = () => dialog.close();
    dialog.onkeydown = event => {
      if (event.key !== 'Tab') return;
      const first = field;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        close.focus();
      } else if (!event.shiftKey && document.activeElement === close) {
        event.preventDefault();
        first.focus();
      }
    };
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
    dialog.addEventListener('close', () => {
      clearTimeout(reset);
      dialog.remove();
      if (previous?.isConnected) previous.focus();
    }, { once: true });
    document.body.append(dialog);
    dialog.showModal();
  }

  root.HooklightLinkModal = { open };
})(globalThis);
