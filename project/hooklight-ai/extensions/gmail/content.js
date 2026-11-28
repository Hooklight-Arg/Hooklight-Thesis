(() => {
  // Reinjection must not register a second observer or a second set of handlers.
  if (globalThis.__hooklightGuardStarted) return;
  globalThis.__hooklightGuardStarted = true;
  const ROOT_ID = "hooklight-gmail-analyzer";
  const BODY_SELECTOR = ".a3s.aiL, .a3s";
  const provider = globalThis.HooklightGuardOutlook;
  const providerName = provider?.name || 'Gmail';
  const SIGNAL_LABELS = {
    urgent_language: "Te apura o presiona",
    sensitive_request: "Solicita contraseñas o datos sensibles",
    uncatalogued_brand_claim: "La empresa del nombre visible no coincide con el dominio remitente",
    temporary_hosting: "Un enlace usa un túnel o alojamiento temporal",
    marketing_tracking: "Seguimiento de clics compatible con el remitente de la marca",
    gmail_verified_sender: "Gmail muestra al remitente como verificado",
    sender_domain_social_engineering: "El dominio del remitente intenta parecer confiable",
    links_present: "Incluye enlaces que conviene revisar",
    action_link: "Te pide hacer algo desde un enlace",
    credential_action: "Solicita datos sensibles mediante un enlace de acción",
    link_text_mismatch: "El texto del enlace no coincide con su destino real",
    reply_to_mismatch: "Las respuestas irían a otro dominio",
    reply_to_alignment: "Reply-To alineado con el remitente",
    sender_link_alignment: "Remitente y destinos alineados",
    mixed_script_domain: "Un dominio mezcla alfabetos para parecer otro",
    internationalized_domain: "Dominio internacionalizado (no implica fraude)",
    deceptive_subdomain: "Un subdominio aparenta ser el sitio oficial",
    url_userinfo: "La identidad antes de @ oculta el destino del enlace",
    redirector_unwrapped: "Se evaluó el destino del redireccionador",
    active_attachment: "Adjunto ejecutable o con contenido activo",
    double_extension_attachment: "Un adjunto oculta su tipo con una doble extensión",
    bidi_attachment: "El nombre de un adjunto puede ocultar su extensión",
    trusted_identity: "Se presenta como alguien interno o de confianza",
    short_url: "Un enlace oculta su destino con un acortador",
    no_https: "Un enlace usa una conexión sin HTTPS",
    ip_url: "Un enlace usa una dirección IP en lugar de un dominio",
    dangerous_attachment: "Tiene un adjunto de un tipo riesgoso",
    display_domain_mismatch: "El nombre mostrado y el dominio del remitente no coinciden",
    brand_sender_mismatch: "El remitente usa un dominio distinto del oficial de la marca",
    display_brand_mismatch: "El nombre invoca a una marca pero el dominio no coincide",
    brand_link_mismatch: "Un enlace lleva fuera del sitio oficial de la marca",
    lookalike_domain: "Usa un dominio parecido al oficial",
    ai_reinforcement: "La revisión adicional de IA detectó señales",
  };
  // These match the vocabulary of the existing rules when the API supplies no exact excerpt.
  const SIGNAL_TERMS = {
    urgent_language: ["urgente", "último aviso", "suspendida", "suspendido", "bloqueada", "bloqueado",
      "verificar ahora", "acción requerida", "vence hoy"],
    sensitive_request: ["contraseña", "password", "token", "código de seguridad", "tarjeta", "dni", "cuil", "cuit", "clave", "pin"],
    action_link: ["revisá el aviso", "revise el aviso", "ingresá al enlace", "ingrese al enlace", "haga clic",
      "confirmá ahora", "confirme ahora", "actualizá ahora", "actualice ahora", "accedé ahora", "acceda ahora",
      "descargá el archivo", "descargue el archivo"],
  };
  const LEVELS = {
    bajo: {label: "Bajo", action: "No se detectaron señales de riesgo relevantes. Puede continuar con normalidad."},
    medio: {label: "Medio", action: "Se detectaron algunas señales. Se recomienda verificar el remitente antes de abrir enlaces o adjuntos."},
    alto: {label: "Alto", action: "Se recomienda no interactuar con este correo."},
    critico: {label: "Crítico", action: "Se recomienda no interactuar con este correo: no abra sus enlaces ni adjuntos y no responda."},
  };
  const ACTIONS = {
    "Permitir con monitoreo normal.": LEVELS.bajo.action,
    "Advertir al usuario antes de interactuar.": LEVELS.medio.action,
    "Enviar a revision del administrador o equipo de seguridad.": LEVELS.alto.action,
    "Poner en cuarentena recomendada y avisar al administrador.": LEVELS.critico.action,
  };
  let ui, message, analysis, warning, observer, frame;
  let generation = 0;
  let availability = 0;
  let lifecycleTimer, retryTimer, retryCount = 0;
  let statusInFlight = false, authorized = false;
  let lastUrl = location.href;
  let contextInvalidated = false;

  function isInvalidated(error) {
    return /extension context invalidated|context invalidated|extension has been (?:updated|reloaded)/i.test(String(error?.message || error || ''));
  }

  function updatedNotice() {
    contextInvalidated = true;
    clearTimeout(retryTimer);
    clearAnalysis();
    if (!ui?.root.isConnected) mount();
    if (!ui) return;
    showPanel('<p role="status">Guard se actualizó. Recargá ' + providerName + ' para seguir analizando.</p>' +
      '<button class="hooklight-reload" type="button">Recargar</button>');
    ui.panel.querySelector('.hooklight-reload').onclick = () => location.reload();
    ui.trigger.disabled = false;
  }

  function friendlyError(error) {
    const text = String(error?.message || '');
    if (/cuota|l[ií]mite|quota|HTTP 429/i.test(text)) return 'Alcanzaste el límite de análisis de Guard. Revisá tu cuota desde Hooklight.';
    if (/sesion|sesión|session|inici[áa] sesi/i.test(text)) return 'La sesión venció. Volvé a iniciar sesión en Guard.';
    if (/campaña activa|campaña en curso|campaign active/i.test(text)) return 'Guard está en pausa mientras hay una campaña en curso.';
    if (/plan|permiso|autorizad|no est[aá] disponible|forbidden/i.test(text)) return 'Guard no está disponible para esta cuenta. Revisá su acceso desde el popup.';
    return 'No se pudo conectar con Guard. Verificá la conexión y volvé a intentar.';
  }

  const fold = (value) => String(value ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[char]);
  const shield = `<span class="hooklight-shield" aria-hidden="true">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" focusable="false">
      <path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/>
    </svg>
  </span>`;
  const visible = (selector, root = document) => [...root.querySelectorAll(selector)]
    .filter((node) => node.offsetParent !== null);

  function currentEmail() {
    if (provider) return provider.read();
    const bodies = visible(BODY_SELECTOR).filter((node) => node.innerText.trim());
    if (bodies.length !== 1) {
      return {error: bodies.length === 0 ? "Abrí un correo de Gmail antes de analizarlo."
        : "Dejá expandido un solo mensaje del hilo para elegirlo sin mezclar contenido."};
    }
    const body = bodies[0];
    const container = body.closest(".adn, .gs") || body.parentElement || body;
    const sender = visible(".gD", container).at(-1);
    const senderEmail = sender?.getAttribute("email") || "";
    const senderName = sender?.innerText?.trim() || "";
    const subject = visible("h2.hP").at(-1);
    const links = [...body.querySelectorAll("a[href]")].filter((node) => node.href).slice(0, 100);
    const attachments = [...container.querySelectorAll(".aQH .aV3, .aZo")]
      .filter((node) => node.innerText.trim()).slice(0, 15);
    // Only metadata already visible for this selected message. Never open Gmail
    // details, parse the body as headers, or infer Reply-To from a reply button.
    const replyRows = visible('[data-hooklight-header="reply-to"], tr', container)
      .filter(node => !body.contains(node) && (node.matches('[data-hooklight-header="reply-to"]') ||
        /^(?:reply-to|responder a|responder-a)\s*:?$/i.test(node.querySelector('td,th')?.innerText.trim() || '')));
    const replyTo = replyRows.length === 1 ? (replyRows[0].querySelector('[email]')?.getAttribute('email') ||
      replyRows[0].querySelector('td:last-child')?.innerText.match(/[\w.+-]+@[\w.-]+/)?.[0] || '') : '';
    const senderHeader = sender?.closest('.gE, .ajz, .gH') || sender?.parentElement;
    const verified = senderHeader && [...senderHeader.querySelectorAll('[aria-label], [title]')].some(node =>
      !body.contains(node) && node.offsetParent !== null &&
      /^(?:verified sender|sender is verified|verified|remitente verificado|el remitente est[aá] verificado)$/i.test(
        (node.getAttribute('aria-label') || node.getAttribute('title') || '').trim()));
    return {body, sender, subject, links, attachments, url: location.href, payload: {
      sender: senderName && senderEmail ? senderName + " <" + senderEmail + ">" : senderEmail || senderName,
      subject: subject?.innerText?.trim() || "",
      body: body.innerText.trim(),
      links: [...new Set(links.map((node) => node.href))],
      link_details: links.map(node => ({href: node.href, text: node.innerText.trim().slice(0, 2000)})),
      reply_to: replyTo,
      sender_verification: verified ? 'gmail_verified' : 'unavailable',
      attachments: attachments.map((node) => node.innerText.trim()),
    }};
  }

  function sameMessage() {
    if (!message || location.href !== message.url || !message.body.isConnected || message.body.offsetParent === null) {
      return false;
    }
    return provider ? provider.sameMessage(message) : visible(BODY_SELECTOR).every((node) => node === message.body);
  }

  function webUrl(value) {
    try {
      const url = new URL(value);
      return url.protocol === "http:" || url.protocol === "https:" ? url : null;
    } catch {
      return null;
    }
  }

  function destination(url) {
    const seen = new Set();
    for (let hop = 0; hop < 5 && !seen.has(url.href); hop++) {
      seen.add(url.href);
      let target;
      if (["google.com", "www.google.com", "mail.google.com"].includes(url.hostname) && url.pathname === "/url") {
        target = url.searchParams.get("q") || url.searchParams.get("url");
      } else if (url.hostname === 'safelinks.protection.outlook.com' || url.hostname.endsWith('.safelinks.protection.outlook.com')) {
        target = url.searchParams.get('url');
      } else if (url.hostname === 'urldefense.proofpoint.com' && url.pathname === '/v2/url') {
        target = (url.searchParams.get('u') || '').replaceAll('_', '/').replace(/-([\da-f]{2})/gi, (_, code) => String.fromCharCode(parseInt(code, 16)));
      }
      const next = webUrl(target);
      if (!next) break;
      url = next;
    }
    return url;
  }

  function phraseRange(term) {
    const pattern = new RegExp("(?<![\\p{L}\\p{N}_])" + fold(term)
      .replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+") + "(?![\\p{L}\\p{N}_])", "gu");
    const matches = [];
    for (const root of [message.subject, message.body].filter(Boolean)) {
      const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        if (node.parentElement?.offsetParent === null) continue;
        const original = node.textContent;
        const folded = fold(original);
        if (folded.length !== original.length) continue;
        for (const match of folded.matchAll(pattern)) {
          if (matches.length) return null;
          const range = new Range();
          range.setStart(node, match.index);
          range.setEnd(node, match.index + match[0].length);
          matches.push(range);
        }
      }
    }
    return matches[0] || null;
  }

  function signalTargets(reason) {
    if (Array.isArray(reason.evidence?.domains)) {
      return message.links.filter((link) => {
        const raw = webUrl(link.href);
        const url = raw && destination(raw);
        const host = url?.hostname.replace(/^\[|\]$/g, "").replace(/\.$/, "");
        return reason.evidence.domains.includes(host) && (reason.code !== "no_https" || url?.protocol === "http:");
      });
    }
    const observed = reason.evidence?.observed_domain;
    const domain = (typeof observed === "string" && observed) ||
      (["short_url", "no_https", "ip_url"].includes(reason.code) ? reason.description?.match(/: ([\w.-]+)\.$/)?.[1] : "");
    const senderDomain = (message.senderEmail || message.sender?.getAttribute("email"))?.split("@").at(-1)?.toLowerCase();
    if (["brand_sender_mismatch", "display_brand_mismatch", "display_domain_mismatch",
      "sender_domain_social_engineering", "trusted_identity"].includes(reason.code)) {
      return message.sender && (!domain || domain.toLowerCase() === senderDomain) ? [message.sender] : [];
    }
    if (["brand_link_mismatch", "lookalike_domain", "short_url", "no_https", "ip_url", "link_text_mismatch",
      "mixed_script_domain", "deceptive_subdomain", "url_userinfo"].includes(reason.code) && domain) {
      const exact = domain.toLowerCase();
      const links = message.links.filter((link) => { const url=webUrl(link.href); return url && destination(url).hostname === exact; });
      if (reason.code === "lookalike_domain" && senderDomain === exact && message.sender) links.push(message.sender);
      return links;
    }
    if (["dangerous_attachment", "active_attachment", "double_extension_attachment", "bidi_attachment"].includes(reason.code)) {
      const extensions = reason.description?.match(/\.[a-z0-9]+/gi) || [];
      return message.attachments.filter((node) => extensions.some((ext) => fold(node.innerText).endsWith(ext.toLowerCase())));
    }
    if (SIGNAL_TERMS[reason.code]) {
      const excerpt = reason.evidence?.text;
      const terms = typeof excerpt === "string" && excerpt.trim() ? [excerpt.trim()] : SIGNAL_TERMS[reason.code];
      return terms.map(phraseRange).filter(Boolean);
    }
    return [];
  }

  function drawMarks() {
    frame = undefined;
    if (!ui || !analysis || ui.panel.hidden || !sameMessage()) return;
    const fragment = document.createDocumentFragment();
    const bounds = new Set();
    for (const target of analysis.targets) {
      for (const rect of target.getClientRects()) {
        if (!rect.width || !rect.height || rect.bottom < 0 || rect.top > innerHeight) continue;
        const key = [rect.left, rect.top, rect.width, rect.height].map(Math.round).join(",");
        if (bounds.has(key)) continue;
        bounds.add(key);
        const mark = document.createElement("span");
        mark.className = "hooklight-mark";
        Object.assign(mark.style, {left: rect.left + "px", top: rect.top + "px",
          width: rect.width + "px", height: rect.height + "px"});
        fragment.append(mark);
      }
    }
    ui.marks.replaceChildren(fragment);
  }

  function requestMarks() {
    if (ui && analysis && !ui.panel.hidden && frame === undefined) frame = requestAnimationFrame(drawMarks);
  }

  function panelHeader() {
    return '<div class="hooklight-panel-heading">' + shield + '<h2 id="hooklight-guard-title">Guard</h2>' +
      '<button class="hooklight-close" type="button" aria-label="Cerrar Guard">×</button></div>';
  }

  function showPanel(content) {
    ui.panel.innerHTML = panelHeader() + content;
    ui.panel.hidden = false;
    ui.panel.querySelector(".hooklight-close").onclick = closePanel;
    ui.panel.focus({preventScroll: true});
  }

  function render(result) {
    const score = Math.min(100, Math.max(0, Number(result.risk_score) || 0));
    const level = fold(result.risk_level);
    const label = LEVELS[level]?.label || "Sin nivel";
    const rawReasons = Array.isArray(result.reasons) ? result.reasons : [];
    analysis = {level, label, targets: rawReasons.filter(reason => Number(reason.weight) > 0).flatMap(signalTargets)};
    const grouped = new Map();
    for (const reason of rawReasons) {
      const entry = grouped.get(reason.code);
      if (entry) {
        entry.weight += Number(reason.weight) || 0;
        entry.details.push(reason.description);
        entry.count++;
      } else grouped.set(reason.code, {...reason, weight: Number(reason.weight) || 0,
        details: [reason.description], count: 1});
    }
    const reasons = [...grouped.values()].sort((a, b) => b.weight - a.weight);
    ui.panel.dataset.level = level;
    ui.panel.style.setProperty("--hooklight-score", score / 100);
    const cards = reasons.map((reason, index) => `
      <details class="hooklight-signal ${reason.evidence?.polarity === 'favorable' ? 'hooklight-favorable' : ''}" style="--hooklight-delay:${Math.min(index, 8) * 55}ms">
        <summary><span class="hooklight-signal-icon" aria-hidden="true">${reason.evidence?.polarity === 'favorable' ? '✓' : '!'}</span>
          <span>${escapeHtml(reason.evidence?.domains ? reason.description :
            (reason.count > 1 ? reason.count + " señales: " : "") + (SIGNAL_LABELS[reason.code] || reason.description || "Señal detectada"))}</span>
          <strong class="hooklight-points">${reason.evidence?.polarity === 'favorable' ? 'A favor' : (Number(reason.weight) >= 0 ? "+" : "") + escapeHtml(reason.weight ?? 0)}</strong>
        </summary>
        <p>${escapeHtml([...new Set(reason.details)].filter(Boolean).join(" ") || "Detalle no disponible.")}</p>
      </details>`).join("");
    const action = LEVELS[level]?.action || ACTIONS[result.suggested_action] || result.suggested_action || "Revise el mensaje antes de actuar.";
    showPanel(`
      <div class="hooklight-score-row"><strong class="hooklight-score">${score}<span> / 100</span></strong>
        <span class="hooklight-level">${label}</span></div>
      <div class="hooklight-meter" role="meter" aria-label="Puntaje de riesgo" aria-valuemin="0"
        aria-valuemax="100" aria-valuenow="${score}" aria-valuetext="${label}, ${score} de 100"><span></span></div>
      <div class="hooklight-scale" aria-hidden="true"><span>Bajo</span><span>Medio</span><span>Alto</span><span>Crítico</span></div>
      ${cards ? '<div class="hooklight-signals">' + cards + '</div>' : '<p class="hooklight-no-signals">Sin señales detectadas.</p>'}
      <div class="hooklight-advice"><strong>${escapeHtml(action)}</strong></div>
      <p class="hooklight-privacy">Guard analizó solo este correo. No recorrió tu bandeja ni guardó su contenido.</p>`);
    requestMarks();
  }

  function clearAnalysis() {
    generation++;
    observer?.disconnect();
    observer = message = analysis = warning = undefined;
    if (frame !== undefined) cancelAnimationFrame(frame);
    frame = undefined;
    if (!ui) return;
    if (ui.dialog.open) ui.dialog.close();
    ui.panel.hidden = true;
    ui.panel.replaceChildren();
    ui.marks.replaceChildren();
    ui.trigger.disabled = false;
  }

  function closePanel() {
    if (analysis) {
      ui.panel.hidden = true;
      ui.marks.replaceChildren();
      analysis.targets = [];
    } else clearAnalysis();
    ui.trigger.focus({preventScroll: true});
  }

  function watchMessage() {
    observer = new MutationObserver((records) => {
      if (!sameMessage() || records.some(({target}) =>
        !ui?.root.contains(target) && (provider ? message.container.contains(target) ||
          message.subject?.contains(target) : [message.body, message.sender, message.subject]
          .some((node) => node?.contains(target))))) clearAnalysis();
    });
    observer.observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ["href", "email", "name", "title", "data-email-address", "data-attachment-name", "class", "style", "hidden", "aria-hidden",
        "aria-label", "role", "id", "contenteditable", "data-testid", "data-app-section"]});
  }

  async function analyze() {
    if (contextInvalidated) return updatedNotice();
    clearAnalysis();
    const {payload, ...selected} = currentEmail();
    if (selected.error) {
      showPanel('<p role="status">' + escapeHtml(selected.error) + '</p>');
      return;
    }
    message = selected;
    watchMessage();
    const request = generation;
    ui.trigger.disabled = true;
    showPanel('<p role="status">Analizando correo abierto…</p>');
    try {
      const response = await chrome.runtime.sendMessage({type: "HOOKLIGHT_ANALYZE_EMAIL", payload});
      if (request !== generation) return;
      if (!sameMessage()) return clearAnalysis();
      if (!response?.ok) throw new Error(response?.error || "Sin respuesta");
      render(response.data);
    } catch (error) {
      if (isInvalidated(error)) return updatedNotice();
      if (request === generation) showPanel('<p role="status">' + friendlyError(error) + '</p>');
    } finally {
      if (request === generation) ui.trigger.disabled = false;
    }
  }

  function warnBeforeOpening(event) {
    if (!analysis || !["alto", "critico"].includes(analysis.level)) return;
    if (!sameMessage()) return clearAnalysis();
    const link = event.target.closest?.("a[href]");
    if (!link || !message.body.contains(link) || (event.type === "auxclick" && event.button !== 1)) return;
    const url = webUrl(link.href);
    if (!url) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (ui.dialog.open) return;
    warning = {link, url: url.href, newTab: event.button === 1 || event.ctrlKey || event.metaKey ||
      event.shiftKey || (link.target && link.target.toLowerCase() !== "_self")};
    ui.dialog.querySelector("code").textContent = destination(url).hostname;
    ui.dialog.querySelector("[data-hooklight-risk]").textContent = analysis.label;
    ui.dialog.showModal();
  }

  function openAnyway() {
    const selected = warning;
    if (!selected || !sameMessage() || selected.link.href !== selected.url) return clearAnalysis();
    dismissWarning(false);
    if (selected.newTab) window.open(selected.url, "_blank", "noopener,noreferrer");
    else location.assign(selected.url);
  }

  function dismissWarning(restoreFocus = true) {
    const link = warning?.link;
    warning = undefined;
    ui.dialog.close();
    if (restoreFocus && link?.isConnected) link.focus({preventScroll: true});
  }

  function unmount() {
    clearAnalysis();
    ui?.root.remove();
    ui = undefined;
  }

  function mount() {
    if (ui?.root.isConnected) return;
    if (!document.body) return;
    if (ui) unmount();
    document.getElementById(ROOT_ID)?.remove();
    const root = document.createElement("div");
    root.id = ROOT_ID;
    root.innerHTML = `
      <div class="hooklight-marks" aria-hidden="true"></div>
      <button class="hooklight-trigger" type="button">${shield}Analizar con Hooklight</button>
      <aside class="hooklight-panel" aria-labelledby="hooklight-guard-title" tabindex="-1" hidden></aside>
      <dialog class="hooklight-link-warning" role="alertdialog" aria-labelledby="hooklight-link-title"
        aria-describedby="hooklight-link-description">
        <span class="hooklight-warning-icon" aria-hidden="true">!</span>
        <h2 id="hooklight-link-title">Guard recomienda no abrir este enlace</h2>
        <p id="hooklight-link-description">Este correo tiene riesgo <strong data-hooklight-risk></strong>. El enlace apunta a:</p>
        <code></code>
        <button class="hooklight-back" type="button" autofocus>Volver al correo</button>
        <button class="hooklight-proceed" type="button">Abrir de todos modos</button>
      </dialog>`;
    document.body.append(root);
    ui = {root, trigger: root.querySelector(".hooklight-trigger"), panel: root.querySelector(".hooklight-panel"),
      dialog: root.querySelector("dialog"), marks: root.querySelector(".hooklight-marks")};
    ui.trigger.onclick = analyze;
    ui.dialog.querySelector(".hooklight-back").onclick = () => dismissWarning();
    ui.dialog.querySelector(".hooklight-proceed").onclick = openAnyway;
    ui.dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      dismissWarning();
    });
  }

  async function refreshAvailability() {
    if (statusInFlight || contextInvalidated) return;
    statusInFlight = true;
    const request = ++availability;
    let response;
    try {
      response = await chrome.runtime.sendMessage({type: "HOOKLIGHT_AUTH_STATUS"});
      if (isInvalidated(response?.error)) return updatedNotice();
    } catch (error) {
      if (isInvalidated(error)) return updatedNotice();
      response = null;
    } finally { statusInFlight = false; }
    if (request !== availability) return;
    authorized = Boolean(response?.ok && response.data?.authenticated && response.data?.available);
    if (authorized) mount();
    else unmount();
    clearTimeout(retryTimer);
    if (!response?.ok && retryCount++ < 6) retryTimer = setTimeout(refreshAvailability, 1000 * retryCount);
  }

  function scheduleLifecycle() {
    if (contextInvalidated) return;
    if (lifecycleTimer !== undefined) return;
    lifecycleTimer = setTimeout(() => {
      lifecycleTimer = undefined;
      if (location.href !== lastUrl) { lastUrl = location.href; clearAnalysis(); }
      if (authorized) mount();
      refreshAvailability();
    }, 250);
  }

  function routeChanged() { if (contextInvalidated) return updatedNotice(); clearAnalysis(); scheduleLifecycle(); }
  // Only webmail structure changes are relevant. Ignore Guard's own rendering/marks.
  const structure = provider?.structure || '[role="main"], [role="navigation"], .a3s, .adn, .AO';
  const lifecycleObserver = new MutationObserver((records) => {
    if (records.some(({target, addedNodes, removedNodes}) =>
      !ui?.root.contains(target) && [...addedNodes, ...removedNodes].some((node) =>
        node.nodeType === Node.ELEMENT_NODE && (node.id === ROOT_ID ||
          node.matches?.(structure) || node.querySelector?.(structure))))) scheduleLifecycle();
  });
  lifecycleObserver.observe(document.documentElement, {childList: true, subtree: true});

  document.addEventListener("click", warnBeforeOpening, true);
  document.addEventListener("auxclick", warnBeforeOpening, true);
  document.addEventListener("scroll", requestMarks, {capture: true, passive: true});
  window.addEventListener("resize", requestMarks, {passive: true});
  window.addEventListener("hashchange", routeChanged);
  window.addEventListener("popstate", routeChanged);
  window.addEventListener("focus", scheduleLifecycle);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) scheduleLifecycle(); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && ui && !ui.dialog.open && !ui.panel.hidden) {
      event.preventDefault();
      closePanel();
    }
  });
  chrome.storage.onChanged.addListener((_changes, areaName) => {
    if (areaName === "session") { retryCount = 0; scheduleLifecycle(); }
  });
  chrome.runtime.onMessage.addListener((event) => {
    if (event?.type === "HOOKLIGHT_SESSION_CHANGED") { retryCount = 0; scheduleLifecycle(); }
  });
  refreshAvailability();
})();
