const form = document.querySelector("#intake-form");
const statusBox = document.querySelector("#status");
const sectorSelect = document.querySelector("#sector");
const countrySelect = document.querySelector("#country");
const provinceSelect = document.querySelector("#province");
const departmentSelect = document.querySelector("#department");
const participantTemplate = document.querySelector("#participant-template");
const participantsContainer = document.querySelector("#participants");
const domainTemplate = document.querySelector("#domain-template");
const organizationDomainsContainer = document.querySelector("#organization-domains");
const sharedMailboxTemplate = document.querySelector("#shared-mailbox-template");
const sharedMailboxesContainer = document.querySelector("#shared-mailboxes");
const suggestedSystems = document.querySelector("#suggested-systems");
const customSystemsContainer = document.querySelector("#custom-systems");
let detailedInformationOpened = sessionStorage.getItem("hooklight_information_opened") === "true";
let pendingPayload = null;
let importedParticipants = [];

const emailSetupLabels = {
  corporate_domain: "dominio propio",
  external_service: "servicios externos",
  mixed: "dominio propio y servicios externos"
};

const recipientModeLabels = {
  individual: "cuentas personales",
  shared: "cuentas compartidas",
  mixed: "cuentas personales y compartidas"
};

function localIsoDate(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatDate(value) {
  const [year, month, day] = String(value || "").split("-");
  return year && month && day ? `${day}/${month}/${year}` : "-";
}

const startDateInput = document.querySelector("#allowed-start-date");
const endDateInput = document.querySelector("#allowed-end-date");
const todayIso = localIsoDate();
startDateInput.min = todayIso;
endDateInput.min = todayIso;
startDateInput.addEventListener("change", () => {
  endDateInput.min = startDateInput.value || todayIso;
  if (endDateInput.value && endDateInput.value < endDateInput.min) endDateInput.value = "";
});

function updateInformationStatus() {
  const status = document.querySelector("#information-open-status");
  if (!status) return;
  status.classList.toggle("opened", detailedInformationOpened);
  status.textContent = detailedInformationOpened ? "Documento abierto: deberá confirmar su lectura y comprensión antes de continuar." : "Lectura pendiente: debe abrir el documento antes de revisar la autorización.";
}

document.querySelector("#detailed-information-link").addEventListener("click", () => {
  detailedInformationOpened = true;
  sessionStorage.setItem("hooklight_information_opened", "true");
  updateInformationStatus();
});
updateInformationStatus();

const sectors = ["Administración pública", "Agroindustria", "Comercio minorista", "Comercio mayorista", "Construcción", "Consultoría y servicios profesionales", "Educación", "Energía y servicios públicos", "Finanzas y seguros", "Gastronomía", "Hotelería y turismo", "Industria y manufactura", "Logística y transporte", "Medios y comunicación", "Organización sin fines de lucro", "Salud", "Servicios jurídicos", "Tecnología y software", "Telecomunicaciones", "Otro"];

const brandCatalog = [
  { name: "ARCA", aliases: ["AFIP", "Agencia de Recaudación y Control Aduanero"], category: "Organismos y servicios públicos" },
  { name: "Mi Argentina", aliases: ["MiArgentina"], category: "Organismos y servicios públicos" },
  { name: "ANSES", aliases: [], category: "Organismos y servicios públicos" },
  { name: "ARBA", aliases: [], category: "Organismos y servicios públicos" },
  { name: "ATM Mendoza", aliases: ["Administración Tributaria Mendoza"], category: "Organismos y servicios públicos" },
  { name: "Correo Argentino", aliases: [], category: "Organismos y servicios públicos" },
  { name: "Microsoft 365", aliases: ["Office 365", "Microsoft Office"], category: "Productividad y colaboración" },
  { name: "Microsoft Outlook", aliases: ["Outlook"], category: "Productividad y colaboración" },
  { name: "Microsoft Teams", aliases: ["Teams"], category: "Productividad y colaboración" },
  { name: "Google Workspace", aliases: ["G Suite"], category: "Productividad y colaboración" },
  { name: "Gmail", aliases: ["Google Mail"], category: "Productividad y colaboración" },
  { name: "Google Drive", aliases: ["Drive"], category: "Productividad y colaboración" },
  { name: "Google Meet", aliases: ["Meet"], category: "Productividad y colaboración" },
  { name: "Slack", aliases: [], category: "Productividad y colaboración" },
  { name: "Zoom", aliases: ["Zoom Meetings"], category: "Productividad y colaboración" },
  { name: "WhatsApp Business", aliases: ["WhatsApp"], category: "Productividad y colaboración" },
  { name: "Dropbox", aliases: [], category: "Productividad y colaboración" },
  { name: "OneDrive", aliases: ["Microsoft OneDrive"], category: "Productividad y colaboración" },
  { name: "SAP", aliases: ["SAP ERP"], category: "Gestión empresarial" },
  { name: "Tango Gestión", aliases: ["Tango Software"], category: "Gestión empresarial" },
  { name: "Bejerman", aliases: ["Sistemas Bejerman"], category: "Gestión empresarial" },
  { name: "Salesforce", aliases: [], category: "Gestión empresarial" },
  { name: "HubSpot", aliases: [], category: "Gestión empresarial" },
  { name: "Oracle", aliases: ["Oracle ERP"], category: "Gestión empresarial" },
  { name: "Odoo", aliases: [], category: "Gestión empresarial" },
  { name: "Mercado Pago", aliases: ["MercadoPago"], category: "Pagos, comercio y finanzas" },
  { name: "Mercado Libre", aliases: ["MercadoLibre"], category: "Pagos, comercio y finanzas" },
  { name: "Ualá", aliases: ["Uala"], category: "Pagos, comercio y finanzas" },
  { name: "MODO", aliases: [], category: "Pagos, comercio y finanzas" },
  { name: "PayPal", aliases: [], category: "Pagos, comercio y finanzas" },
  { name: "Santander", aliases: ["Banco Santander"], category: "Pagos, comercio y finanzas" },
  { name: "Banco Nación", aliases: ["BNA", "Banco de la Nación Argentina"], category: "Pagos, comercio y finanzas" },
  { name: "Banco Galicia", aliases: ["Galicia"], category: "Pagos, comercio y finanzas" },
  { name: "BBVA", aliases: ["Banco BBVA"], category: "Pagos, comercio y finanzas" },
  { name: "PedidosYa", aliases: ["Pedidos Ya"], category: "Gastronomía, turismo y servicios" },
  { name: "Rappi", aliases: [], category: "Gastronomía, turismo y servicios" },
  { name: "Booking.com", aliases: ["Booking"], category: "Gastronomía, turismo y servicios" },
  { name: "Airbnb", aliases: [], category: "Gastronomía, turismo y servicios" },
  { name: "Despegar", aliases: ["Despegar.com"], category: "Gastronomía, turismo y servicios" },
  { name: "Google Classroom", aliases: ["Classroom"], category: "Educación" },
  { name: "Moodle", aliases: [], category: "Educación" },
  { name: "Canvas LMS", aliases: ["Canvas"], category: "Educación" },
  { name: "GitHub", aliases: [], category: "Tecnología y desarrollo" },
  { name: "GitLab", aliases: [], category: "Tecnología y desarrollo" },
  { name: "Jira", aliases: ["Atlassian Jira"], category: "Tecnología y desarrollo" },
  { name: "Confluence", aliases: ["Atlassian Confluence"], category: "Tecnología y desarrollo" },
  { name: "Trello", aliases: [], category: "Tecnología y desarrollo" },
  { name: "Adobe Creative Cloud", aliases: ["Adobe CC"], category: "Diseño y comunicación" },
  { name: "Canva", aliases: [], category: "Diseño y comunicación" },
  { name: "AutoCAD", aliases: ["Autodesk AutoCAD"], category: "Diseño y comunicación" },
  { name: "Andreani", aliases: [], category: "Logística y envíos" },
  { name: "OCA", aliases: [], category: "Logística y envíos" },
  { name: "DHL", aliases: [], category: "Logística y envíos" },
  { name: "Google Maps", aliases: ["Maps"], category: "Logística y envíos" },
  { name: "OSDE", aliases: [], category: "Salud" },
  { name: "Swiss Medical", aliases: [], category: "Salud" },
  { name: "PAMI", aliases: [], category: "Salud" },
  { name: "Personal", aliases: ["Telecom Personal"], category: "Telecomunicaciones" },
  { name: "Movistar", aliases: ["Telefónica Movistar"], category: "Telecomunicaciones" },
  { name: "Claro", aliases: ["Claro Argentina"], category: "Telecomunicaciones" }
];

const locations = {
  "Argentina": {
    "Buenos Aires": ["La Plata", "General Pueyrredón", "Bahía Blanca", "Lomas de Zamora", "Quilmes", "Otro"], "Ciudad Autónoma de Buenos Aires": ["Comuna 1", "Comuna 2", "Comuna 3", "Comuna 4", "Comuna 5", "Comuna 6", "Comuna 7", "Comuna 8", "Comuna 9", "Comuna 10", "Comuna 11", "Comuna 12", "Comuna 13", "Comuna 14", "Comuna 15"], "Catamarca": ["Capital", "Andalgalá", "Belén", "Tinogasta", "Otro"], "Chaco": ["San Fernando", "Comandante Fernández", "General Güemes", "Otro"], "Chubut": ["Rawson", "Biedma", "Escalante", "Futaleufú", "Otro"], "Córdoba": ["Capital", "Colón", "Punilla", "Río Cuarto", "San Justo", "Otro"], "Corrientes": ["Capital", "Goya", "Mercedes", "Santo Tomé", "Otro"], "Entre Ríos": ["Paraná", "Concordia", "Gualeguaychú", "Uruguay", "Otro"], "Formosa": ["Formosa", "Pilcomayo", "Patiño", "Otro"], "Jujuy": ["Doctor Manuel Belgrano", "El Carmen", "Ledesma", "Otro"], "La Pampa": ["Capital", "Maracó", "Utracán", "Otro"], "La Rioja": ["Capital", "Chilecito", "Arauco", "Otro"], "Mendoza": ["Capital", "General Alvear", "Godoy Cruz", "Guaymallén", "Junín", "La Paz", "Las Heras", "Lavalle", "Luján de Cuyo", "Maipú", "Malargüe", "Rivadavia", "San Carlos", "San Martín", "San Rafael", "Santa Rosa", "Tunuyán", "Tupungato"], "Misiones": ["Capital", "Eldorado", "Iguazú", "Oberá", "Otro"], "Neuquén": ["Confluencia", "Lácar", "Los Lagos", "Zapala", "Otro"], "Río Negro": ["Bariloche", "General Roca", "Viedma", "Otro"], "Salta": ["Capital", "Orán", "General Güemes", "Cafayate", "Otro"], "San Juan": ["Capital", "Rawson", "Rivadavia", "Pocito", "Otro"], "San Luis": ["Juan Martín de Pueyrredón", "General Pedernera", "Junín", "Otro"], "Santa Cruz": ["Güer Aike", "Deseado", "Lago Argentino", "Otro"], "Santa Fe": ["La Capital", "Rosario", "General López", "Castellanos", "Otro"], "Santiago del Estero": ["Capital", "Banda", "Río Hondo", "Otro"], "Tierra del Fuego": ["Ushuaia", "Río Grande", "Tolhuin"], "Tucumán": ["Capital", "Yerba Buena", "Tafí Viejo", "Cruz Alta", "Otro"]
  },
  "Bolivia": {"Chuquisaca":["Sucre","Otro"],"La Paz":["La Paz","El Alto","Otro"],"Cochabamba":["Cochabamba","Otro"],"Oruro":["Oruro","Otro"],"Potosí":["Potosí","Otro"],"Tarija":["Tarija","Otro"],"Santa Cruz":["Santa Cruz de la Sierra","Otro"],"Beni":["Trinidad","Otro"],"Pando":["Cobija","Otro"]},
  "Brasil": {"Bahia":["Salvador","Otro"],"Distrito Federal":["Brasília","Otro"],"Minas Gerais":["Belo Horizonte","Otro"],"Paraná":["Curitiba","Otro"],"Rio de Janeiro":["Rio de Janeiro","Otro"],"Rio Grande do Sul":["Porto Alegre","Otro"],"Santa Catarina":["Florianópolis","Otro"],"São Paulo":["São Paulo","Campinas","Otro"]},
  "Chile": {"Antofagasta":["Antofagasta","Calama","Otro"],"Araucanía":["Temuco","Otro"],"Biobío":["Concepción","Otro"],"Coquimbo":["La Serena","Otro"],"Los Lagos":["Puerto Montt","Otro"],"Maule":["Talca","Otro"],"Metropolitana de Santiago":["Santiago","Puente Alto","Otro"],"Valparaíso":["Valparaíso","Viña del Mar","Otro"]},
  "Paraguay": {"Alto Paraná":["Ciudad del Este","Otro"],"Asunción":["Asunción"],"Central":["San Lorenzo","Luque","Otro"],"Cordillera":["Caacupé","Otro"],"Itapúa":["Encarnación","Otro"]},
  "Uruguay": {"Canelones":["Canelones","Ciudad de la Costa","Otro"],"Colonia":["Colonia del Sacramento","Otro"],"Maldonado":["Maldonado","Punta del Este","Otro"],"Montevideo":["Montevideo"],"Paysandú":["Paysandú","Otro"],"Salto":["Salto","Otro"]},
  "Otro": {"Otra región":["Otra localidad"]}
};

function fillSelect(select, values, placeholder) {
  select.replaceChildren(new Option(placeholder, "", true, true));
  select.options[0].disabled = true;
  values.forEach((value) => select.add(new Option(value, value)));
  select.disabled = false;
}

sectors.forEach((sector) => sectorSelect.add(new Option(sector, sector)));
Object.keys(locations).forEach((country) => countrySelect.add(new Option(country, country)));

countrySelect.addEventListener("change", () => {
  fillSelect(provinceSelect, Object.keys(locations[countrySelect.value]), "Pulse para seleccionar");
  departmentSelect.replaceChildren(new Option("Primero seleccione una provincia", ""));
  departmentSelect.disabled = true;
});

provinceSelect.addEventListener("change", () => fillSelect(departmentSelect, locations[countrySelect.value][provinceSelect.value], "Pulse para seleccionar"));

sectorSelect.addEventListener("change", () => {
  const isOther = sectorSelect.value === "Otro";
  document.querySelector("#other-sector-wrap").classList.toggle("hidden", !isOther);
  document.querySelector("#other-sector").required = isOther;
});

function normalizeName(value) {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

const selectedBrands = new Set();

function renderBrandCatalog(query = "") {
  const normalizedQuery = normalizeName(query);
  const matches = brandCatalog.filter((brand) => [brand.name, ...brand.aliases, brand.category].some((value) => normalizeName(value).includes(normalizedQuery)));
  suggestedSystems.replaceChildren();
  matches.forEach((brand) => {
    const label = document.createElement("label");
    label.className = "option-card";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = brand.name;
    input.className = "system-option";
    input.checked = selectedBrands.has(brand.name);
    input.addEventListener("change", () => {
      if (input.checked) {
        selectedBrands.add(brand.name);
        const duplicateIndex = customSystems.findIndex((item) => normalizeName(item) === normalizeName(brand.name));
        if (duplicateIndex >= 0) customSystems.splice(duplicateIndex, 1);
      } else {
        selectedBrands.delete(brand.name);
      }
      renderSelectedSystems();
    });
    const text = document.createElement("span");
    text.innerHTML = `<strong>${brand.name}</strong><small>${brand.category}</small>`;
    label.append(input, text);
    suggestedSystems.appendChild(label);
  });
  if (!matches.length) suggestedSystems.textContent = "No hay coincidencias en el catálogo. Puede agregar el nombre en el campo inferior.";
}

document.querySelector("#system-search").addEventListener("input", (event) => renderBrandCatalog(event.target.value));
const brandDatalist = document.querySelector("#brand-suggestions");
brandCatalog.forEach((brand) => {
  const option = document.createElement("option");
  option.value = brand.name;
  option.label = brand.aliases.length ? `También: ${brand.aliases.join(", ")}` : brand.category;
  brandDatalist.appendChild(option);
});
renderBrandCatalog();

function renumberParticipants() {
  [...participantsContainer.children].forEach((card, index) => {
    card.querySelector(".participant-index").textContent = index + 1;
    card.querySelector(".participant-remove").hidden = participantsContainer.children.length === 1;
  });
}

function addParticipant(values = {}) {
  const fragment = participantTemplate.content.cloneNode(true);
  const card = fragment.querySelector(".participant-card");
  Object.entries(values).forEach(([key, value]) => {
    const field = card.querySelector(`[data-field="${key}"]`);
    if (field) field.value = value;
  });
  card.querySelector('[data-field="email"]').addEventListener("input", () => refreshEmailOriginStatuses());
  card.querySelector(".participant-remove").addEventListener("click", () => { card.remove(); renumberParticipants(); refreshEmailOriginStatuses(); });
  participantsContainer.appendChild(fragment);
  renumberParticipants();
  refreshEmailOriginStatuses();
}

document.querySelector("#add-participant").addEventListener("click", () => addParticipant());
addParticipant();

function renumberDomains() {
  [...organizationDomainsContainer.children].forEach((entry) => {
    entry.querySelector(".domain-remove").hidden = organizationDomainsContainer.children.length === 1;
  });
}

function addDomain(value = "") {
  const fragment = domainTemplate.content.cloneNode(true);
  const entry = fragment.querySelector(".domain-entry");
  entry.querySelector('[data-field="domain"]').value = value;
  entry.querySelector('[data-field="domain"]').addEventListener("input", () => {
    updateRecipientGuidance();
    refreshEmailOriginStatuses();
  });
  entry.querySelector(".domain-remove").addEventListener("click", () => {
    entry.remove();
    renumberDomains();
    updateRecipientGuidance();
    refreshEmailOriginStatuses();
  });
  organizationDomainsContainer.appendChild(fragment);
  renumberDomains();
  updateRecipientGuidance();
  refreshEmailOriginStatuses();
}

function renumberSharedMailboxes() {
  [...sharedMailboxesContainer.children].forEach((card, index) => {
    card.querySelector(".shared-mailbox-index").textContent = index + 1;
    card.querySelector(".shared-mailbox-remove").hidden = sharedMailboxesContainer.children.length === 1;
  });
}

function addSharedMailbox(values = {}) {
  const fragment = sharedMailboxTemplate.content.cloneNode(true);
  const card = fragment.querySelector(".shared-mailbox-card");
  Object.entries(values).forEach(([key, value]) => {
    const field = card.querySelector(`[data-field="${key}"]`);
    if (field) field.value = value;
  });
  card.querySelector('[data-field="email"]').addEventListener("input", () => refreshEmailOriginStatuses());
  card.querySelector('[data-field="usage_scope"]').addEventListener("change", () => syncSharedMailboxScope(card));
  card.querySelector(".shared-mailbox-remove").addEventListener("click", () => { card.remove(); renumberSharedMailboxes(); refreshEmailOriginStatuses(); });
  sharedMailboxesContainer.appendChild(fragment);
  renumberSharedMailboxes();
  syncSharedMailboxScope(card);
  refreshEmailOriginStatuses();
}

function selectedValue(name) {
  return document.querySelector(`[name="${name}"]:checked`)?.value || "";
}

function setInputsEnabled(container, enabled) {
  container.querySelectorAll("input, select, textarea").forEach((field) => { field.disabled = !enabled; });
}

function emailDomain(email) {
  const normalized = String(email || "").trim().toLowerCase();
  const separator = normalized.lastIndexOf("@");
  return separator > 0 ? normalized.slice(separator + 1) : "";
}

function usesCorporateDomain(email, domains = organizationDomains()) {
  const domain = emailDomain(email);
  return Boolean(domain) && domains.some((authorizedDomain) => domain === authorizedDomain || domain.endsWith(`.${authorizedDomain}`));
}

function syncSharedMailboxScope(card) {
  const scope = card.querySelector('[data-field="usage_scope"]').value;
  const areaInput = card.querySelector('[data-field="area"]');
  const areaLabel = card.querySelector(".shared-area-field");
  if (scope === "organization") {
    if (!areaInput.readOnly && areaInput.value.trim()) areaInput.dataset.previousArea = areaInput.value;
    areaInput.value = "Toda la organización";
    areaInput.readOnly = true;
    areaLabel.classList.add("hidden");
    return;
  }
  if (areaInput.readOnly) areaInput.value = areaInput.dataset.previousArea || "";
  areaInput.readOnly = false;
  areaInput.required = true;
  areaInput.placeholder = scope === "multiple_areas" ? "Ej.: Administración, Ventas y Gerencia" : "Ej.: Administración y finanzas";
  areaLabel.classList.remove("hidden");
}

function updateRecipientGuidance() {
  const setupType = selectedValue("email_setup_type");
  const guidance = document.querySelector("#recipient-origin-guidance");
  const domains = organizationDomains();
  if (setupType === "corporate_domain") {
    guidance.textContent = domains.length
      ? `Todas las direcciones deberán pertenecer a ${domains.map((domain) => `@${domain}`).join(", ")}.`
      : "Declare al menos un dominio propio para poder verificar las direcciones.";
  } else if (setupType === "external_service") {
    guidance.textContent = "Las direcciones podrán pertenecer a Gmail, Outlook u otro servicio externo.";
  } else if (setupType === "mixed") {
    guidance.textContent = domains.length
      ? `Deberá incluir al menos una dirección de ${domains.map((domain) => `@${domain}`).join(", ")} y una de un servicio externo.`
      : "Declare el dominio propio; luego deberá incluir también al menos una dirección externa.";
  } else {
    guidance.textContent = "";
  }
}

function refreshEmailOriginStatuses() {
  const setupType = selectedValue("email_setup_type");
  const domains = organizationDomains();
  document.querySelectorAll("[data-origin-status]").forEach((status) => {
    const email = status.parentElement.querySelector('[data-field="email"]').value.trim();
    const domain = emailDomain(email);
    status.removeAttribute("data-origin");
    if (!domain) {
      status.textContent = "El origen se identificará al completar la dirección.";
      return;
    }
    if (setupType === "external_service") {
      status.dataset.origin = "external";
      status.textContent = "Servicio externo";
      return;
    }
    if (usesCorporateDomain(email, domains)) {
      status.dataset.origin = "corporate";
      status.textContent = `Dominio propio (@${domain})`;
      return;
    }
    status.dataset.origin = setupType === "corporate_domain" ? "invalid" : "external";
    status.textContent = setupType === "corporate_domain" ? "No coincide con los dominios autorizados" : "Servicio externo";
  });
}

function updateCombinationSummary() {
  const setupType = selectedValue("email_setup_type");
  const recipientMode = selectedValue("recipient_mode");
  const summary = document.querySelector("#recipient-combination-summary");
  const ready = Boolean(setupType && recipientMode);
  summary.classList.toggle("hidden", !ready);
  if (!ready) {
    summary.textContent = "";
    return;
  }
  summary.innerHTML = `<strong>Configuración elegida:</strong> se cargarán ${recipientModeLabels[recipientMode]} de ${emailSetupLabels[setupType]}.`;
}

function syncParticipantSource() {
  const individualVisible = ["individual", "mixed"].includes(selectedValue("recipient_mode"));
  const source = selectedValue("participant_source") || "manual";
  const isSpreadsheet = source === "xlsx";
  document.querySelector("#manual-panel").classList.toggle("hidden", !individualVisible || isSpreadsheet);
  document.querySelector("#csv-panel").classList.toggle("hidden", !individualVisible || !isSpreadsheet);
  participantsContainer.querySelectorAll("input").forEach((input) => { input.disabled = !individualVisible || isSpreadsheet; });
  document.querySelector("#xlsx-file").disabled = !individualVisible || !isSpreadsheet;
}

function syncRecipientPanels() {
  const configured = Boolean(selectedValue("email_setup_type"));
  const mode = selectedValue("recipient_mode");
  const individualVisible = configured && ["individual", "mixed"].includes(mode);
  const sharedVisible = configured && ["shared", "mixed"].includes(mode);
  const individualPanel = document.querySelector("#individual-recipients-panel");
  const sharedPanel = document.querySelector("#shared-mailboxes-panel");

  individualPanel.classList.toggle("hidden", !individualVisible);
  sharedPanel.classList.toggle("hidden", !sharedVisible);
  document.querySelectorAll('[name="participant_source"]').forEach((radio) => { radio.disabled = !individualVisible; });
  setInputsEnabled(sharedPanel, sharedVisible);
  sharedPanel.querySelectorAll(".shared-mailbox-card").forEach(syncSharedMailboxScope);
  syncParticipantSource();
  updateCombinationSummary();
  refreshEmailOriginStatuses();
}

function syncEmailSetup() {
  const setupType = selectedValue("email_setup_type");
  const configured = Boolean(setupType);
  const domainsVisible = ["corporate_domain", "mixed"].includes(setupType);
  const domainsPanel = document.querySelector("#domains-panel");
  const recipientPanel = document.querySelector("#recipient-mode-panel");

  domainsPanel.classList.toggle("hidden", !domainsVisible);
  setInputsEnabled(domainsPanel, domainsVisible);
  document.querySelector("#recipient-mode-placeholder").classList.toggle("hidden", configured);
  recipientPanel.classList.toggle("hidden", !configured);
  recipientPanel.querySelectorAll('[name="recipient_mode"]').forEach((radio) => { radio.disabled = !configured; });
  updateRecipientGuidance();
  syncRecipientPanels();
}

document.querySelector("#add-domain").addEventListener("click", () => addDomain());
document.querySelector("#add-shared-mailbox").addEventListener("click", () => addSharedMailbox());
document.querySelectorAll('[name="email_setup_type"]').forEach((radio) => radio.addEventListener("change", syncEmailSetup));
document.querySelectorAll('[name="recipient_mode"]').forEach((radio) => radio.addEventListener("change", syncRecipientPanels));
addDomain();
addSharedMailbox();
syncEmailSetup();

const customSystems = [];
document.querySelector("#add-system").addEventListener("click", () => {
  const input = document.querySelector("#custom-system-name");
  const typedValue = input.value.trim();
  const recognized = brandCatalog.find((brand) => [brand.name, ...brand.aliases].some((value) => normalizeName(value) === normalizeName(typedValue)));
  const value = recognized ? recognized.name : typedValue;
  const alreadySelected = selectedBrands.has(value) || customSystems.some((item) => normalizeName(item) === normalizeName(value));
  if (!value) return;
  if (alreadySelected) {
    document.querySelector("#systems-error").textContent = `${value} ya se encuentra seleccionado.`;
    return;
  }
  document.querySelector("#systems-error").textContent = "";
  if (recognized) {
    selectedBrands.add(recognized.name);
    renderBrandCatalog(document.querySelector("#system-search").value);
  } else {
    customSystems.push(value);
  }
  input.value = "";
  renderSelectedSystems();
});

function renderSelectedSystems() {
  const container = document.querySelector("#selected-systems");
  const entries = [...selectedBrands, ...customSystems];
  document.querySelector("#selection-count").textContent = `(${entries.length})`;
  container.replaceChildren();
  if (!entries.length) {
    const empty = document.createElement("span");
    empty.className = "empty-selection";
    empty.textContent = "Aún no se seleccionaron elementos.";
    container.appendChild(empty);
    return;
  }
  entries.forEach((name) => {
    const tag = document.createElement("span");
    tag.className = "system-tag";
    tag.append(document.createTextNode(name));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.textContent = "Quitar";
    remove.setAttribute("aria-label", `Quitar ${name}`);
    remove.addEventListener("click", () => {
      selectedBrands.delete(name);
      const customIndex = customSystems.findIndex((item) => normalizeName(item) === normalizeName(name));
      if (customIndex >= 0) customSystems.splice(customIndex, 1);
      renderBrandCatalog(document.querySelector("#system-search").value);
      renderSelectedSystems();
    });
    tag.appendChild(remove);
    container.appendChild(tag);
  });
}
renderSelectedSystems();

document.querySelectorAll('[name="participant_source"]').forEach((radio) => radio.addEventListener("change", () => {
  if (!radio.checked) return;
  syncParticipantSource();
}));

document.querySelector("#xlsx-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  const summary = document.querySelector("#csv-summary");
  importedParticipants = [];
  if (!file) { summary.textContent = ""; return; }
  summary.textContent = "Verificando la plantilla…";
  try {
    const response = await fetch("/intake/participants/parse", { method: "POST", headers: { "Content-Type": file.type || "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }, body: file });
    const result = await response.json();
    if (!response.ok || !result.accepted) throw new Error(result.detail || result.message || "No se pudo leer la plantilla.");
    importedParticipants = result.participants;
    summary.style.color = "#087f5b";
    summary.textContent = `${result.count} persona(s) verificadas y listas para incorporar.`;
  } catch (error) {
    summary.style.color = "#b42318";
    summary.textContent = error.message;
  }
});

function manualParticipants() {
  return [...participantsContainer.querySelectorAll(".participant-card")].map((card) => ({
    first_name: card.querySelector('[data-field="first_name"]').value.trim(),
    last_name: card.querySelector('[data-field="last_name"]').value.trim(),
    email: card.querySelector('[data-field="email"]').value.trim(),
    area: card.querySelector('[data-field="area"]').value.trim(),
    role: card.querySelector('[data-field="role"]').value.trim(),
    age: Number(card.querySelector('[data-field="age"]').value),
    location: card.querySelector('[data-field="location"]').value.trim() || null
  }));
}

function organizationDomains() {
  return [...organizationDomainsContainer.querySelectorAll('[data-field="domain"]')]
    .map((field) => field.value.trim().toLowerCase().replace(/^@/, ""))
    .filter(Boolean);
}

function sharedMailboxes() {
  return [...sharedMailboxesContainer.querySelectorAll(".shared-mailbox-card")].map((card) => ({
    label: card.querySelector('[data-field="label"]').value.trim(),
    email: card.querySelector('[data-field="email"]').value.trim(),
    usage_scope: card.querySelector('[data-field="usage_scope"]').value,
    area: card.querySelector('[data-field="area"]').value.trim(),
    estimated_users: Number(card.querySelector('[data-field="estimated_users"]').value),
    location: card.querySelector('[data-field="location"]').value.trim() || null
  }));
}

function buildValidatedPayload() {
  statusBox.textContent = "";
  document.querySelector("#systems-error").textContent = "";
  document.querySelector("#participants-error").textContent = "";
  if (!form.reportValidity()) return null;
  if (!detailedInformationOpened) {
    statusBox.textContent = "Debe abrir el Documento Informativo Previo antes de revisar la autorización.";
    statusBox.style.color = "#b42318";
    document.querySelector("#detailed-information-link").focus();
    return null;
  }
  const data = new FormData(form);
  const selectedSystems = [...selectedBrands];
  const allSystems = [...new Set([...selectedSystems, ...customSystems])];
  if (!allSystems.length) { document.querySelector("#systems-error").textContent = "Debe declarar al menos una marca, aplicación o sistema utilizado por la organización."; return null; }
  const emailSetupType = selectedValue("email_setup_type");
  const recipientMode = selectedValue("recipient_mode");
  const usesIndividuals = ["individual", "mixed"].includes(recipientMode);
  const usesSharedMailboxes = ["shared", "mixed"].includes(recipientMode);
  const participantSource = usesIndividuals ? selectedValue("participant_source") : "manual";
  const participants = usesIndividuals ? (participantSource === "xlsx" ? importedParticipants : manualParticipants()) : [];
  const mailboxes = usesSharedMailboxes ? sharedMailboxes() : [];
  if (usesIndividuals && !participants.length) { document.querySelector("#participants-error").textContent = "Debe incorporar y validar al menos una persona antes de continuar."; return null; }
  if (usesSharedMailboxes && !mailboxes.length) { document.querySelector("#participants-error").textContent = "Debe incorporar al menos una casilla compartida antes de continuar."; return null; }
  const participantEmails = participants.map((participant) => participant.email.trim().toLowerCase());
  if (participantEmails.length !== new Set(participantEmails).size) { document.querySelector("#participants-error").textContent = "La nómina contiene correos institucionales duplicados."; return null; }
  const mailboxEmails = mailboxes.map((mailbox) => mailbox.email.trim().toLowerCase());
  if (mailboxEmails.length !== new Set(mailboxEmails).size) { document.querySelector("#participants-error").textContent = "La lista contiene casillas compartidas duplicadas."; return null; }
  if (participantEmails.some((email) => mailboxEmails.includes(email))) { document.querySelector("#participants-error").textContent = "Un correo no puede declararse como cuenta individual y casilla compartida al mismo tiempo."; return null; }
  const domains = ["corporate_domain", "mixed"].includes(emailSetupType) ? organizationDomains() : [];
  const domainInputsToValidate = ["corporate_domain", "mixed"].includes(emailSetupType)
    ? organizationDomainsContainer.querySelectorAll('[data-field="domain"]')
    : [];
  for (const domainInput of domainInputsToValidate) {
    const domainValue = domainInput.value.trim().replace(/^@/, "");
    if (!domainValue || /^(?=.{3,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$/.test(domainValue)) continue;
    domainInput.setCustomValidity("Ingrese un dominio válido, por ejemplo: empresa.com.ar");
    domainInput.reportValidity();
    domainInput.setCustomValidity("");
    return null;
  }
  const recipientEmails = [...participantEmails, ...mailboxEmails];
  const corporateFlags = recipientEmails.map((email) => usesCorporateDomain(email, domains));
  if (emailSetupType === "corporate_domain" && corporateFlags.some((matches) => !matches)) {
    document.querySelector("#participants-error").textContent = "Todas las direcciones deben pertenecer a uno de los dominios propios autorizados.";
    return null;
  }
  if (emailSetupType === "mixed" && (!corporateFlags.some(Boolean) || !corporateFlags.some((matches) => !matches))) {
    document.querySelector("#participants-error").textContent = "Al seleccionar ambos orígenes, debe incluir al menos una dirección de dominio propio y una de un servicio externo.";
    return null;
  }
  const selectedSector = sectorSelect.value === "Otro" ? document.querySelector("#other-sector").value.trim() : sectorSelect.value;
  const allowedStartDate = String(data.get("allowed_start_date") || "");
  const allowedEndDate = String(data.get("allowed_end_date") || "");
  if (allowedStartDate < todayIso) {
    startDateInput.setCustomValidity("La fecha de inicio no puede ser anterior a la fecha actual.");
    startDateInput.reportValidity();
    startDateInput.setCustomValidity("");
    return null;
  }
  if (allowedEndDate < allowedStartDate) {
    endDateInput.setCustomValidity("La fecha de finalización no puede ser anterior a la fecha de inicio.");
    endDateInput.reportValidity();
    endDateInput.setCustomValidity("");
    return null;
  }
  return {
    organization_name: String(data.get("organization_name") || "").trim(), organization_sector: selectedSector,
    organization_domain: domains[0] || null, organization_domains: domains, email_setup_type: emailSetupType, recipient_mode: recipientMode,
    organization_country: countrySelect.value,
    organization_province: provinceSelect.value, organization_department: departmentSelect.value,
    contact_name: String(data.get("contact_name") || "").trim(), contact_role: String(data.get("contact_role") || "").trim(),
    contact_email: String(data.get("contact_email") || "").trim(), contact_phone: String(data.get("contact_phone") || "").trim() || null,
    participant_source: participantSource, participants, shared_mailboxes: mailboxes, allowed_start_date: allowedStartDate, allowed_end_date: allowedEndDate,
    campaign_goal: String(data.get("campaign_goal") || "").trim() || null,
    campaign_difficulty: "media", authorization_confirmed: data.get("authorization_confirmed") === "on",
    detailed_information_opened: detailedInformationOpened,
    information_acknowledged: data.get("authorization_confirmed") === "on",
    systems: allSystems.map((name) => ({ name, sector: selectedSector, declared_usage: "Herramienta declarada como utilizada habitualmente por la organización.", visibility: "commercial_internal_use" }))
  };
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[character]));
}

function recipientOriginBreakdown(payload) {
  const domains = payload.organization_domains;
  const countOrigins = (items) => {
    const corporate = payload.email_setup_type === "external_service" ? 0 : items.filter((item) => usesCorporateDomain(item.email, domains)).length;
    return { corporate, external: items.length - corporate };
  };
  const personal = countOrigins(payload.participants);
  const shared = countOrigins(payload.shared_mailboxes);
  const parts = [];
  if (payload.participants.length) parts.push(`Personales: ${personal.corporate} de dominio propio y ${personal.external} externas`);
  if (payload.shared_mailboxes.length) parts.push(`Compartidas: ${shared.corporate} de dominio propio y ${shared.external} externas`);
  return parts.join(". ");
}

function renderAuthorizationDocument(payload) {
  const participantRows = payload.participants.map((participant) => `<tr><td>${escapeHtml(`${participant.first_name} ${participant.last_name}`)}</td><td>${escapeHtml(participant.email)}</td><td>${escapeHtml(participant.area)}</td><td>${escapeHtml(participant.role)}</td><td>${escapeHtml(participant.age)}</td><td>${escapeHtml(participant.location || "-")}</td></tr>`).join("");
  const usageScopeLabels = { single_area: "Un equipo o sector", multiple_areas: "Varios sectores", organization: "Toda la organización" };
  const mailboxRows = payload.shared_mailboxes.map((mailbox) => `<tr><td>${escapeHtml(mailbox.label)}</td><td>${escapeHtml(mailbox.email)}</td><td>${escapeHtml(usageScopeLabels[mailbox.usage_scope])}</td><td>${escapeHtml(mailbox.area)}</td><td>${escapeHtml(mailbox.estimated_users)}</td><td>${escapeHtml(mailbox.location || "-")}</td></tr>`).join("");
  const systems = payload.systems.map((system) => escapeHtml(system.name)).join(", ");
  const setupLabels = { corporate_domain: "Dominio propio", external_service: "Gmail, Outlook u otro servicio", mixed: "Dominio propio y cuentas externas" };
  const recipientLabels = { individual: "Cuentas personales", shared: "Cuentas compartidas", mixed: "Cuentas personales y compartidas" };
  const domains = payload.organization_domains.length ? payload.organization_domains.map((domain) => `@${escapeHtml(domain)}`).join(", ") : "No utiliza dominio propio";
  const originBreakdown = recipientOriginBreakdown(payload);
  const participantSection = payload.participants.length ? `<h3>VI. Personas incluidas (${payload.participants.length})</h3><table><thead><tr><th>Nombre</th><th>Correo</th><th>Área</th><th>Rol</th><th>Edad</th><th>Sede</th></tr></thead><tbody>${participantRows}</tbody></table>` : "";
  const mailboxSection = payload.shared_mailboxes.length ? `<h3>${payload.participants.length ? "VII" : "VI"}. Cuentas compartidas (${payload.shared_mailboxes.length})</h3><p>Las interacciones se medirán por dirección. No será posible atribuirlas a una persona concreta.</p><table><thead><tr><th>Nombre o función</th><th>Correo</th><th>Alcance</th><th>Sector/es</th><th>Usuarios estimados</th><th>Sede</th></tr></thead><tbody>${mailboxRows}</tbody></table>` : "";
  const declarationNumber = payload.participants.length && payload.shared_mailboxes.length ? "VIII" : "VII";
  document.querySelector("#authorization-document").innerHTML = `
    <p class="document-code">Documento previo a la firma - ${new Date().toLocaleDateString("es-AR")}</p>
    <h2>Autorización institucional para simulación controlada de phishing</h2>
    <p>Quien suscribe, <strong>${escapeHtml(payload.contact_name)}</strong>, en carácter de <strong>${escapeHtml(payload.contact_role)}</strong>, declara actuar con facultades suficientes en nombre de <strong>${escapeHtml(payload.organization_name)}</strong> y solicita la preparación de una simulación controlada de phishing bajo las condiciones consignadas en el Documento Informativo Previo.</p>
    <h3>I. Organización</h3>
    <table><tr><th>Denominación</th><td>${escapeHtml(payload.organization_name)}</td></tr><tr><th>Rubro</th><td>${escapeHtml(payload.organization_sector)}</td></tr><tr><th>Origen de las direcciones</th><td>${escapeHtml(setupLabels[payload.email_setup_type])}</td></tr><tr><th>Dominios propios</th><td>${domains}</td></tr><tr><th>Forma de uso</th><td>${escapeHtml(recipientLabels[payload.recipient_mode])}</td></tr><tr><th>Desglose</th><td>${escapeHtml(originBreakdown)}</td></tr><tr><th>Ubicación</th><td>${escapeHtml(`${payload.organization_department}, ${payload.organization_province}, ${payload.organization_country}`)}</td></tr></table>
    <h3>II. Autoridad firmante</h3>
    <table><tr><th>Nombre y apellido</th><td>${escapeHtml(payload.contact_name)}</td></tr><tr><th>Cargo o función</th><td>${escapeHtml(payload.contact_role)}</td></tr><tr><th>Correo institucional</th><td>${escapeHtml(payload.contact_email)}</td></tr><tr><th>Teléfono</th><td>${escapeHtml(payload.contact_phone || "No informado")}</td></tr></table>
    <h3>III. Período autorizado</h3><table><tr><th>Primer horario permitido de envío</th><td>${formatDate(payload.allowed_start_date)} a las 07:00 (Argentina)</td></tr><tr><th>Último horario permitido de envío</th><td>${formatDate(payload.allowed_end_date)} a las 23:00 (Argentina)</td></tr><tr><th>Cierre de resultados</th><td>72 horas después del último correo enviado; tracking de aperturas y clics activo las 24 horas durante ese período.</td></tr></table>
    <h3>IV. Alcance declarado</h3><p><strong>Marcas, aplicaciones y sistemas:</strong> ${systems}</p><p><strong>Finalidad específica:</strong> ${escapeHtml(payload.campaign_goal || "No se indicó una finalidad adicional.")}</p>
    <h3>V. Alcance de correo autorizado</h3><p>Se autoriza la evaluación de ${escapeHtml(recipientLabels[payload.recipient_mode].toLowerCase())}. Las casillas compartidas, cuando existan, se informarán con métricas agregadas por dirección y sin atribución individual.</p>
    ${participantSection}${mailboxSection}
    <h3>${declarationNumber}. Declaración</h3><p>La autoridad firmante declara haber abierto, leído y comprendido el Documento Informativo Previo; que los datos consignados son completos y correctos; que cuenta con facultades para proporcionar los destinatarios incluidos; y que presta su consentimiento libre, previo, expreso e informado para realizar la actividad exclusivamente dentro del período indicado.</p>
    <p><strong>No podrán efectuarse envíos antes de las 07:00 de la fecha de inicio ni después de las 23:00 de la fecha de finalización autorizadas, horario de Argentina. Las aperturas y los clics podrán registrarse las 24 horas hasta el cierre de resultados, 72 horas después del último correo.</strong></p>`;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  pendingPayload = buildValidatedPayload();
  if (!pendingPayload) return;
  renderAuthorizationDocument(pendingPayload);
  form.classList.add("hidden");
  document.querySelector("#review-screen").classList.remove("hidden");
  document.querySelector("#final-signature-confirmation").checked = false;
  document.querySelector("#final-submit").disabled = true;
  window.scrollTo({ top: 0, behavior: "smooth" });
});

document.querySelector("#edit-authorization").addEventListener("click", () => {
  document.querySelector("#review-screen").classList.add("hidden");
  form.classList.remove("hidden");
  pendingPayload = null;
  window.scrollTo({ top: 0, behavior: "smooth" });
});

document.querySelector("#final-signature-confirmation").addEventListener("change", (event) => {
  document.querySelector("#final-submit").disabled = !event.target.checked;
});

document.querySelector("#final-submit").addEventListener("click", async () => {
  if (!pendingPayload || !document.querySelector("#final-signature-confirmation").checked) return;
  const button = document.querySelector("#final-submit");
  const finalStatus = document.querySelector("#final-status");
  button.disabled = true; button.textContent = "Registrando autorización…"; finalStatus.textContent = "";
  try {
    const response = await fetch("/intake/submissions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pendingPayload) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "No se pudo enviar la autorización.");
    sessionStorage.setItem("hooklight_receipt_pdf", result.receipt_pdf_base64);
    sessionStorage.setItem("hooklight_receipt_metadata", JSON.stringify({ submissionId: result.submission_id, organizationName: pendingPayload.organization_name, authorityName: pendingPayload.contact_name }));
    window.location.href = "intake-complete.html";
  } catch (error) { finalStatus.textContent = error.message; finalStatus.style.color = "#b42318"; button.disabled = false; button.textContent = "Firmar y enviar definitivamente"; }
});
