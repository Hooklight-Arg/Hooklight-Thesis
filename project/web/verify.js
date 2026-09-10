(function () {
  var form = document.querySelector("#verify-form");
  if (!form) return;

  var apiBase = ["127.0.0.1", "localhost"].includes(window.location.hostname) && window.location.port === "8765"
    ? "http://127.0.0.1:8010"
    : window.location.origin;
  var visitorKey = "hooklight-verify-visitor";
  var visitorId = localStorage.getItem(visitorKey);
  if (!visitorId) {
    visitorId = crypto.randomUUID();
    localStorage.setItem(visitorKey, visitorId);
  }

  var quotaNode = document.querySelector("#verify-quota");
  var statusNode = document.querySelector("#verify-form-status");
  var resultNode = document.querySelector("#verify-result");

  function headers() {
    return { "Content-Type": "application/json", "X-Hooklight-Verify-Visitor": visitorId };
  }

  function quotaText(quota) {
    if (quota.plan === "plus") return quota.next_available_at ? "Plus · control antiabuso temporal" : "Plus · activo durante el mes contratado";
    if (quota.remaining === 1) return "Gratis · 1 consulta disponible esta semana";
    return "Gratis · próxima consulta: " + new Date(quota.next_available_at).toLocaleString("es-AR");
  }

  async function request(path, options) {
    var response = await fetch(apiBase + path, options);
    var body = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(body.detail || "No se pudo completar la consulta.");
    return body;
  }

  request("/v1/verify/quota", { headers: headers() })
    .then(function (quota) { quotaNode.textContent = quotaText(quota); })
    .catch(function () { quotaNode.textContent = "Disponibilidad no accesible"; });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    statusNode.classList.remove("is-error");
    statusNode.textContent = "Analizando señales…";
    var button = form.querySelector("button[type=submit]");
    button.disabled = true;
    var data = new FormData(form);
    var payload = {
      consultation_type: data.get("consultation_type"),
      sender: data.get("sender").trim(),
      subject: data.get("subject").trim(),
      content: data.get("content").trim(),
      links: data.get("links").split(/\r?\n/).map(function (value) { return value.trim(); }).filter(Boolean),
      attachment_names: [],
      voluntary_submission: data.get("voluntary_submission") === "on"
    };
    try {
      var response = await request("/v1/verify/consultations", { method: "POST", headers: headers(), body: JSON.stringify(payload) });
      renderResult(response);
      quotaNode.textContent = quotaText(response.quota);
      statusNode.textContent = "Consulta completada.";
    } catch (error) {
      statusNode.classList.add("is-error");
      statusNode.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  function renderResult(response) {
    var analysis = response.analysis;
    resultNode.dataset.consultationId = response.consultation_id;
    document.querySelector("#verify-score").textContent = analysis.risk_score + "/100";
    document.querySelector("#verify-result-title").textContent = "Riesgo " + analysis.risk_level;
    document.querySelector("#verify-action").textContent = analysis.suggested_action;
    document.querySelector("#verify-reasons").innerHTML = (analysis.reasons.length ? analysis.reasons : [{ description: "No se detectaron señales fuertes con la información compartida." }]).map(function (item) { return "<li>" + escapeHtml(item.description) + "</li>"; }).join("");
    document.querySelector("#verify-advice").innerHTML = analysis.preventive_advice.map(function (item) { return "<li>" + escapeHtml(item) + "</li>"; }).join("");
    document.querySelector("#verify-privacy").textContent = response.privacy_notice;
    resultNode.hidden = false;
    resultNode.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function escapeHtml(value) {
    var node = document.createElement("span");
    node.textContent = value;
    return node.innerHTML;
  }
})();
