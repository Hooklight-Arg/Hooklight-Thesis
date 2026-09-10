const cards = [...document.querySelectorAll(".service-card[data-service]")];
const refreshButton = document.querySelector("#refresh-status");
const availableCount = document.querySelector("#available-count");
const lastCheck = document.querySelector("#last-check");
const apiState = document.querySelector("#api-state");
const databaseState = document.querySelector("#database-state");
const coreLights = [...document.querySelectorAll(".core-row .status-light")];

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
  } catch (_error) {
    setCoreState(false);
    report = { services: {} };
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
