/* B4 · Inscripción de partners (Administración → Partners del operativo).
   Invitar por correo, revisar la inscripción, aprobar (crea la organización partner y su
   administración) o rechazar, reenviar y revocar. Mismo lenguaje visual que las invitaciones
   de empresas (B2): tabla org-table, chips de estado y diálogos company-invitation-dialog. */
(function (root) {
  const STATES = {
    created: ['Sin enviar', 'neutral'], sent: ['Invitación enviada', 'accent'], expired: ['Vencida', 'warning'],
    revoked: ['Revocada', 'neutral'], submitted: ['Para revisar', 'warning'],
    approved: ['Aprobada · falta activar', 'accent'], active: ['Activa', 'success'], rejected: ['Rechazada', 'error'],
  };
  const ENDPOINT = '/v1/administration/partner-enrollments';
  const STYLE = `
    .partner-enrollments .pe-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:1rem;flex-wrap:wrap}
    .partner-enrollments .pe-heading h2{margin:0}
    .partner-enrollments .pe-heading p{margin:.35rem 0 0;color:var(--muted,inherit)}
    .partner-enrollments .pe-count{margin-left:.5rem;vertical-align:middle}
    .pe-detail dl{display:grid;grid-template-columns:minmax(8rem,auto) 1fr;gap:.45rem 1rem;margin:1rem 0}
    .pe-detail dt{color:var(--muted,inherit);font-weight:600}
    .pe-detail dd{margin:0;overflow-wrap:anywhere}
    .pe-detail .pe-logo{width:56px;height:56px;object-fit:contain;border:1px solid var(--line,#ccd);border-radius:10px;background:#fff;padding:4px}
    .pe-detail .pe-title{display:flex;gap:.8rem;align-items:center}
    .company-invitation-dialog.pe-detail{width:min(40rem,calc(100% - 2rem))}`;

  function mount({host, api, E, current = () => true, openPartner = null}) {
    if (!host) return;
    if (!document.getElementById('partner-enrollment-style')) {
      const style = document.createElement('style');
      style.id = 'partner-enrollment-style';
      style.textContent = STYLE;
      document.head.append(style);
    }
    const date = new Intl.DateTimeFormat('es-AR', {dateStyle: 'short', timeZone: 'America/Argentina/Buenos_Aires'});
    const when = value => value ? E(date.format(new Date(value))) : '—';
    const chip = status => { const [label, tone] = STATES[status] || ['Sin estado', 'neutral']; return '<span class="state-chip ' + tone + '">' + E(label) + '</span>'; };
    const cuit = value => value && value.length === 11 ? value.slice(0, 2) + '-' + value.slice(2, 10) + '-' + value.slice(10) : (value || '—');
    let offset = 0, version = 0, items = [];
    const card = document.createElement('article');
    card.className = 'product-shell-card company-invitations partner-enrollments';
    host.replaceChildren(card);

    function ask({title, text, action, tone = 'primary', field = null, required = false, minLength = 0}) {
      return new Promise(resolve => {
        const box = document.createElement('dialog');
        box.className = 'company-invitation-dialog';
        box.setAttribute('aria-label', title);
        box.innerHTML = '<form method="dialog" class="stack-form"><h2></h2><p></p>' +
          (field ? '<label>' + E(field) + '<textarea name="value" rows="3" maxlength="1000"' + (required ? ' required minlength="' + minLength + '"' : '') + '></textarea></label>' : '') +
          '<div class="form-actions"><button value="cancel" class="button quiet" formnovalidate>Cancelar</button><button value="ok" class="button ' + tone + '"></button></div></form>';
        box.querySelector('h2').textContent = title;
        box.querySelector('p').textContent = text;
        box.querySelector('[value=ok]').textContent = action;
        box.addEventListener('close', () => {
          resolve(box.returnValue === 'ok' ? (field ? box.querySelector('textarea').value.trim() : true) : null);
          box.remove();
        });
        document.body.append(box);
        box.showModal();
      });
    }

    function showLink(result, title) {
      if (result && result.url && typeof HooklightLinkModal !== 'undefined') {
        HooklightLinkModal.open({title, intro: 'Este es el enlace privado de inscripción. Compartilo solo con la persona interesada.',
          url: result.url, expiresAt: result.expires_at, sentTo: result.sent_to, emailed: result.emailed});
      }
    }

    function invite(opener) {
      const box = document.createElement('dialog');
      box.className = 'company-invitation-dialog';
      box.setAttribute('aria-label', 'Invitar partner');
      box.innerHTML = '<form class="stack-form"><h2>Invitar partner</h2>' +
        '<p>Le enviamos a la persona interesada un correo con un enlace privado a la inscripción. El enlace vence a los 7 días.</p>' +
        '<label>Correo de la persona interesada<input type="email" name="contact_email" maxlength="254" required autocomplete="email"></label>' +
        '<label>Nombre (opcional)<input name="contact_name" maxlength="160" autocomplete="name"></label>' +
        '<label>Mensaje (opcional)<textarea name="message" maxlength="2000" rows="3" placeholder="Ej.: Hola, como hablamos, te paso el enlace para sumarte."></textarea></label>' +
        '<p role="status"></p><div class="form-actions"><button type="button" class="button quiet" data-cancel>Cancelar</button>' +
        '<button type="submit" class="button primary">Enviar invitación</button></div></form>';
      const form = box.querySelector('form'), submit = form.querySelector('[type=submit]');
      box.addEventListener('cancel', event => { if (submit.disabled) event.preventDefault(); });
      box.addEventListener('close', () => { box.remove(); opener && opener.focus(); });
      form.querySelector('[data-cancel]').onclick = () => { if (!submit.disabled) box.close(); };
      form.onsubmit = async event => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        submit.disabled = true;
        const status = form.querySelector('[role=status]');
        status.textContent = 'Enviando…';
        try {
          const body = Object.fromEntries(new FormData(form));
          const result = await api(ENDPOINT, {method: 'POST', body: JSON.stringify(body)});
          box.close();
          showLink(result, 'Invitación enviada');
          await draw(0);
        } catch (error) { status.textContent = error.message; submit.disabled = false; }
      };
      document.body.append(box);
      box.showModal();
    }

    function detail(row) {
      const app = row.application || {};
      const place = [app.locality, app.department, app.province, app.country].filter(Boolean).join(', ');
      const box = document.createElement('dialog');
      box.className = 'company-invitation-dialog pe-detail';
      box.setAttribute('aria-label', 'Inscripción de partner');
      const fact = (label, value) => '<dt>' + E(label) + '</dt><dd>' + value + '</dd>';
      box.innerHTML = '<div class="stack-form"><div class="pe-title">' +
        (app.logo ? '<img class="pe-logo" alt="" src="' + E(app.logo) + '">' : '') +
        '<div><h2>' + E(app.legal_name || row.contact_email) + '</h2>' + chip(row.status) + '</div></div>' +
        '<dl>' +
        fact('CUIT', E(cuit(app.cuit))) + fact('Rubro', E(app.industry || '—')) + fact('Ubicación', E(place || '—')) +
        fact('Sitio web', app.website ? '<a href="' + E(app.website) + '" target="_blank" rel="noopener">' + E(app.website) + '</a>' : '—') +
        fact('Responsable', E([app.contact_name, app.contact_role].filter(Boolean).join(' · ') || '—')) +
        fact('Correo (será su usuario)', E(app.contact_email || '—')) + fact('Teléfono', E(app.contact_phone || '—')) +
        fact('Invitación', E(row.contact_email) + ' · ' + when(row.created_at) + ' · ' + E(row.created_by_name || '')) +
        fact('Inscripción', row.submitted_at ? when(row.submitted_at) + ' · aceptó los Términos (versión ' + E(row.terms_version || '—') + ')' : 'Todavía no la completó') +
        (row.decided_at ? fact(row.status === 'rejected' ? 'Rechazo' : 'Aprobación', when(row.decided_at) + ' · ' + E(row.decided_by_name || '') + (row.decision_note ? '<br>' + E(row.decision_note) : '')) : '') +
        (row.organization_name ? fact('Partner creado', E(row.organization_name) + (row.admin_email ? ' · administración: ' + E(row.admin_email) : '')) : '') +
        '</dl><p role="status" aria-live="polite"></p><div class="form-actions">' +
        '<button type="button" class="button quiet" data-close>Cerrar</button>' +
        (row.can_decide ? '<button type="button" class="button danger" data-reject>Rechazar</button>' +
          '<button type="button" class="button primary" data-approve>Aprobar y crear el partner</button>' : '') +
        '</div></div>';
      const status = box.querySelector('[role=status]');
      box.addEventListener('close', () => box.remove());
      box.querySelector('[data-close]').onclick = () => box.close();
      const decide = async (path, body, done) => {
        box.querySelectorAll('button').forEach(button => { button.disabled = true; });
        status.textContent = 'Guardando…';
        try {
          const result = await api(ENDPOINT + '/' + encodeURIComponent(row.id) + '/' + path, {method: 'POST', body: JSON.stringify(body)});
          box.close();
          await draw(offset);
          card.querySelector('.invitation-message').textContent = done(result);
        } catch (error) {
          status.textContent = error.message;
          box.querySelectorAll('button').forEach(button => { button.disabled = false; });
        }
      };
      const approve = box.querySelector('[data-approve]');
      if (approve) approve.onclick = async () => {
        const note = await ask({title: 'Aprobar y crear el partner', action: 'Aprobar',
          text: 'Se crea la organización partner con estos datos (plan Clientes), su cuenta de administración sin contraseña, y se le envía la bienvenida con el enlace para activarla y elegir su contraseña.',
          field: 'Nota interna (opcional)'});
        if (note === null) return;
        decide('approve', {note: note || null}, result => 'Partner creado: ' + result.organization_name + '. ' +
          (result.emailed ? 'Le enviamos la bienvenida a ' + result.admin_email + '.' : 'No se pudo enviar la bienvenida: usá «Reenviar activación».'));
      };
      const reject = box.querySelector('[data-reject]');
      if (reject) reject.onclick = async () => {
        const note = await ask({title: 'Rechazar inscripción', action: 'Rechazar', tone: 'danger',
          text: 'La inscripción queda rechazada y el enlace deja de funcionar. No se crea ninguna cuenta.',
          field: 'Motivo (al menos 10 caracteres)', required: true, minLength: 10});
        if (note === null) return;
        decide('reject', {note}, () => 'Inscripción rechazada.');
      };
      document.body.append(box);
      box.showModal();
    }

    async function draw(at = offset) {
      const ticket = ++version;
      offset = at;
      const heading = pending => '<div class="pe-heading"><div><h2>Inscripción de partners' +
        (pending ? '<span class="state-chip warning pe-count">' + pending + ' para revisar</span>' : '') + '</h2>' +
        '<p>Invitá por correo a quien te escribió interesado; cuando complete la inscripción, la revisás y la aprobás acá.</p></div>' +
        '<button type="button" class="button primary" data-invite>+ Invitar partner</button></div>';
      card.innerHTML = heading(0) + '<p role="status">Cargando…</p>';
      try {
        const data = await api(ENDPOINT + '?offset=' + at);
        if (ticket !== version || !current() || !card.isConnected) return;
        items = data.items;
        const rows = items.map(row => {
          const app = row.application || {};
          const actions =
            (row.can_decide ? '<button type="button" class="button primary compact" data-open="' + E(row.id) + '">Revisar</button>' :
              (row.submitted_at ? '<button type="button" class="button quiet compact" data-open="' + E(row.id) + '">Ver</button>' : '')) +
            (row.can_resend ? '<button type="button" class="button quiet compact" data-resend="' + E(row.id) + '">Reenviar</button>' : '') +
            (row.can_revoke ? '<button type="button" class="button quiet compact" data-revoke="' + E(row.id) + '">Revocar</button>' : '') +
            (row.can_resend_activation ? '<button type="button" class="button quiet compact" data-activation="' + E(row.id) + '">Reenviar activación</button>' : '') +
            (openPartner && row.organization_id && ['approved', 'active'].includes(row.status) ? '<button type="button" class="button quiet compact" data-partner="' + E(row.organization_id) + '">Abrir Partner</button>' : '');
          return '<tr><th scope="row">' + E(app.legal_name || row.contact_name || 'Sin inscripción todavía') +
            '<small class="invitation-contact">' + E(row.contact_email) + '</small></th>' +
            '<td>' + when(row.created_at) + '</td><td>' + (['created', 'sent', 'expired'].includes(row.status) ? when(row.expires_at) : '—') + '</td>' +
            '<td>' + chip(row.status) + '</td><td class="invitation-actions">' + actions + '</td></tr>';
        }).join('');
        card.innerHTML = heading(data.pending) +
          (rows ? '<div class="table-wrap org-table-wrap" tabindex="0" role="region" aria-label="Inscripción de partners">' +
            '<table class="org-table"><thead><tr><th scope="col">Partner</th><th scope="col">Invitado</th><th scope="col">Vence</th>' +
            '<th scope="col">Estado</th><th scope="col"><span class="sr-only">Acciones</span></th></tr></thead><tbody>' + rows + '</tbody></table></div>'
            : '<p>Todavía no invitaste a ningún partner. Usá «Invitar partner» cuando alguien te escriba interesado.</p>') +
          '<p class="invitation-message" role="status" aria-live="polite"></p>' +
          '<div class="org-pagination">' + (at ? '<button type="button" class="button quiet" data-prev>Anterior</button>' : '') +
          (data.next_offset != null ? '<button type="button" class="button quiet" data-next>Siguiente</button>' : '') + '</div>';
        wire();
      } catch (error) {
        if (ticket !== version || !card.isConnected) return;
        card.querySelector('[role=status]').textContent = error.status === 404
          ? 'La inscripción de partners está disponible en el entorno LOCAL.' : error.message;
      }
    }

    function wire() {
      const message = card.querySelector('.invitation-message');
      const byId = id => items.find(row => row.id === id);
      card.querySelector('[data-invite]').onclick = event => invite(event.currentTarget);
      card.querySelector('[data-prev]')?.addEventListener('click', () => draw(Math.max(0, offset - 25)));
      card.querySelector('[data-next]')?.addEventListener('click', () => draw(offset + 25));
      card.querySelectorAll('[data-open]').forEach(button => { button.onclick = () => detail(byId(button.dataset.open)); });
      card.querySelectorAll('[data-partner]').forEach(button => { button.onclick = () => openPartner(button.dataset.partner); });
      const act = (selector, {title, text, action, tone, path, done}) => card.querySelectorAll(selector).forEach(button => {
        button.onclick = async () => {
          if (!await ask({title, text, action, tone})) return;
          button.disabled = true; message.textContent = 'Guardando…';
          try {
            const id = button.getAttribute(selector.slice(1, -1));
            const result = await api(ENDPOINT + '/' + encodeURIComponent(id) + '/' + path, {method: 'POST'});
            await draw(offset);
            card.querySelector('.invitation-message').textContent = done(result);
            if (path === 'resend') showLink(result, 'Invitación reenviada');
          } catch (error) { message.textContent = error.message; button.disabled = false; }
        };
      });
      act('[data-resend]', {title: 'Reenviar invitación', action: 'Reenviar', path: 'resend',
        text: 'Se envía un enlace nuevo por correo (vence en 7 días) y el anterior deja de funcionar.',
        done: result => result.emailed ? 'Invitación reenviada a ' + result.sent_to + '.' : 'No se pudo enviar el correo: compartí el enlace a mano.'});
      act('[data-revoke]', {title: 'Revocar invitación', action: 'Revocar', tone: 'danger', path: 'revoke',
        text: 'El enlace deja de funcionar y la persona ya no va a poder inscribirse con esta invitación.',
        done: () => 'Invitación revocada.'});
      act('[data-activation]', {title: 'Reenviar activación', action: 'Reenviar', path: 'resend-activation',
        text: 'Se envía de nuevo la bienvenida con un enlace de activación nuevo (vence en 7 días); el anterior deja de funcionar.',
        done: result => result.emailed ? 'Activación reenviada a ' + result.sent_to + '.' : 'No se pudo enviar el correo de activación.'});
    }

    draw(0);
  }

  root.HooklightPartnerEnrollment = {mount};
})(window);
