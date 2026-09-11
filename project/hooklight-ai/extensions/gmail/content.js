(() => {
  const ROOT_ID = "hooklight-gmail-analyzer";

  function text(selector) {
    const nodes = [...document.querySelectorAll(selector)].filter((node) => node.offsetParent !== null);
    return nodes.at(-1)?.innerText?.trim() || "";
  }

  function currentEmail() {
    const visibleBodies = [...document.querySelectorAll(".a3s.aiL, .a3s")]
      .filter((node) => node.offsetParent !== null && node.innerText.trim());
    if (visibleBodies.length !== 1) {
      return {
        error: visibleBodies.length === 0
          ? "Abrí un correo de Gmail antes de analizarlo."
          : "Dejá expandido un solo mensaje del hilo para elegirlo sin mezclar contenido.",
      };
    }
    const bodyNode = visibleBodies[0];
    const messageContainer = bodyNode.closest(".adn, .gs") || bodyNode.parentElement || bodyNode;
    const senderNode = [...messageContainer.querySelectorAll(".gD")]
      .filter((node) => node.offsetParent !== null)
      .at(-1);
    const senderEmail = senderNode?.getAttribute("email") || "";
    const senderName = senderNode?.innerText?.trim() || "";
    const links = [...bodyNode.querySelectorAll("a[href]")]
      .map((node) => node.href)
      .filter(Boolean)
      .slice(0, 25);

    return {
      sender: senderName && senderEmail ? `${senderName} <${senderEmail}>` : senderEmail || senderName,
      subject: text("h2.hP"),
      body: bodyNode.innerText.trim(),
      links: [...new Set(links)],
      attachments: [...messageContainer.querySelectorAll(".aQH .aV3, .aZo")]
        .map((node) => node.innerText.trim())
        .filter(Boolean)
        .slice(0, 15),
    };
  }

  function render(result) {
    const reasons = (result.reasons || [])
      .map((reason) => `<li>${escapeHtml(reason.description || String(reason))}</li>`)
      .join("");
    panel.innerHTML = `
      <button class="hooklight-close" type="button" aria-label="Cerrar">×</button>
      <strong>Riesgo ${escapeHtml(result.risk_level)}</strong>
      <span class="hooklight-score">${Number(result.risk_score) || 0}/100</span>
      <p>${escapeHtml(result.suggested_action || "Revisar el mensaje antes de actuar.")}</p>
      ${reasons ? `<h4>Señales observadas</h4><ul>${reasons}</ul>` : ""}
      ${(result.preventive_advice || []).length ? `<h4>Qué hacer ahora</h4><ul>${result.preventive_advice.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>` : ""}
      <small>Guard analizó únicamente este mensaje abierto. No recorrió tu bandeja ni conservó su contenido.</small>
    `;
    panel.querySelector(".hooklight-close").addEventListener("click", () => panel.hidden = true);
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>'"]/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", "\"": "&quot;"
    })[char]);
  }

  async function analyze() {
    const email = currentEmail();
    panel.hidden = false;
    panel.innerHTML = "Analizando correo abierto…";

    if (email.error) {
      panel.innerHTML = escapeHtml(email.error);
      return;
    }

    try {
      const response = await chrome.runtime.sendMessage({
        type: "HOOKLIGHT_ANALYZE_EMAIL",
        payload: email,
      });
      if (!response?.ok) throw new Error(response?.error || "Sin respuesta");
      render(response.data);
    } catch (error) {
      panel.innerHTML = `No se pudo completar el análisis (${escapeHtml(error.message)}).`;
    }
  }

  let panel;

  function unmount() {
    document.getElementById(ROOT_ID)?.remove();
    panel = undefined;
  }

  function mount() {
    if (document.getElementById(ROOT_ID)) return;
    const root = document.createElement("div");
    root.id = ROOT_ID;
    root.innerHTML = `
      <button class="hooklight-trigger" type="button">Analizar con Hooklight</button>
      <aside class="hooklight-panel" hidden></aside>
    `;
    document.body.appendChild(root);
    panel = root.querySelector(".hooklight-panel");
    root.querySelector(".hooklight-trigger").addEventListener("click", analyze);
  }

  async function refreshAvailability() {
    const response = await chrome.runtime.sendMessage({ type: "HOOKLIGHT_AUTH_STATUS" }).catch(() => null);
    if (response?.ok && response.data?.authenticated && response.data?.available) mount();
    else unmount();
  }

  chrome.storage.onChanged.addListener((_changes, areaName) => {
    if (areaName === "session") refreshAvailability();
  });
  refreshAvailability();
})();
