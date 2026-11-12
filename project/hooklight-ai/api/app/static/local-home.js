const cards = [...document.querySelectorAll(".service-card[data-service]")];
const refreshButton = document.querySelector("#refresh-status");
const availableCount = document.querySelector("#available-count");
const lastCheck = document.querySelector("#last-check");
const apiState = document.querySelector("#api-state");
const databaseState = document.querySelector("#database-state");
const coreLights = [...document.querySelectorAll(".core-row .status-light")];
const isolationTitle = document.querySelector("#isolation-title");
const isolationState = document.querySelector("#isolation-state");

function setCoreState(online) {
  const stateText = online ? "Disponible" : "Sin respuesta";
  [apiState, databaseState].forEach((element) => { element.textContent = stateText; });
  coreLights.forEach((light) => {
    light.classList.remove("checking", "online", "offline");
    light.classList.add(online ? "online" : "offline");
  });
}

function setCardState(card, online) {
  card.classList.remove("online", "offline");
  card.classList.add(online ? "online" : "offline");
  card.querySelector(".service-status b").textContent = online ? "Disponible" : "Sin respuesta";
}

async function refreshStatus() {
  refreshButton.disabled = true;
  refreshButton.textContent = "Comprobando…";
  cards.forEach((card) => {
    card.classList.remove("online", "offline");
    card.querySelector(".service-status b").textContent = "Comprobando";
  });
  coreLights.forEach((light) => { light.className = "status-light checking"; });

  let report;
  try {
    const response = await fetch("/v1/local/services", { cache: "no-store" });
    if (!response.ok) throw new Error("service status unavailable");
    report = await response.json();
    setCoreState(report.api === true && report.database === true);
    const isolated = report.isolation?.enabled === true && report.isolation?.workflows_required === true && report.services.workflow === true;
    const mode = report.mode === "local_live_test" ? "LIVE TEST" : "LOCAL SAFE";
    isolationTitle.textContent = isolated ? `Modo ${mode} protegido con n8n` : "Configuración LOCAL incompleta";
    isolationState.textContent = isolated ? mode : "REVISAR";
    const detail = document.querySelector("#isolation-detail");
    if (detail) {
      detail.textContent = report.mode === "local_live_test"
        ? "Groq sin identificadores · un destinatario autorizado · Mailgun con tope de un correo · tracking HTTPS temporal."
        : "Groq sin identificadores · fallback local · Mailpit como único transporte · n8n obligatorio.";
      const generation = report.generation || {};
      const aiState = ({available:"última generación IA correcta",unavailable:"IA no disponible; fallback activo",invalid_response:"respuesta IA inválida; fallback activo",unchecked:"IA todavía no comprobada en esta sesión"})[generation.status] || "IA sin diagnóstico";
      detail.textContent += ` ${aiState}.`;
    }
  } catch (_error) {
    setCoreState(false);
    report = { services: {} };
    isolationTitle.textContent = "No se pudo verificar el aislamiento";
    isolationState.textContent = "SIN DATOS";
  }

  let online = 0;
  cards.forEach((card) => {
    const isOnline = report.services[card.dataset.service] === true;
    setCardState(card, isOnline);
    if (isOnline) online += 1;
  });
  availableCount.textContent = `${online} de ${cards.length} accesos disponibles`;
  lastCheck.textContent = `Actualizado ${new Date().toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" })}`;
  refreshButton.disabled = false;
  refreshButton.textContent = "Actualizar";
}

function updateClock() {
  document.querySelector("#local-clock").textContent = new Date().toLocaleTimeString("es-AR", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

refreshButton.addEventListener("click", refreshStatus);
updateClock();
window.setInterval(updateClock, 30000);
refreshStatus();
