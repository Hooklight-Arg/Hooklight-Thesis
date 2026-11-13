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

  var currentQuota = null;
  function quotaText(quota) {
    currentQuota=quota;
    form.querySelector('button[type=submit]').disabled=quota.remaining===0&&!quota.support;
    if(quota.plan==='internal')return `${window.HooklightProductAccess.state().user.organization_name} · Consultas sin límite de plan`;
    var label=quota.plan==='free'?'Gratis':quota.plan.toUpperCase();
    return label+' · '+quota.remaining+' consultas disponibles'+(quota.limit?' de '+quota.limit:'')+(quota.window_hours?' · ventana móvil de '+quota.window_hours+' h':'')+(quota.remaining===0?' · Cuota agotada. Se libera el '+new Date(quota.next_available_at).toLocaleString('es-AR')+'.':'');
  }

  async function request(path, options) {
    if(window.HooklightProductAccess)return window.HooklightProductAccess.request(path,options);
    var response = await fetch(apiBase + path, options);
    var body = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(body.detail || "No se pudo completar la consulta.");
    return body;
  }

  function refreshQuota(){return request("/v1/verify/quota", { headers: headers() })
    .then(function (quota) { quotaNode.textContent = quotaText(quota); })
    .catch(function (error) { if(error.name!=="AbortError")quotaNode.textContent = error.message; });}
  window.addEventListener("hooklight-product-context",function(){currentQuota=null;form.querySelector('button[type=submit]').disabled=true;form.reset();resultNode.hidden=true;statusNode.textContent="";refreshQuota();});
  refreshQuota();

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
      attachment_names: data.get('attachment_names').split(/\r?\n/).map(function(v){return v.trim();}).filter(Boolean),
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
      await refreshQuota();
      button.disabled = currentQuota?.remaining===0&&!currentQuota?.support;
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
