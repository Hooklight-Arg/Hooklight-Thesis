(function () {
  var lessonsNode = document.querySelector("#academy-lessons");
  if (!lessonsNode) return;

  var apiBase = ["127.0.0.1", "localhost"].includes(window.location.hostname) && window.location.port === "8765"
    ? "http://127.0.0.1:8010"
    : window.location.origin;
  var learnerKey = "hooklight-verify-visitor";
  var learnerId = localStorage.getItem(learnerKey);
  if (!learnerId) {
    learnerId = crypto.randomUUID();
    localStorage.setItem(learnerKey, learnerId);
  }

  var state = { path: null, activeLesson: null };
  var dialog = document.querySelector("#academy-dialog");
  var statusNode = document.querySelector("#academy-status");
  var progress = document.querySelector(".academy-progress-card");
  var recommendations = document.querySelector("#academy-recommendation-copy");

  function headers() {
    return { "Content-Type": "application/json", "X-Hooklight-Academy-Learner": learnerId };
  }

  async function request(path, options) {
    if(window.HooklightProductAccess)return window.HooklightProductAccess.request(path,options);
    var response = await fetch(apiBase + path, options || { headers: headers() });
    var body = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(body.detail || "No se pudo consultar Academy.");
    return body;
  }

  function renderPath(path) {
    state.path = path;
    var recommended = new Set(path.recommendations.map(function (item) { return item.lesson_slug; }));
    document.querySelector("#academy-progress-bar").style.width = path.completion_percent + "%";
    document.querySelector("#academy-progress-value").textContent = path.completion_percent + "%";
    document.querySelector("#academy-progress-copy").textContent = path.completed_lessons + " de " + path.total_lessons + " prácticas completadas.";
    progress.hidden = false;
    recommendations.hidden = false;
    recommendations.textContent = path.recommendations.some(function(r){return r.source!=="Base preventiva";})
      ? "Encontrá prácticas sugeridas a partir de las consultas del equipo y lo que necesitan reforzar."
      : "Elegí un ejercicio para empezar.";
    lessonsNode.innerHTML = path.lessons.map(function (lesson) {
      var classes = ["academy-lesson", recommended.has(lesson.slug) ? "is-recommended" : "", lesson.completed ? "is-complete" : ""].filter(Boolean).join(" ");
      return '<article class="' + classes + '"><div class="academy-lesson-top"><span class="academy-lesson-tag">' + (recommended.has(lesson.slug) ? "RECOMENDADO" : lesson.duration_minutes + " MIN") + '</span><span class="academy-lesson-state">' + (lesson.completed ? "Completado" : lesson.attempts ? lesson.attempts + " intento(s)" : "Pendiente") + '</span></div><h3>' + escapeHtml(lesson.title) + '</h3><p>' + escapeHtml(lesson.summary) + '</p>' + path.recommendations.filter(function(r){return r.lesson_slug===lesson.slug;}).map(function(r){return '<p class="academy-evidence"><strong>'+escapeHtml(r.source)+'</strong> · '+escapeHtml(r.reason)+'</p>';}).join('') + '<ul>' + lesson.topics.map(function (topic) { return "<li>" + escapeHtml(topic) + "</li>"; }).join("") + '</ul><button class="button button-light" type="button" data-lesson="' + escapeHtml(lesson.slug) + '">' + (lesson.completed ? "Repasar" : "Practicar") + " →</button></article>";
    }).join("");
  }

  function openLesson(slug) {
    var lesson = state.path.lessons.find(function (item) { return item.slug === slug; });
    if (!lesson) return;
    state.activeLesson = lesson;
    document.querySelector("#academy-dialog-title").textContent = lesson.title;
    document.querySelector("#academy-dialog-prompt").textContent = lesson.exercise.prompt;
    document.querySelector("#academy-dialog-options").innerHTML = lesson.exercise.options.map(function (option, index) { return '<label class="academy-option"><input type="radio" name="academy-answer" value="' + escapeHtml(option) + '" ' + (index === 0 ? "required" : "") + "><span>" + escapeHtml(option) + "</span></label>"; }).join("");
    document.querySelector("#academy-feedback").className = "academy-feedback";
    document.querySelector("#academy-feedback").textContent = "";
    dialog.showModal();
  }

  async function submitAttempt() {
    var selected = dialog.querySelector('input[name="academy-answer"]:checked');
    if (!selected) { document.querySelector("#academy-feedback").textContent = "Elegí una respuesta para continuar."; return; }
    var button = document.querySelector("#academy-submit");
    button.disabled = true;
    try {
      var result = await request("/v1/academy/lessons/" + encodeURIComponent(state.activeLesson.slug) + "/attempts", {
        method: "POST", headers: headers(), body: JSON.stringify({ answer: selected.value })
      });
      var feedback = document.querySelector("#academy-feedback");
      feedback.className = "academy-feedback " + (result.correct ? "is-correct" : "is-wrong");
      feedback.textContent = (result.correct ? "Bien. " : "Todavía no. ") + result.explanation;
      renderPath(result.path);
      window.dispatchEvent(new Event('hooklight-product-updated'));
    } catch (error) {
      document.querySelector("#academy-feedback").textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  function escapeHtml(value) {
    var node = document.createElement("span");
    node.textContent = value;
    return node.innerHTML;
  }

  lessonsNode.addEventListener("click", function (event) {
    var button = event.target.closest("[data-lesson]");
    if (button) openLesson(button.dataset.lesson);
  });
  document.querySelector("#academy-submit").addEventListener("click", submitAttempt);

  function refreshPath(){return request("/v1/academy/path", { headers: headers() }).then(function(path){statusNode.textContent="";statusNode.classList.remove("is-error");renderPath(path);}).catch(function (error) {
    if(error.name==="AbortError")return;
    statusNode.textContent = error.message;
    statusNode.classList.toggle("is-error", Boolean(window.HooklightProductAccess?.state().user));
  });}
  window.addEventListener("hooklight-product-context", function () {
    if (dialog.open) dialog.close();
    lessonsNode.replaceChildren();
    state.path = null;
    state.activeLesson = null;
    progress.hidden = true;
    recommendations.hidden = true;
    statusNode.textContent = "";
    refreshPath();
  });
  refreshPath();
})();
