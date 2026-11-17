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
  var quotaChip = document.querySelector("#verify-quota-chip");
  var button = form.querySelector('button[type=submit]');
  var requestVersion = 0;
  var timeZone = "America/Argentina/Buenos_Aires";
  var statusNode = document.querySelector("#verify-form-status");
  var resultNode = document.querySelector("#verify-result");

  function headers() {
    return { "Content-Type": "application/json", "X-Hooklight-Verify-Visitor": visitorId };
  }

  function renewalLabel(value) {
    var date = new Date(value);
    var year = new Intl.DateTimeFormat("es-AR", { timeZone, year: "numeric" });
    var dateOptions = { timeZone, day: "2-digit", month: "2-digit" };
    if (year.format(date) !== year.format(new Date())) dateOptions.year = "numeric";
    var day = new Intl.DateTimeFormat("es-AR", dateOptions).format(date);
    var time = new Intl.DateTimeFormat("es-AR", { timeZone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(date);
    return day + " a las " + time;
  }

  function quotaText(quota) {
    var unlimitedLabels = { administration: "cuenta de administración", evaluation: "cuenta de evaluación", configured: "uso ilimitado habilitado", support: "modo soporte" };
    if (quota.remaining === null || quota.support) {
      var reason = unlimitedLabels[quota.unlimited_reason || (quota.support ? "support" : "")];
      return "Consultas sin límite" + (reason ? " (" + reason + ")" : "");
    }
    var plan = quota.plan_name || ({ free: "Gratis", plus: "Plus", pro: "Pro", clients: "Clientes" })[quota.plan] || quota.plan;
    var label = quota.plan === "internal" ? "Equipo Hooklight" : "Plan " + plan;
    var frequency=quota.window_hours===168?"por semana":quota.window_hours===720?"por mes":quota.window_hours===24?"por día":"cada "+quota.window_hours+" horas";
    if(quota.limit!=null)label+=" · "+quota.limit+" "+(quota.limit===1?"consulta":"consultas")+" "+frequency;
    if(quota.security_limited) return label + ' · Alcanzaste un límite de seguridad de Verify.' + (quota.next_available_at ? ' Podés volver a consultar el '+renewalLabel(quota.next_available_at)+'.' : '');
    var period = quota.window_hours === 720 ? " en los últimos 30 días" : quota.window_hours === 168 ? " en los últimos 7 días" : quota.window_hours === 24 ? " hoy" : "";
    if (quota.remaining > 0) {
      return label + " · " + (quota.remaining === 1 ? "Te queda 1 consulta" : "Te quedan " + quota.remaining + " consultas") + period + ".";
    }
    var used = quota.limit === 1 ? "Ya usaste tu consulta" : "Ya usaste todas tus consultas";
    return label + " · " + used + (quota.window_hours===720 ? " de los últimos 30 días" : quota.window_hours===168 ? " de los últimos 7 días" : period ? " de" + period : " del plan") + "."
      + (quota.next_available_at ? " Se libera una consulta el " + renewalLabel(quota.next_available_at) + "." : "");
  }

  function renderQuota(quota) {
    var unlimited = quota.remaining === null || quota.support;
    var exhausted = !unlimited && quota.remaining === 0;
    quotaChip.textContent = unlimited ? "Ilimitado" : exhausted ? "Sin consultas" : "Disponible";
    quotaChip.className = "status " + (exhausted ? "status-soon" : "status-available");
    quotaChip.hidden = false;
    quotaNode.textContent = quotaText(quota);
    button.disabled = exhausted;
    button.title = exhausted ? quotaNode.textContent : "";
    if (exhausted) button.setAttribute("aria-describedby", quotaNode.id);
    else button.removeAttribute("aria-describedby");
  }

  async function request(path, options) {
    if(window.HooklightProductAccess)return window.HooklightProductAccess.request(path,options);
    var response = await fetch(apiBase + path, options);
    var body = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(body.detail || "No se pudo completar la consulta.");
    return body;
  }

  function refreshQuota() {
    var version = ++requestVersion;
    return request("/v1/verify/quota", { headers: headers() })
      .then(function (quota) { if (version === requestVersion) renderQuota(quota); })
      .catch(function (error) {
        if (version !== requestVersion || error.name === "AbortError") return;
        quotaChip.hidden = true;
        quotaNode.textContent = error.message;
        button.disabled = true;
        button.title = "";
      });
  }
  window.addEventListener("hooklight-product-context", function () {
    button.disabled = true;
    quotaChip.hidden = true;
    quotaNode.textContent = "Consultando disponibilidad…";
    form.reset();
    resultNode.hidden = true;
    statusNode.textContent = "";
    refreshQuota();
  });
  button.disabled = true;
  refreshQuota();

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    statusNode.classList.remove("is-error");
    statusNode.textContent = "Analizando señales…";
    var version = requestVersion;
    button.disabled = true;
    var data = new FormData(form);
    var payload = {
      consultation_type: data.get("consultation_type"),
      sender: data.get("sender").trim(),
      subject: data.get("subject").trim(),
      content: data.get("content").trim(),
      links: data.get("links").split(/\r?\n/).map(function (value) { return value.trim(); }).filter(Boolean),
      attachment_names: data.get('attachment_names').split(/\r?\n/).map(function(v){return v.trim();}).filter(Boolean),
      voluntary_submission: data.get("voluntary_submission") === "on"
    };
    try {
      var response = await request("/v1/verify/consultations", { method: "POST", headers: headers(), body: JSON.stringify(payload) });
      if (version !== requestVersion) return;
      renderResult(response);
      renderQuota(response.quota);
      button.disabled = true;
      statusNode.textContent = "Consulta completada.";
    } catch (error) {
      if (version !== requestVersion) return;
      statusNode.classList.add("is-error");
      statusNode.textContent = error.message;
    } finally {
      if (version === requestVersion) await refreshQuota();
    }
  });

  function renderResult(response) {
    var analysis = response.analysis;
    resultNode.dataset.consultationId = response.consultation_id;
    document.querySelector("#verify-score").textContent = analysis.risk_score + "/100";
    document.querySelector("#verify-result-title").textContent = "Riesgo " + analysis.risk_level;
    document.querySelector("#verify-action").textContent = analysis.suggested_action;
    document.querySelector("#verify-reasons").innerHTML = (analysis.reasons.length ? analysis.reasons : [{ description: "No se detectaron señales fuertes con la información compartida." }]).map(function (item) { return "<li><strong>+"+(item.weight||0)+"</strong> " + escapeHtml(item.description) + "</li>"; }).join("");
    document.querySelector("#verify-advice").innerHTML = analysis.preventive_advice.map(function (item) { return "<li>" + escapeHtml(item) + "</li>"; }).join("");
    document.querySelector("#verify-privacy").textContent = response.privacy_notice+' Base de reglas: '+analysis.rules_score+'/100. '+(analysis.ai_status==='available'?'Incluye segunda opinión de IA.':'Análisis por reglas; IA de refuerzo '+(analysis.ai_status==='disabled'?'desactivada.':'no disponible.'))+(analysis.catalog_status==='available'?' Catálogo de marcas consultado.':' Catálogo de marcas no disponible en este análisis.');
    resultNode.hidden = false;
    resultNode.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: "start" });
  }

  function escapeHtml(value) {
    var node = document.createElement("span");
    node.textContent = value;
    return node.innerHTML;
  }
})();
