(() => {
  // Outlook's CSS classes are generated. Prefer semantic/read-pane markers and
  // fail closed when the selected message cannot be isolated unambiguously.
  if (globalThis.HooklightGuardOutlook) return;
  if (!['outlook.office.com', 'outlook.live.com'].includes(location.hostname)) return;
  const BODY = '[role="document"], [id^="UniqueMessageBody"]';
  const PANE = '[data-app-section="MailReadCompose"], [data-app-section="MailRead"], ' +
    '[data-app-section="MailReadingPane"], #ReadingPaneContainer, [data-testid="readingPane"]';
  const SENDER = '[data-testid="message-from"], [data-testid="message-sender"], [data-testid="SenderPersona"], ' +
    '[data-app-section="Sender"], [data-app-section="MessageSender"], ' +
    '[aria-label^="From:" i], [aria-label^="De:" i]';
  const isVisible = node => Boolean(node?.isConnected && node.getClientRects().length &&
    !node.closest('[hidden], [aria-hidden="true"]') && getComputedStyle(node).visibility !== 'hidden');
  const visible = (selector, root) => [...root.querySelectorAll(selector)].filter(isVisible);
  const outsideBody = (selector, container, body) => visible(selector, container)
    .filter(node => !body.contains(node) && !node.contains(body));

  function selection() {
    const bodies = visible(BODY, document).filter(node =>
      !node.isContentEditable && !node.closest('[role="textbox"], [role="listbox"], [role="option"]') &&
      (node.closest(PANE) || /^(?:message body|cuerpo del mensaje)$/i.test(node.getAttribute('aria-label') || '')));
    // Outlook sometimes nests UniqueMessageBody inside role=document. Count
    // that as one body, but never merge distinct expanded messages.
    const unique = bodies.filter(node => !bodies.some(other => other !== node && other.contains(node)));
    if (unique.length !== 1) return {error: unique.length ?
      'Dejá expandido un solo mensaje de Outlook para analizarlo sin mezclar contenido.' :
      'Abrí un correo de Outlook web en el panel de lectura antes de analizarlo. Si no se reconoce, abrilo en una ventana de lectura.'};
    const body = unique[0];
    const pane = body.closest(PANE);
    if (!pane) return {error: 'No se pudo identificar con seguridad el mensaje abierto de Outlook.'};
    // Use the smallest ancestor with a visible sender. Never climb into the
    // inbox or another reading pane to fill missing headers.
    let container = body.parentElement;
    while (container && pane.contains(container)) {
      if (outsideBody(SENDER, container, body).length) break;
      if (container === pane) break;
      container = container.parentElement;
    }
    if (!container || !pane.contains(container)) return {error: 'No se pudo aislar la cabecera de Outlook.'};
    return {body, container, pane};
  }

  function read() {
    const selected = selection();
    if (selected.error) return selected;
    const {body, container, pane} = selected;
    if (!body.innerText.trim()) return {error: 'El cuerpo del correo todavía no está disponible. Esperá a que termine de cargar.'};
    // The sender address must already be exposed by Outlook. Do not open a
    // persona card, infer it from display names, or inspect message text.
    const candidates = outsideBody(SENDER, container, body);
    const addresses = candidates.flatMap(node => {
      const exposed = node.matches('[email], [data-email-address]') ? [node] :
        visible('[email], [data-email-address]', node);
      const emails = exposed.length ? exposed.map(address =>
        address.getAttribute('email') || address.getAttribute('data-email-address') || '') :
        [...(node.innerText + ' ' + (node.getAttribute('title') || '') + ' ' + (node.getAttribute('aria-label') || ''))
          .matchAll(/[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[a-z]{2,}/gi)].map(match => match[0]);
      return emails.map(email => ({node, email: email.trim()}));
    }).filter(({email}) => /^[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+$/.test(email));
    const distinct = [...new Set(addresses.map(item => item.email.toLowerCase()))];
    if (distinct.length !== 1) return {error: 'Outlook no expone un remitente único. Mostrá la dirección en la cabecera del mensaje y volvé a analizar.'};
    const {node: sender, email: senderEmail} = addresses[0];
    const senderName = (sender.getAttribute('name') || sender.innerText).trim();
    const subjectScope = pane.closest('#ReadingPaneContainer, [data-app-section="MailReadingPane"], [data-testid="readingPane"]') || pane;
    const subjects = outsideBody('[data-testid="message-subject"], [data-app-section="Subject"], h1, h2[role="heading"]', subjectScope, body);
    const subject = subjects.length === 1 ? subjects[0] : null;
    const links = [...body.querySelectorAll('a[href]')].filter(node => {
      try { return ['http:', 'https:'].includes(new URL(node.href).protocol); } catch { return false; }
    }).slice(0, 100);
    const attachments = outsideBody('[data-testid="attachment-name"], [data-attachment-name]', container, body).slice(0, 15);
    return {...selected, sender, senderEmail, subject, links, attachments, url: location.href, payload: {
      sender: senderName && senderName !== senderEmail ? `${senderName} <${senderEmail}>` : senderEmail,
      subject: subject?.innerText.trim() || '', body: body.innerText.trim(),
      links: [...new Set(links.map(node => node.href))],
      link_details: links.map(node => ({href: node.href, text: node.innerText.trim().slice(0, 2000)})),
      // No stable DOM authentication/Reply-To evidence is assumed in Outlook.
      reply_to: '', sender_verification: 'unavailable',
      attachments: attachments.map(node => (node.getAttribute('data-attachment-name') || node.innerText).trim()).filter(Boolean),
    }};
  }

  globalThis.HooklightGuardOutlook = Object.freeze({
    name: 'Outlook web', read,
    sameMessage(message) {
      const selected = selection();
      return !selected.error && selected.body === message.body && selected.container === message.container;
    },
    structure: `${PANE}, ${BODY}`,
  });
})();
