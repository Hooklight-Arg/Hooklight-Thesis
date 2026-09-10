(() => {
  const ROOT_ID = "hooklight-gmail-analyzer";

  function text(selector) {
    const nodes = [...document.querySelectorAll(selector)].filter((node) => node.offsetParent !== null);
    return nodes.at(-1)?.innerText?.trim() || "";
  }

  function currentEmail() {
    const body = text(".a3s.aiL, .a3s");
    const senderNodes = [...document.querySelectorAll(".gD")].filter((node) => node.offsetParent !== null);
    const senderNode = senderNodes.at(-1);
    const senderEmail = senderNode?.getAttribute("email") || "";
    const senderName = senderNode?.innerText?.trim() || "";
    const links = [...document.querySelectorAll(".a3s.aiL a[href], .a3s a[href]")]
      .filter((node) => node.offsetParent !== null)
      .map((node) => node.href)
      .filter(Boolean)
      .slice(0, 25);

    return {
      sender: senderName && senderEmail ? `${senderName} <${senderEmail}>` : senderEmail || senderName,
      subject: text("h2.hP"),
      body,
      links: [...new Set(links)],
      attachments: [...document.querySelectorAll(".aQH .aV3, .aZo")]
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
      ${reasons ? `<ul>${reasons}</ul>` : ""}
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

    if (!email.subject && !email.body) {
      panel.innerHTML = "Abrí un correo de Gmail antes de analizarlo.";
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
    if (response?.ok && response.data?.authenticated && response.data?.analysis_enabled) mount();
    else unmount();
  }

  chrome.storage.onChanged.addListener((_changes, areaName) => {
    if (areaName === "session") refreshAvailability();
  });
  refreshAvailability();
})();
