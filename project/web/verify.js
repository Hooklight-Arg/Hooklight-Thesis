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
  var registerButton = document.querySelector("[data-verify-register]");
  var registerHome = registerButton?.parentElement;
  var planStatus = document.querySelector("#verify-plan-status");
  var button = form.querySelector('button[type=submit]');
  var requestVersion = 0;
  var timeZone = "America/Argentina/Buenos_Aires";
  var statusNode = document.querySelector("#verify-form-status");
  var resultNode = document.querySelector("#verify-result");
  var exampleChoice = 0;
  var examplesPromise;
  registerButton?.addEventListener("click", function () {
    window.HooklightProductAccess?.open("signup", "/soluciones/verify.html#verify-form");
  });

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

  function quotaText(quota, brief = false) {
    var guest = !window.HooklightProductAccess?.state().user;
    var nextDate = !brief && quota.next_available_at ? " Podés volver a consultar el " + renewalLabel(quota.next_available_at) + "." : "";
    if (quota.security_limited) {
      // Tope técnico diario (planes sin tope comercial) o pausa breve por consultas seguidas.
      var daily = quota.next_available_at && new Date(quota.next_available_at) - Date.now() > 10 * 60 * 1000;
      if (daily) return "Llegaste al tope diario de seguridad de Verify." +
        (brief ? "" : " Se renueva el " + renewalLabel(quota.next_available_at) + ".");
      return "Alcanzaste un límite de seguridad de Verify." + nextDate;
    }
    if (guest) return quota.remaining > 0 ? "Podés hacer una consulta sin cuenta." :
      "Ya usaste tu consulta sin cuenta. Registrate para seguir usando Verify.";
    if (quota.remaining === null || quota.support) return "Consultas sin límite.";
    if (quota.addon_limit > 0) return "Saldo base: " + quota.base_remaining + ". Saldo de add-ons: " + quota.addon_remaining +
      "." + (!brief && quota.next_renewal_at ? " Próxima renovación: " + renewalLabel(quota.next_renewal_at) + "." : "") +
      (quota.remaining === 0 ? nextDate : "");
    var frequency = quota.window_hours === 720 ? " cada 30 días" : quota.window_hours === 168 ? " cada 7 días" : quota.window_hours === 24 ? " por día" : "";
    if (quota.remaining > 0) {
      var remaining = (quota.remaining === 1 ? "Te queda 1 consulta" : "Te quedan " + quota.remaining + " consultas") + ".";
      return brief || quota.limit == null || quota.remaining === quota.limit ? remaining :
        remaining + " El límite es de " + quota.limit + (quota.limit === 1 ? " consulta" : " consultas") + frequency + ".";
    }
    return "Ya usaste " + (quota.limit === 1 ? "tu consulta" : "todas tus consultas") + "." + nextDate;
  }

  function renderQuota(quota) {
    var unlimited = quota.remaining === null || quota.support;
    var exhausted = !unlimited && quota.remaining === 0;
    var signedIn = Boolean(window.HooklightProductAccess?.state().user);
    if (registerButton) {
      registerButton.hidden = signedIn || !exhausted;
      if (!registerButton.hidden && !resultNode.hidden) {
        if (registerButton.parentElement !== resultNode) resultNode.append(registerButton);
      } else if (registerButton.parentElement !== registerHome) {
        quotaNode.after(registerButton);
      }
    }
    quotaNode.hidden = signedIn && !exhausted && !quota.security_limited;
    quotaNode.textContent = quotaNode.hidden ? "" : quotaText(quota);
    showPlanStatus(quotaText(quota, true));
    button.disabled = exhausted;
    button.title = exhausted ? quotaNode.textContent : "";
    if (exhausted) button.setAttribute("aria-describedby", quotaNode.id);
    else button.removeAttribute("aria-describedby");
  }

  function showPlanStatus(text) {
    var account = window.HooklightProductAccess?.state();
    var plan = account?.ent?.plan?.name;
    planStatus.hidden = !account?.user;
    planStatus.textContent = account?.user
      ? (plan ? "Tu plan: " + plan + " · " : "") + text
      : "";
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
        quotaNode.textContent = error.message;
        quotaNode.hidden = false;
        showPlanStatus(accountQuotaError());
        button.disabled = true;
        button.title = "";
      });
  }
  function accountQuotaError() {
    var plan = window.HooklightProductAccess?.state().ent;
    return plan?.products.includes("verify")
      ? "Por ahora no pudimos comprobar tus consultas."
      : "Tu cuenta no tiene acceso a Verify.";
  }
  window.addEventListener("hooklight-product-context", function () {
    exampleChoice++;
    form.removeAttribute("aria-busy");
    button.disabled = true;
    if (registerButton) registerButton.hidden = true;
    planStatus.hidden = true;
    planStatus.textContent = "";
    quotaNode.textContent = "Consultando disponibilidad…";
    quotaNode.hidden = false;
    form.reset();
    resultNode.hidden = true;
    statusNode.textContent = "";
    refreshQuota();
  });
  button.disabled = true;
  refreshQuota();
  // El saldo pudo cambiar en otra pestaña o dispositivo: se vuelve a consultar al volver a la página,
  // así el tope diario se avisa antes de enviar y no recién con el 429.
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && !form.hasAttribute("aria-busy")) refreshQuota();
  });
  window.addEventListener("pageshow", function (event) { if (event.persisted) refreshQuota(); });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (form.hasAttribute("aria-busy")) return;
    form.setAttribute("aria-busy", "true");
    exampleChoice++;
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
      window.dispatchEvent(new Event('hooklight-product-updated'));
      button.disabled = true;
      statusNode.textContent = "Consulta completada.";
    } catch (error) {
      if (version !== requestVersion) return;
      statusNode.classList.add("is-error");
      statusNode.textContent = error.message;
    } finally {
      if (version === requestVersion) {
        form.removeAttribute("aria-busy");
        await refreshQuota();
      }
    }
  });

  async function showExample(name) {
    var choice = ++exampleChoice;
    try {
      examplesPromise ??= fetch("/assets/verify-ejemplos.json").then(function(response) {
        if (!response.ok) throw new Error();
        return response.json();
      }).catch(function(error) {
        examplesPromise = null;
        throw error;
      });
      var example = (await examplesPromise)[name];
      if (choice !== exampleChoice) return;
      form.reset();
      form.elements.consultation_type.value = "email";
      form.elements.sender.value = example.sender;
      form.elements.subject.value = example.subject;
      form.elements.content.value = example.content;
      form.elements.links.value = example.links.join("\n");
      statusNode.classList.remove("is-error");
      statusNode.textContent = "";
      renderResult({ analysis: example.analysis }, true);
    } catch {
      if (choice !== exampleChoice) return;
      statusNode.classList.add("is-error");
      statusNode.textContent = "No pudimos abrir el ejemplo. Volvé a intentar.";
    }
  }

  document.querySelectorAll("[data-verify-example]").forEach(function(control) {
    control.addEventListener("click", function() {
      if (!form.hasAttribute("aria-busy")) showExample(control.dataset.verifyExample);
    });
  });
  var initialExample = new URLSearchParams(location.search).get("ejemplo");
  if (["sospechoso", "seguro"].includes(initialExample)) showExample(initialExample);

  function renderResult(response, example = false) {
    var analysis = response.analysis;
    if (example) delete resultNode.dataset.consultationId;
    else resultNode.dataset.consultationId = response.consultation_id;
    resultNode.querySelector(".eyebrow").textContent = example ? "Ejemplo de Verify · sin usar consultas" : "Resultado orientativo";
    document.querySelector("#verify-score").textContent = analysis.risk_score + "/100";
    document.querySelector("#verify-result-title").textContent = "Riesgo " + analysis.risk_level;
    document.querySelector("#verify-action").textContent = analysis.suggested_action;
    document.querySelector("#verify-reasons").innerHTML = (analysis.reasons.length ? analysis.reasons : [{ description: "No se detectaron señales fuertes con la información compartida." }]).map(function (item) { return "<li><strong>+"+(item.weight||0)+"</strong> " + escapeHtml(item.description) + "</li>"; }).join("");
    document.querySelector("#verify-advice").innerHTML = analysis.preventive_advice.map(function (item) { return "<li>" + escapeHtml(item) + "</li>"; }).join("");
    document.querySelector("#verify-privacy").textContent = example
      ? "El contenido y las direcciones son ficticios. El ejemplo no descuenta consultas."
      : response.content_retained
      ? response.privacy_notice
      : "El contenido que compartiste se descartó al terminar.";
    resultNode.hidden = false;
    resultNode.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: "start" });
  }

  function escapeHtml(value) {
    var node = document.createElement("span");
    node.textContent = value;
    return node.innerHTML;
  }
})();
