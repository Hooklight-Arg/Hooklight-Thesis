const form = document.querySelector("#intake-form");
const partnerConsentToken = new URLSearchParams(location.hash.slice(1)).get('partner');
const renewalToken = new URLSearchParams(location.hash.slice(1)).get('renewal');
const draftResumeCode = new URLSearchParams(location.hash.slice(1)).get('draft');
// Invitación de empresa (B2): enlace de un solo uso que manda un partner o Hooklight.
// Se conserva en la pestaña para que recargar no pierda el vínculo con quien invitó.
let invitationToken = (() => {
  const fromHash = new URLSearchParams(location.hash.slice(1)).get('invite');
  const valid = value => typeof value === 'string' && /^[A-Za-z0-9_-]{43}$/.test(value);
  try {
    if (valid(fromHash)) { sessionStorage.setItem('hooklight_intake_invitation', fromHash); return fromHash; }
    const kept = sessionStorage.getItem('hooklight_intake_invitation');
    return valid(kept) ? kept : null;
  } catch (_) { return valid(fromHash) ? fromHash : null; }
})();
let invitationAccepted = false;
const DRAFT_REFERENCE_KEY = 'hooklight_intake_draft_reference_v1';
const initialDraftReference = renewalToken ? null : readDraftReference();
function readDraftReference() {
  try {
    const raw = localStorage.getItem(DRAFT_REFERENCE_KEY);
    if (!raw) return null;
    const reference = JSON.parse(raw);
    if (!reference || typeof reference.token !== 'string' || !/^[a-f0-9]{32}\.[A-Za-z0-9_-]{43}$/.test(reference.token)
        || reference.draft_id !== reference.token.slice(0,32) || typeof reference.saved_at !== 'string'
        || !Number.isFinite(Date.parse(reference.saved_at))) {
      localStorage.removeItem(DRAFT_REFERENCE_KEY); return null;
    }
    return {draft_id:reference.draft_id,token:reference.token,saved_at:reference.saved_at};
  } catch (_) {
    try { localStorage.removeItem(DRAFT_REFERENCE_KEY); } catch (_) {}
    return null;
  }
}
function rememberDraftReference(token, result) {
  try {
    if (!/^[a-f0-9]{32}\.[A-Za-z0-9_-]{43}$/.test(token || '') || !Number.isFinite(Date.parse(result.updated_at))) return;
    // Persist only the signed capability and date, never form/employee data.
    localStorage.setItem(DRAFT_REFERENCE_KEY,JSON.stringify({draft_id:token.slice(0,32),token,saved_at:result.updated_at}));
  } catch (_) { /* Link/code works without browser storage. */ }
}
function forgetDraftReference(token) {
  try {
    const current = readDraftReference();
    if (!token || !current || current.token === token) localStorage.removeItem(DRAFT_REFERENCE_KEY);
  } catch (_) { /* Browser storage can be unavailable. */ }
}
let renewalController = null;
if (renewalToken) form.classList.add('hidden');
const statusBox = document.querySelector("#status");
const logoInput = document.querySelector('#organization-logo');
let organizationLogo = null, logoReading = false, logoTicket = 0;
function clearOrganizationLogo() {
  logoTicket++; organizationLogo = null; logoReading = false;
  logoInput.value = ''; logoInput.setCustomValidity('');
  document.querySelector('#organization-logo-preview').hidden = true;
  document.querySelector('#organization-logo-preview').removeAttribute('src');
  document.querySelector('[data-logo-placeholder]').hidden = false;
  document.querySelector('#remove-organization-logo').hidden = true;
  document.querySelector('#organization-logo-status').textContent = '';
}
document.querySelector('#remove-organization-logo').onclick = clearOrganizationLogo;
logoInput.addEventListener('change', async () => {
  const file = logoInput.files[0], ticket = ++logoTicket;
  organizationLogo = null; logoInput.setCustomValidity('');
  document.querySelector('#organization-logo-preview').hidden = true;
  document.querySelector('[data-logo-placeholder]').hidden = false;
  if (!file) { clearOrganizationLogo(); return; }
  logoReading = true;
  document.querySelector('#remove-organization-logo').hidden = false;
  document.querySelector('#organization-logo-status').textContent = 'Leyendo logo…';
  try {
    if (!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size > 2 * 1024 * 1024 || !file.size) throw new Error('Elegí un PNG, JPG o WebP de hasta 2 MB.');
    const data = await new Promise((resolve,reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result); reader.onerror = () => reject(new Error('No se pudo leer el logo.')); reader.readAsDataURL(file); });
    const image = new Image();
    await new Promise((resolve,reject) => { image.onload=resolve; image.onerror=()=>reject(new Error('El archivo no contiene una imagen válida.')); image.src=data; });
    if (image.naturalWidth > 4096 || image.naturalHeight > 4096 || image.naturalWidth * image.naturalHeight > 4000000) throw new Error('El logo debe tener hasta 4 millones de píxeles y 4096 píxeles por lado.');
    if (ticket !== logoTicket) return;
    const scale=Math.min(1,128/image.naturalWidth,128/image.naturalHeight),canvas=document.createElement('canvas');
    canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
    canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
    organizationLogo = canvas.toDataURL('image/png');
    const preview = document.querySelector('#organization-logo-preview'); preview.src=organizationLogo; preview.hidden=false;
    document.querySelector('[data-logo-placeholder]').hidden=true;
    document.querySelector('#organization-logo-status').textContent='Logo listo.';
  } catch (error) {
    if (ticket !== logoTicket) return;
    logoInput.setCustomValidity(error.message);
    document.querySelector('#organization-logo-status').textContent=error.message;
  } finally { if (ticket === logoTicket) logoReading=false; }
});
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
function minimumStartDate() {
  const parts = new Intl.DateTimeFormat('en-CA', {timeZone:'America/Argentina/Buenos_Aires',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
  const part = name => parts.find(p => p.type === name).value;
  const date = new Date(Date.UTC(Number(part('year')), Number(part('month')) - 1, Number(part('day')) + 2));
  return date.toISOString().slice(0,10);
}
function validatePeriod(show = true) {
  const minimum = minimumStartDate();
  startDateInput.min = minimum;
  endDateInput.min = startDateInput.value > minimum ? startDateInput.value : minimum;
  const startError = startDateInput.value && startDateInput.value < minimum ? `El inicio debe ser el ${formatDate(minimum)} o después (dos días de margen, horario de Argentina).` : '';
  const endError = endDateInput.value && endDateInput.value < endDateInput.min ? 'La finalización debe ser igual o posterior al inicio y no puede estar en el pasado.' : '';
  startDateInput.setCustomValidity(startError); endDateInput.setCustomValidity(endError);
  startDateInput.setAttribute('aria-invalid', String(Boolean(startError)));
  endDateInput.setAttribute('aria-invalid', String(Boolean(endError)));
  if (show) document.querySelector('#period-error').textContent = [startError,endError].filter(Boolean).join(' ');
  return !startError && !endError;
}
validatePeriod(false);
[startDateInput,endDateInput].forEach(input => input.addEventListener('input', () => validatePeriod()));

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

let brandCatalog = [];
let brandLogoManifest = {};

function brandMark(name) {
  const mark=document.createElement('span');mark.className='brand-mark';mark.setAttribute('aria-hidden','true');
  const fallback=document.createElement('span');fallback.className='brand-mark-fallback';fallback.textContent=String(name).trim().split(/\s+/).slice(0,2).map(part=>part[0]||'').join('').toUpperCase();mark.append(fallback);
  const key=normalizeName(name),matches=brandCatalog.filter(brand=>[brand.name,...brand.aliases].some(value=>normalizeName(value)===key));
  const entry=brandLogoManifest[key]||(matches.length===1?brandLogoManifest[normalizeName(matches[0].name)]:null);
  if(entry&&/^[a-f0-9]{20}\.png$/.test(entry.file)){
    const image=document.createElement('img');image.alt='';image.width=36;image.height=36;image.loading='lazy';
    if(/^#[a-f0-9]{6}$/i.test(entry.background||'')){mark.style.background=entry.background;image.style.background=entry.background;fallback.style.color='#fff';}
    image.onload=()=>{fallback.hidden=true;};image.onerror=()=>image.remove();image.src='/intake/brand-logos/'+entry.file;mark.append(image);
  }
  return mark;
}

function refreshDocumentBrandMarks(){document.querySelectorAll('[data-document-brand]').forEach(slot=>slot.replaceChildren(brandMark(slot.dataset.documentBrand)));}

async function loadBrandLogos(){
  try{const response=await fetch('/intake/brand-logos/manifest.json',{cache:'no-cache'});if(!response.ok)return;brandLogoManifest=await response.json();renderBrandCatalog(document.querySelector('#system-search').value);renderSelectedSystems();renewalController?.refreshBrandLogos();refreshDocumentBrandMarks();}catch(_){}
}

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
  fillSelect(provinceSelect, Object.keys(locations[countrySelect.value] || {}), "Pulse para seleccionar");
  departmentSelect.replaceChildren(new Option("Primero seleccione una provincia", ""));
  departmentSelect.disabled = true;
});

provinceSelect.addEventListener("change", () => fillSelect(departmentSelect, locations[countrySelect.value]?.[provinceSelect.value] || [], "Pulse para seleccionar"));
const siteController=HooklightSites.init({form,locations,countrySelect,provinceSelect,departmentSelect});

sectorSelect.addEventListener("change", () => {
  const isOther = sectorSelect.value === "Otro";
  document.querySelector("#other-sector-wrap").classList.toggle("hidden", !isOther);
  document.querySelector("#other-sector").required = isOther;
});

function normalizeName(value) {
  return value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

const selectedBrands = new Set();
const openBrandGroups = new Set();
const brandSearch = document.querySelector("#system-search");
let catalogIsFiltered = false;

function renderBrandCatalog(query = brandSearch.value) {
  const normalizedQuery = normalizeName(query);
  if (!catalogIsFiltered) {
    openBrandGroups.clear();
    for (const section of suggestedSystems.querySelectorAll("details[open]")) {
      openBrandGroups.add(section.dataset.group);
    }
  }
  catalogIsFiltered = Boolean(normalizedQuery);
  suggestedSystems.replaceChildren();
  const groups = new Map();
  for (const brand of brandCatalog) {
    const group = brand.group || brand.category || "Otros";
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(brand);
  }
  for (const group of [...groups.keys()].sort((a, b) => a.localeCompare(b, "es"))) {
    const brands = groups.get(group);
    const matches = brands.filter((brand) =>
      [brand.name, ...brand.aliases, brand.category, group].some((value) =>
        normalizeName(value || "").includes(normalizedQuery)));
    if (!matches.length) continue;

    const section = document.createElement("details");
    section.className = "catalog-category";
    section.dataset.group = group;
    section.open = catalogIsFiltered || openBrandGroups.has(group);
    const heading = document.createElement("summary");
    const count = matches.length === brands.length ? brands.length : `${matches.length} de ${brands.length}`;
    heading.textContent = `${group} · ${count} ${brands.length === 1 ? "marca" : "marcas"}`;
    const cards = document.createElement("div");
    cards.className = "option-grid";
    cards.append(...matches.map(brandOption));
    section.append(heading, cards);
    suggestedSystems.append(section);
  }
  if (!suggestedSystems.children.length) suggestedSystems.textContent = "No hay coincidencias en el catálogo. Puede agregar el nombre en el campo inferior.";
}

function brandOption(brand) {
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
  const name = document.createElement("strong");
  name.textContent = brand.name;
  text.append(name);
  label.append(input, brandMark(brand.name), text);
  return label;
}

brandSearch.addEventListener("input", (event) => renderBrandCatalog(event.target.value));
const brandDatalist = document.querySelector("#brand-suggestions");
function renderBrandDatalist() { brandDatalist.replaceChildren(); brandCatalog.forEach((brand) => {
  const option = document.createElement("option");
  option.value = brand.name;
  option.label = brand.aliases.length ? `También: ${brand.aliases.join(", ")}` : brand.category;
  brandDatalist.appendChild(option);
}); }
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
  siteController.refresh(card,values.site_id||null);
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
  siteController.refresh(card,values.site_id||null);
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
      ? `Para las cuentas de ${domains.map((domain) => `@${domain}`).join(", ")}, seleccione si el uso es personal, compartido o ambos. Todas las direcciones deberán pertenecer a esos dominios.`
      : "Declare al menos un dominio propio; luego indique si sus cuentas son personales, compartidas o ambas.";
  } else if (setupType === "external_service") {
    guidance.textContent = "Para las cuentas de Gmail, Outlook u otro servicio externo, seleccione si el uso es personal, compartido o ambos.";
  } else if (setupType === "mixed") {
    guidance.textContent = domains.length
      ? `Para las cuentas de ${domains.map((domain) => `@${domain}`).join(", ")} y de Gmail, Outlook u otro servicio externo, seleccione si el uso es personal, compartido o ambos. Incluya al menos una dirección de cada origen.`
      : "Declare el dominio propio e incluya cuentas de Gmail, Outlook u otro servicio externo. Luego indique si el uso es personal, compartido o ambos.";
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
  participantsContainer.querySelectorAll("input,select").forEach((input) => { input.disabled = !individualVisible || isSpreadsheet; });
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
  const candidates = brandCatalog.filter((brand) => [brand.name, ...brand.aliases].some((value) => normalizeName(value) === normalizeName(typedValue)));
  const recognized = candidates.length === 1 ? candidates[0] : null;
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
    const title=document.createElement('span');title.className='system-tag-name';title.textContent=name;
    tag.append(brandMark(name),title);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.textContent = renewalToken ? 'Dar de baja' : "Quitar";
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

let activeParticipantSource = 'manual', importTicket = 0, importReading = false;
document.querySelectorAll('[name="participant_source"]').forEach((radio) => radio.addEventListener("change", () => {
  if (!radio.checked) return;
  const hasData = activeParticipantSource === 'xlsx' ? importedParticipants.length > 0 : manualParticipants().some(p => Object.values(p).some(Boolean));
  if (radio.value !== activeParticipantSource && hasData && !window.confirm('Cambiar el método reemplazará los destinatarios cargados con el método actual. ¿Desea continuar?')) {
    document.querySelector(`[name="participant_source"][value="${activeParticipantSource}"]`).checked = true;
    return;
  }
  if (radio.value !== activeParticipantSource) {
    importTicket++; importReading = false; importedParticipants = []; participantsContainer.replaceChildren(); addParticipant();
    document.querySelector('#xlsx-file').value = ''; document.querySelector('#csv-summary').textContent = '';
  }
  activeParticipantSource = radio.value;
  syncParticipantSource();
}));

document.querySelector("#xlsx-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  const summary = document.querySelector("#csv-summary");
  if (!file) return;
  const ticket = ++importTicket;
  importReading = true;
  summary.textContent = "Verificando la plantilla…";
  try {
    const response = await fetch("/intake/participants/parse", { method: "POST", headers: { "Content-Type": file.type || "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }, body: file });
    const result = await response.json();
    if (!response.ok || !result.accepted) throw new Error(result.detail || result.message || "No se pudo leer la plantilla.");
    if (ticket !== importTicket || activeParticipantSource !== 'xlsx') return;
    const candidates = [...importedParticipants, ...result.participants.map(person => ({...person, source_file:file.name}))];
    const duplicateError = recipientDuplicateMessage(candidates.map((person,index) => ({email:person.email, position:importedPosition(person,index)})));
    if (duplicateError) throw new Error(`${duplicateError} No se incorporó este archivo.`);
    importedParticipants = siteController.resolveImported(candidates);
    summary.style.color = "#087f5b";
    summary.textContent = `${importedParticipants.length} persona(s) verificadas y listas para incorporar.`;
    updateProgress();
  } catch (error) {
    if (ticket !== importTicket) return;
    summary.style.color = "#b42318";
    summary.textContent = `${error.message} ${importedParticipants.length ? 'Se conserva la carga anterior.' : ''}`;
  } finally {
    if (ticket === importTicket) { event.target.value = ''; importReading = false; }
  }
});

function manualParticipants(container = participantsContainer) {
  return [...container.querySelectorAll(".participant-card")].map((card) => ({
    first_name: card.querySelector('[data-field="first_name"]').value.trim(),
    last_name: card.querySelector('[data-field="last_name"]').value.trim(),
    email: card.querySelector('[data-field="email"]').value.trim(),
    area: card.querySelector('[data-field="area"]').value.trim(),
    role: card.querySelector('[data-field="role"]').value.trim(),
    age: card.querySelector('[data-field="age"]').value,
    site_id: card.querySelector('[data-field="site_id"]').value || null
  }));
}

function organizationDomains() {
  return [...organizationDomainsContainer.querySelectorAll('[data-field="domain"]')]
    .map((field) => field.value.trim().toLowerCase().replace(/^@/, ""))
    .filter(Boolean);
}

function sharedMailboxes(container = sharedMailboxesContainer) {
  return [...container.querySelectorAll(".shared-mailbox-card")].map((card) => ({
    label: card.querySelector('[data-field="label"]').value.trim(),
    email: card.querySelector('[data-field="email"]').value.trim(),
    usage_scope: card.querySelector('[data-field="usage_scope"]').value,
    area: card.querySelector('[data-field="area"]').value.trim(),
    estimated_users: Number(card.querySelector('[data-field="estimated_users"]').value),
    site_id: card.querySelector('[data-field="site_id"]').value || null
  }));
}

function buildValidatedPayload() {
  statusBox.textContent = "";
  document.querySelector("#systems-error").textContent = "";
  document.querySelector("#participants-error").textContent = "";
  if (logoReading) { statusBox.textContent = 'Esperá a que termine de cargar el logo.'; return null; }
  if (importReading) { statusBox.textContent = 'Espere a que termine de verificarse la plantilla.'; return null; }
  if (!validateRecipientDuplicates() || !validatePeriod() || !form.reportValidity()) return null;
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
  const mailboxes = usesSharedMailboxes ? sharedMailboxes() : [];
  let participants;
  try {participants = usesIndividuals ? (participantSource === "xlsx" ? siteController.resolveImported(importedParticipants) : manualParticipants()) : [];}
  catch(error){document.querySelector('#participants-error').textContent=error.message;return null;}
  if (usesIndividuals && !participants.length) { document.querySelector("#participants-error").textContent = "Debe incorporar y validar al menos una persona antes de continuar."; return null; }
  if (usesSharedMailboxes && !mailboxes.length) { document.querySelector("#participants-error").textContent = "Debe incorporar al menos una casilla compartida antes de continuar."; return null; }
  const participantEmails = participants.map((participant) => participant.email.trim().toLowerCase());
  const mailboxEmails = mailboxes.map((mailbox) => mailbox.email.trim().toLowerCase());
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
  return {
    organization_cuit: String(data.get('organization_cuit') || '').trim() || null,
    organization_name: String(data.get("organization_name") || "").trim(), organization_sector: selectedSector,
    ...(organizationLogo ? { organization_logo: organizationLogo } : {}),
    organization_domain: domains[0] || null, organization_domains: domains, email_setup_type: emailSetupType, recipient_mode: recipientMode,
    sites:siteController.sites(),organization_locality:document.querySelector('#locality').value.trim(),
    organization_country: countrySelect.value,
    organization_province: provinceSelect.value, organization_department: departmentSelect.value,
    contact_name: String(data.get("contact_name") || "").trim(), contact_role: String(data.get("contact_role") || "").trim(),
    contact_email: String(data.get("contact_email") || "").trim(), contact_phone: String(data.get("contact_phone") || "").trim() || null,
    participant_source: participantSource, participants, shared_mailboxes: mailboxes, allowed_start_date: allowedStartDate, allowed_end_date: allowedEndDate,
    campaign_goal: String(data.get("campaign_goal") || "").trim() || null,
    campaign_difficulty: data.get("campaign_difficulty") || "media", authorization_confirmed: data.get("authorization_confirmed") === "on", participants_informed: data.get("participants_informed") === "on",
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
  const participantRows = payload.participants.map((participant) => `<tr><td>${escapeHtml(`${participant.first_name} ${participant.last_name}`)}</td><td>${escapeHtml(participant.email)}</td><td>${escapeHtml(participant.area)}</td><td>${escapeHtml(participant.role)}</td><td>${escapeHtml(participant.age)}</td><td>${escapeHtml(payload.sites?.find(s=>s.id===participant.site_id)?.name || participant.location || "Sin informar")}</td></tr>`).join("");
  const usageScopeLabels = { single_area: "Un equipo o sector", multiple_areas: "Varios sectores", organization: "Toda la organización" };
  const mailboxRows = payload.shared_mailboxes.map((mailbox) => `<tr><td>${escapeHtml(mailbox.label)}</td><td>${escapeHtml(mailbox.email)}</td><td>${escapeHtml(usageScopeLabels[mailbox.usage_scope])}</td><td>${escapeHtml(mailbox.area)}</td><td>${escapeHtml(mailbox.estimated_users)}</td><td>${escapeHtml(payload.sites?.find(s=>s.id===mailbox.site_id)?.name || mailbox.location || "Sin informar")}</td></tr>`).join("");
  const systems = payload.systems.map((system) => `<span class="document-brand"><span data-document-brand="${escapeHtml(system.name)}"></span><span>${escapeHtml(system.name)}</span></span>`).join(' ');
  const setupLabels = { corporate_domain: "Dominio propio", external_service: "Gmail, Outlook u otro servicio", mixed: "Dominio propio y cuentas externas" };
  const recipientLabels = { individual: "Cuentas personales", shared: "Cuentas compartidas", mixed: "Cuentas personales y compartidas" };
  const domains = payload.organization_domains.length ? payload.organization_domains.map((domain) => `@${escapeHtml(domain)}`).join(", ") : "No utiliza dominio propio";
  const originBreakdown = recipientOriginBreakdown(payload);
  const participantSection = payload.participants.length ? `<h3>VI. Personas incluidas (${payload.participants.length})</h3><table><thead><tr><th>Nombre</th><th>Correo</th><th>Área</th><th>Rol</th><th>Rango de edad</th><th>Sede</th></tr></thead><tbody>${participantRows}</tbody></table>` : "";
  const mailboxSection = payload.shared_mailboxes.length ? `<h3>${payload.participants.length ? "VII" : "VI"}. Cuentas compartidas (${payload.shared_mailboxes.length})</h3><p>Las interacciones se medirán por dirección. No será posible atribuirlas a una persona concreta.</p><table><thead><tr><th>Nombre o función</th><th>Correo</th><th>Alcance</th><th>Sector/es</th><th>Usuarios estimados</th><th>Sede</th></tr></thead><tbody>${mailboxRows}</tbody></table>` : "";
  const declarationNumber = payload.participants.length && payload.shared_mailboxes.length ? "VIII" : "VII";
  document.querySelector("#authorization-document").innerHTML = `
    <p class="document-code">Documento previo a la firma - ${new Date().toLocaleDateString("es-AR")}</p>
    <h2>Autorización institucional para simulación controlada de phishing</h2>
    <p>Quien suscribe, <strong>${escapeHtml(payload.contact_name)}</strong>, en carácter de <strong>${escapeHtml(payload.contact_role)}</strong>, declara actuar con facultades suficientes en nombre de <strong>${escapeHtml(payload.organization_name)}</strong> y solicita la preparación de una simulación controlada de phishing bajo las condiciones consignadas en el Documento Informativo Previo.</p>
    <h3>I. Organización</h3>
    ${payload.organization_logo ? `<p><img src="${escapeHtml(payload.organization_logo)}" alt="Logo de ${escapeHtml(payload.organization_name)}" width="72" height="72" style="object-fit:contain"></p>` : ''}
    <table><tr><th>Denominación</th><td>${escapeHtml(payload.organization_name)}</td></tr><tr><th>Rubro</th><td>${escapeHtml(payload.organization_sector)}</td></tr><tr><th>Origen de las direcciones</th><td>${escapeHtml(setupLabels[payload.email_setup_type])}</td></tr><tr><th>Dominios propios</th><td>${domains}</td></tr><tr><th>Forma de uso</th><td>${escapeHtml(recipientLabels[payload.recipient_mode])}</td></tr><tr><th>Desglose</th><td>${escapeHtml(originBreakdown)}</td></tr><tr><th>Ubicación</th><td>${escapeHtml(`${(payload.sites||[]).map(s=>`${s.name}: ${s.country} → ${s.province} → ${s.department} → ${s.locality}`).join("; ") || `${payload.organization_department}, ${payload.organization_province}, ${payload.organization_country}`}`)}</td></tr></table>
    <h3>II. Autoridad firmante</h3>
    <table><tr><th>Nombre y apellido</th><td>${escapeHtml(payload.contact_name)}</td></tr><tr><th>Cargo o función</th><td>${escapeHtml(payload.contact_role)}</td></tr><tr><th>Correo institucional</th><td>${escapeHtml(payload.contact_email)}</td></tr><tr><th>Teléfono</th><td>${escapeHtml(payload.contact_phone || "No informado")}</td></tr></table>
    <h3>III. Período autorizado</h3><table><tr><th>Primer horario permitido de envío</th><td>${formatDate(payload.allowed_start_date)} a las 07:00 (Argentina)</td></tr><tr><th>Último horario permitido de envío</th><td>${formatDate(payload.allowed_end_date)} a las 23:00 (Argentina)</td></tr><tr><th>Cierre de resultados</th><td>72 horas después del último correo enviado; tracking de aperturas y clics activo las 24 horas durante ese período.</td></tr></table>
    <h3>IV. Alcance declarado</h3><p><strong>Dificultad de la simulación:</strong> ${escapeHtml(({baja:'Baja',media:'Media',alta:'Alta'})[payload.campaign_difficulty||'media'])}</p><p><strong>Marcas, aplicaciones y sistemas:</strong> ${systems}</p><p><strong>Finalidad específica:</strong> ${escapeHtml(payload.campaign_goal || "No se indicó una finalidad adicional.")}</p>
    <h3>V. Alcance de correo autorizado</h3><p>Se autoriza la evaluación de ${escapeHtml(recipientLabels[payload.recipient_mode].toLowerCase())}. Las casillas compartidas, cuando existan, se informarán con métricas agregadas por dirección y sin atribución individual.</p>
    ${participantSection}${mailboxSection}
    <h3>${declarationNumber}. Declaración</h3><p>La autoridad firmante declara haber abierto, leído y comprendido el Documento Informativo Previo; que los datos consignados son completos y correctos; que cuenta con facultades para proporcionar los destinatarios incluidos; y que presta su consentimiento libre, previo, expreso e informado para realizar la actividad exclusivamente dentro del período indicado.</p>${payload.participants_informed ? '<p>Declara además que las políticas internas o el aviso de privacidad de la organización informan a sus integrantes que sus datos de contacto laborales pueden utilizarse en actividades de capacitación y concientización en seguridad de la información, que pueden incluir ejercicios prácticos.</p>' : ''}<p class="consent-withdrawal"><strong>Derecho a retirar la autorización</strong>Esta autorización puede retirarse antes de la fecha de inicio a través del canal de contacto informado.</p>
    <p><strong>No podrán efectuarse envíos antes de las 07:00 de la fecha de inicio ni después de las 23:00 de la fecha de finalización autorizadas, horario de Argentina. Las aperturas y los clics podrán registrarse las 24 horas hasta el cierre de resultados, 72 horas después del último correo.</strong></p>`;
  refreshDocumentBrandMarks();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (renewalToken && !renewalController) return;
  pendingPayload = renewalController ? await renewalController.prepare() : buildValidatedPayload();
  if (!pendingPayload) return;
  pendingPayload.submission_key ||= crypto.randomUUID();
  if (!renewalToken) {
    sessionStorage.setItem('hooklight_pending_intake',JSON.stringify(pendingPayload));
    sessionStorage.setItem('hooklight_pending_form',JSON.stringify(captureDraft()));
  }
  renderAuthorizationDocument(pendingPayload);
  if (renewalController) renewalController.showDiff();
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
  sessionStorage.removeItem('hooklight_pending_intake');
  window.scrollTo({ top: 0, behavior: "smooth" });
});

document.querySelector("#final-signature-confirmation").addEventListener("change", (event) => {
  document.querySelector("#final-submit").disabled = !event.target.checked;
});

document.querySelector("#final-submit").addEventListener("click", async () => {
  if (!pendingPayload || !document.querySelector("#final-signature-confirmation").checked) return;
  if (!renewalToken && !validateRecipientDuplicates()) {
    pendingPayload = null;
    form.classList.remove('hidden'); document.querySelector('#review-screen').classList.add('hidden');
    document.querySelector('#participants-error').scrollIntoView({block:'center'});
    return;
  }
  const button = document.querySelector("#final-submit");
  const finalStatus = document.querySelector("#final-status");
  button.disabled = true; button.textContent = "Registrando autorización…"; finalStatus.textContent = "";
  try {
    const response = await fetch(renewalToken ? '/intake/renewal' : "/intake/submissions", { method: "POST", headers: { "Content-Type": "application/json", ...(renewalToken ? {Authorization:'Renewal '+renewalToken} : {}), ...(partnerConsentToken ? {'X-Hooklight-Partner-Consent':partnerConsentToken} : {}), ...(!renewalToken && invitationAccepted ? {'X-Hooklight-Invitation':invitationToken} : {}) }, body: JSON.stringify(renewalToken ? {...pendingPayload,instrument_reviewed:true,final_signature_confirmation:true} : pendingPayload) });
    const result = await response.json();
    if (!response.ok) throw new Error(Array.isArray(result.detail) ? result.detail.map(item=>item.msg).join(' · ') : (result.detail || "No se pudo enviar la autorización."));
    sessionStorage.removeItem('hooklight_pending_intake');
    sessionStorage.removeItem('hooklight_pending_form');
    if (!renewalToken) removeSubmittedDraft();
    if (!renewalToken && invitationAccepted) { try { sessionStorage.removeItem('hooklight_intake_invitation'); } catch (_) {} }
    sessionStorage.setItem("hooklight_receipt_pdf", result.receipt_pdf_base64);
    sessionStorage.setItem("hooklight_receipt_metadata", JSON.stringify({ submissionId: result.submission_id, organizationName: pendingPayload.organization_name, authorityName: pendingPayload.contact_name }));
    window.location.href = "intake-complete.html";
  } catch (error) { finalStatus.textContent = error.message; finalStatus.style.color = "#b42318"; button.disabled = false; button.textContent = "Firmar y enviar definitivamente"; }
});

async function loadDatabaseCatalog() {
  suggestedSystems.textContent = "Cargando catálogo…";
  try {
    const response = await fetch("/intake/catalog", { cache: "no-store" });
    if (!response.ok) throw new Error("catalog");
    brandCatalog = (await response.json()).items;
    renderBrandDatalist();
    renderBrandCatalog(document.querySelector("#system-search").value);
  } catch (_) {
    suggestedSystems.textContent = "Catálogo no disponible. Puede declarar un sistema nuevo en el campo inferior; la solicitud se guarda igualmente.";
  }
}
loadDatabaseCatalog();
loadBrandLogos();

function recipientDuplicateMessage(entries) {
  const occurrences = new Map();
  entries.forEach(({email,position}) => {
    const key = String(email || '').trim().toLowerCase();
    if (!key) return;
    if (!occurrences.has(key)) occurrences.set(key, []);
    occurrences.get(key).push(position);
  });
  const repeated = [...occurrences].filter(([,positions]) => positions.length > 1);
  return repeated.length ? repeated.map(([email,positions]) => `El correo "${email}" está repetido en: ${positions.join('; ')}.`).join(' ') + ' Revisá las entradas indicadas y dejá cada dirección una sola vez antes de continuar. No se descartó ningún destinatario.' : '';
}
function importedPosition(person,index) {
  const row = Number.isInteger(person.source_row) ? `fila ${person.source_row}` : `persona importada ${index + 1}`;
  return person.source_file ? `${row} de «${person.source_file}»` : `${row} de la nómina Excel`;
}
function validateRecipientDuplicates() {
  const mode = selectedValue('recipient_mode');
  const entries = [];
  if (['individual','mixed'].includes(mode)) {
    const excel = selectedValue('participant_source') === 'xlsx';
    (excel ? importedParticipants : manualParticipants()).forEach((person,index) => entries.push({email:person.email,position:excel ? importedPosition(person,index) : `persona ${index + 1}`}));
  }
  if (['shared','mixed'].includes(mode)) sharedMailboxes().forEach((mailbox,index) => entries.push({email:mailbox.email,position:`casilla compartida ${index + 1}`}));
  const message = recipientDuplicateMessage(entries);
  document.querySelector('#participants-error').textContent = message;
  if (message) document.querySelector('#participants-error').scrollIntoView({block:'center'});
  return !message;
}

// Navigation reflects the current section. Completion never grants authorization.
let progressSections = [], progressObserver;
function setupProgress() {
  progressObserver?.disconnect();
  progressSections = [...form.querySelectorAll(':scope > .form-section,:scope > .consent-section')];
  const list = document.querySelector('#intake-progress ol'); list.replaceChildren();
  progressSections.forEach((section,index) => {
    section.id ||= `intake-step-${index + 1}`;
    const item = document.createElement('li'), link = document.createElement('a');
    link.href = `#${section.id}`;
    const title = section.querySelector('h2').childNodes[0].textContent.trim();
    link.textContent = ({'Información de la organización':'Organización','Responsable autorizado':'Responsable','Marcas, aplicaciones y sistemas utilizados':'Sistemas','Destinatarios incluidos en la simulación':'Destinatarios','Período autorizado':'Período','Finalidad de la simulación':'Finalidad','Declaración de autorización y consentimiento':'Consentimiento'})[title] || title;
    link.addEventListener('click', () => setActiveStep(index));
    item.append(link); list.append(item);
  });
  progressObserver = new IntersectionObserver(updateActiveStepFromScroll);
  progressSections.forEach(section => progressObserver.observe(section));
  setActiveStep(0); updateProgress();
}
function setActiveStep(index) {
  document.querySelectorAll('#intake-progress a').forEach((link,i) => {
    if (i === index) link.setAttribute('aria-current','step'); else link.removeAttribute('aria-current');
  });
  const status = document.querySelector('#step-status'), text = `Paso ${index + 1} de ${progressSections.length}`;
  if (status.textContent !== text) {
    status.textContent = text;
    const list = document.querySelector('#intake-progress ol'), item = list.children[index];
    if (item) list.scrollLeft = item.offsetLeft - list.offsetLeft - 8;
  }
}
function updateActiveStepFromScroll() {
  const threshold = Math.max(160, document.querySelector('#intake-progress').getBoundingClientRect().bottom + 48);
  let current = 0;
  progressSections.forEach((section,index) => { if (section.getBoundingClientRect().top <= threshold) current = index; });
  setActiveStep(current);
}
let progressFrame = null;
window.addEventListener('scroll', () => {
  if (!progressFrame) progressFrame = requestAnimationFrame(() => { progressFrame = null; updateActiveStepFromScroll(); });
}, {passive:true});
function updateProgress() {
  progressSections.forEach((section,index) => {
    const fields = [...section.querySelectorAll('input,select,textarea')].filter(input => input.required && !input.disabled);
    let complete = fields.length > 0 && fields.every(input => input.validity.valid);
    if (section.querySelector('#selected-systems')) complete = selectedBrands.size + customSystems.length > 0;
    if (section.querySelector('#participants') && selectedValue('participant_source') === 'xlsx') complete &&= importedParticipants.length > 0;
    document.querySelectorAll('#intake-progress li')[index]?.classList.toggle('completed', complete);
  });
}
form.addEventListener('input', updateProgress); form.addEventListener('change', updateProgress);
form.addEventListener('click', () => queueMicrotask(updateProgress));
setupProgress();

let draftVersion = null;
let legacyDraftKey = null;
let activeDraftCode = null, draftInspectionTicket = 0, draftFormEdited = false;
form.addEventListener('input',()=>{ draftFormEdited=true; });
form.addEventListener('change',()=>{ draftFormEdited=true; });
function captureDraft() {
  const fields = {};
  form.querySelectorAll('[name]').forEach(input => {
    if (input.name === 'authorization_confirmed' || input.type === 'file' || input.type === 'checkbox') return;
    if (input.type !== 'radio' || input.checked) fields[input.name] = input.value;
  });
  return {version:2, ...siteController.snapshot(), savedAt:new Date().toISOString(), fields, sector:sectorSelect.value, otherSector:document.querySelector('#other-sector').value,
    participants:manualParticipants(), mailboxes:sharedMailboxes(), domains:[...organizationDomainsContainer.querySelectorAll('[data-field="domain"]')].map(input=>input.value),
    importedParticipants, selectedBrands:[...selectedBrands], customSystems:[...customSystems], organizationLogo,
    customSystemName:document.querySelector('#custom-system-name').value, systemSearch:document.querySelector('#system-search').value,
    ...(invitationAccepted ? {invitation:invitationToken} : {})};
}
function restoreDraft(draft) {
  if (![1,2].includes(draft.version) || !draft.fields || !Array.isArray(draft.participants)) throw new Error('El borrador no tiene un formato compatible.');
  if (!renewalToken && typeof draft.invitation === 'string' && /^[A-Za-z0-9_-]{43}$/.test(draft.invitation) && draft.invitation !== invitationToken) {
    // Retomado desde otro dispositivo: se recupera la invitación guardada con el borrador.
    invitationToken = draft.invitation; invitationAccepted = false;
    try { sessionStorage.setItem('hooklight_intake_invitation', invitationToken); } catch (_) {}
    loadInvitation();
  }
  importTicket++; importReading = false;
  const setSelect = (select,value) => {
    if (value && ![...select.options].some(option => option.value === value)) select.add(new Option(value,value));
    select.value = value || '';
  };
  for (const name of ['organization_country','organization_province','organization_department']) {
    const select = form.elements[name]; setSelect(select,draft.fields[name]); select.dispatchEvent(new Event('change'));
  }
  setSelect(sectorSelect,draft.sector); sectorSelect.dispatchEvent(new Event('change'));
  document.querySelector('#other-sector').value = draft.otherSector || '';
  for (const [name,value] of Object.entries(draft.fields)) {
    if (['organization_country','organization_province','organization_department','organization_sector','authorization_confirmed','participants_informed'].includes(name)) continue;
    const inputs = [...form.querySelectorAll('[name]')].filter(input => input.name === name);
    inputs.forEach(input => { if (input.type === 'radio') input.checked = input.value === value; else input.value = value; });
  }
  siteController.restore(draft.sites?.length?draft.sites:[{id:crypto.randomUUID(),name:'Sede principal',country:countrySelect.value,province:provinceSelect.value,department:departmentSelect.value,locality:draft.fields.organization_locality||''}],draft.sites?.length?draft.multipleSites:false);
  participantsContainer.replaceChildren(); (draft.participants.length ? draft.participants : [{}]).forEach(addParticipant);
  sharedMailboxesContainer.replaceChildren(); (draft.mailboxes?.length ? draft.mailboxes : [{}]).forEach(addSharedMailbox);
  organizationDomainsContainer.replaceChildren(); (draft.domains?.length ? draft.domains : ['']).forEach(addDomain);
  importedParticipants = draft.importedParticipants || [];
  selectedBrands.clear(); (draft.selectedBrands || []).forEach(name => selectedBrands.add(name));
  customSystems.splice(0,customSystems.length,...(draft.customSystems || []));
  document.querySelector('#custom-system-name').value = draft.customSystemName || '';
  document.querySelector('#system-search').value = draft.systemSearch || '';
  clearOrganizationLogo(); organizationLogo = draft.organizationLogo || null;
  if (organizationLogo) {
    document.querySelector('#organization-logo-preview').src = organizationLogo;
    document.querySelector('#organization-logo-preview').hidden = false;
    document.querySelector('[data-logo-placeholder]').hidden = true;
    document.querySelector('#remove-organization-logo').hidden = false;
  }
  document.querySelector('#xlsx-file').value = '';
  document.querySelector('#csv-summary').textContent = importedParticipants.length ? `${importedParticipants.length} persona(s) recuperadas del borrador; no es necesario volver a subir el archivo.` : '';
  activeParticipantSource = selectedValue('participant_source') || 'manual';
  form.elements.authorization_confirmed.checked = false; form.elements.participants_informed.checked = false;
  detailedInformationOpened = false; sessionStorage.removeItem('hooklight_information_opened'); updateInformationStatus();
  document.querySelector('#final-signature-confirmation').checked = false; document.querySelector('#final-submit').disabled = true;
  pendingPayload = null;
  sessionStorage.removeItem('hooklight_pending_intake'); sessionStorage.removeItem('hooklight_pending_form');
  document.querySelector('#review-screen').classList.add('hidden'); form.classList.remove('hidden');
  renderBrandCatalog(); renderSelectedSystems(); syncEmailSetup(); validatePeriod(); updateProgress();
  draftFormEdited = false;
}
const draftStatus = document.querySelector('#draft-status');
const draftBanner = document.querySelector('#draft-banner');
const bannerStatus = document.querySelector('#draft-banner-status');
const draftControls = document.querySelector('#draft-controls');
const draftFeedback = document.querySelector('#draft-feedback');
function updateDraftDockSpace() {
  document.documentElement.style.setProperty('--draft-dock-height',`${Math.ceil(draftControls.getBoundingClientRect().height)}px`);
}
// Reserve the actual height, including wrapped mobile text and save feedback.
if (typeof ResizeObserver !== 'undefined') new ResizeObserver(updateDraftDockSpace).observe(draftControls);
new MutationObserver(()=>{ draftFeedback.hidden=!draftStatus.textContent; updateDraftDockSpace(); })
  .observe(draftStatus,{childList:true,characterData:true,subtree:true});
document.querySelector('#close-draft-feedback').onclick=()=>{ draftFeedback.hidden=true; updateDraftDockSpace(); };
window.addEventListener('resize',updateDraftDockSpace);
requestAnimationFrame(updateDraftDockSpace);
async function draftRequest(path='', options={}) {
  const response = await fetch('/intake/drafts'+path,{...options,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json',...(options.headers||{})}});
  let result;
  try { result = await response.json(); }
  catch (_) { throw new Error('El servidor no pudo confirmar la operación. Mantenga esta página abierta e intente nuevamente.'); }
  if (!response.ok) {
    const error = new Error(typeof result.detail === 'string' ? result.detail : 'No se pudo confirmar la operación del borrador. Mantenga esta página abierta.');
    error.status = response.status; throw error;
  }
  return result;
}
function showDraftBanner(result) {
  draftBanner.hidden = !result.exists;
  document.querySelector('#delete-draft').hidden = !result.exists;
  if (result.exists) document.querySelector('#draft-banner-text').textContent = `Detectamos un borrador guardado el ${new Date(result.updated_at).toLocaleString('es-AR',{timeZone:'America/Argentina/Buenos_Aires'})}. ¿Retomar o empezar de nuevo?`;
}
function removeSubmittedDraft() {
  // The backend deletes it atomically with acceptance. No second deletion that
  // could accidentally remove a newer draft created in another device.
  forgetDraftReference(activeDraftCode);
  activeDraftCode = null; draftVersion = null; draftInspectionTicket++;
  showDraftBanner({exists:false});
}
async function inspectServerDraft(code=draftResumeCode || initialDraftReference?.token, explicit=Boolean(draftResumeCode)) {
  if (!code) return; // A cookie alone must not undo "Empezar de nuevo" on reload.
  const ticket = ++draftInspectionTicket;
  try {
      if (explicit) history.replaceState(null,'',location.pathname+location.search);
      // Also applies when an emailed link changes only the hash in an existing tab.
      pendingPayload=null; draftVersion=null; activeDraftCode=null; showDraftBanner({exists:false}); bannerStatus.textContent='';
      sessionStorage.removeItem('hooklight_pending_intake'); sessionStorage.removeItem('hooklight_pending_form');
      detailedInformationOpened=false; sessionStorage.removeItem('hooklight_information_opened'); updateInformationStatus();
      form.elements.authorization_confirmed.checked=false;form.elements.participants_informed.checked=false;
      document.querySelector('#final-signature-confirmation').checked=false; document.querySelector('#final-submit').disabled=true;
      document.querySelector('#review-screen').classList.add('hidden'); form.classList.remove('hidden');
      document.querySelector('#draft-link-error').hidden=true;
      // Metadata only: employee data is requested on Retomar.
      const result=await draftRequest('/resume',{method:'POST',body:JSON.stringify({code})});
      if (ticket !== draftInspectionTicket) return;
      activeDraftCode=code; rememberDraftReference(code,result); showDraftBanner(result);
  } catch (error) {
    if (ticket !== draftInspectionTicket) return;
    const unavailable=[403,404,410].includes(error.status);
    if (unavailable) forgetDraftReference(code);
    draftStatus.textContent = explicit || !unavailable ? error.message : '';
    if (explicit) { const notice=document.querySelector('#draft-link-error'); notice.textContent=error.message; notice.hidden=false; }
  }
}
document.querySelector('#save-draft').onclick = async () => {
  if (logoReading || importReading) { draftStatus.textContent = 'Espere a que termine de cargar el logo o de verificarse la plantilla.'; return; }
  if (!form.elements.organization_name.value.trim() || !form.elements.contact_email.value.trim() || !form.elements.contact_email.validity.valid) {
    draftStatus.textContent = 'Para identificar el borrador, complete la organización y un correo válido del responsable.'; return;
  }
  const button = document.querySelector('#save-draft'); button.disabled = true;
  draftStatus.textContent = 'Guardando en el servidor…';
  try {
    const result = await draftRequest('',{method:'POST',body:JSON.stringify({organization:form.elements.organization_name.value.trim(),email:form.elements.contact_email.value.trim(),snapshot:captureDraft(),expected_version:draftVersion})});
    draftInspectionTicket++; activeDraftCode=result.resume_code;
    rememberDraftReference(activeDraftCode,result);
    draftVersion = result.version; showDraftBanner(result); draftFormEdited=false;
    if (legacyDraftKey) {
      // Only remove an old browser copy after durable server acceptance.
      try { localStorage.removeItem(legacyDraftKey); legacyDraftKey = null; document.querySelector('#legacy-draft-banner').hidden = true; }
      catch (_) { /* Server copy is already durable. */ }
    }
    draftStatus.textContent = result.email_state === 'sent'
      ? 'Borrador guardado. Te enviamos el enlace y el código de recuperación al correo del responsable.'
      : 'Borrador guardado. No pudimos confirmar el envío del correo; conservá el código de recuperación que aparece abajo.';
    const code = document.querySelector('#draft-recovery-code'); code.textContent = 'Código privado de recuperación: '+result.resume_code; code.hidden = false;
    document.querySelector('#resend-draft').hidden = false;
  } catch (error) { draftStatus.textContent = error.message; document.querySelector('#resend-draft').hidden = false; }
  finally { button.disabled = false; }
};
document.querySelector('#load-draft').onclick = async () => {
  if (draftFormEdited && !confirm('Retomar el borrador reemplazará los datos que ve en el formulario. ¿Desea continuar?')) return;
  const ticket=++draftInspectionTicket, code=activeDraftCode;
  const button=document.querySelector('#load-draft'); button.disabled=true;
  try {
    // Reauthorize this token if another tab changed the browser's cookie.
    if (code) await draftRequest('/resume',{method:'POST',body:JSON.stringify({code})});
    if (ticket !== draftInspectionTicket) return;
    const result = await draftRequest('?load=true',{headers:code ? {'X-Hooklight-Draft-Code':code} : {}});
    if (ticket !== draftInspectionTicket) return;
    if (!result.exists) {
      const error=new Error('El borrador venció, se descartó o ya se envió como autorización.'); error.status=404; throw error;
    }
    restoreDraft(result.snapshot); draftVersion = result.version; showDraftBanner(result);
    if (code) rememberDraftReference(code,result);
    bannerStatus.textContent = 'Borrador recuperado. Revise las fechas, vuelva a abrir la información previa y otorgue nuevamente el consentimiento antes de firmar.';
  } catch (error) {
    if (ticket !== draftInspectionTicket) return;
    if ([403,404,410].includes(error.status)) { forgetDraftReference(code); activeDraftCode=null; showDraftBanner({exists:false}); }
    bannerStatus.textContent = error.message;
    if (draftBanner.hidden) { const notice=document.querySelector('#draft-link-error'); notice.textContent=error.message; notice.hidden=false; }
  } finally { button.disabled=false; }
};
document.querySelector('#new-draft').onclick = () => {
  removeSubmittedDraft();
  form.reset(); restoreDraft({version:1,fields:{},participants:[]});
  bannerStatus.textContent=''; document.querySelector('#draft-link-error').hidden=true;
  document.querySelector('#draft-recovery-code').hidden=true;
  document.querySelector('#resend-draft').hidden=true;
  draftStatus.textContent='Podés empezar un formulario nuevo. El borrador anterior sigue disponible con su enlace o código de recuperación.';
};
document.querySelector('#delete-draft').onclick = async () => {
  if (!confirm('¿Desea descartar definitivamente el borrador del servidor? Los datos visibles del formulario se conservarán.')) return;
  try {
    await draftRequest('',{method:'DELETE',headers:activeDraftCode ? {'X-Hooklight-Draft-Code':activeDraftCode} : {}}); removeSubmittedDraft();
    document.querySelector('#draft-recovery-code').hidden = true; draftStatus.textContent = 'Borrador eliminado del servidor.';
  } catch (error) { bannerStatus.textContent = error.message; }
};
document.querySelector('#resend-draft').onclick = async () => {
  try {
    const result = await draftRequest('/recover',{method:'POST',body:JSON.stringify({organization:form.elements.organization_name.value.trim(),email:form.elements.contact_email.value.trim()})});
    draftStatus.textContent = result.message;
  } catch (error) { draftStatus.textContent = error.message; }
};
document.querySelector('#migrate-draft').onclick = async () => {
  if (!confirm('Recuperar el borrador anterior reemplazará los datos visibles. Luego se guardará en el servidor. ¿Desea continuar?')) return;
  try {
    const key = Object.keys(localStorage).find(key => key.startsWith('hooklight_intake_draft_v1:'));
    if (!key) return;
    restoreDraft(JSON.parse(localStorage.getItem(key))); legacyDraftKey = key;
    await document.querySelector('#save-draft').onclick();
    document.querySelector('#draft-status').scrollIntoView({block:'center'});
  } catch (_) { draftStatus.textContent = 'No se pudo recuperar el borrador anterior. La copia del navegador se conserva.'; }
};
if (renewalToken) { draftControls.hidden=true; document.querySelector('#draft-introduction').hidden=true; document.querySelectorAll('.draft-policy').forEach(note=>note.hidden=true); }
else {
  inspectServerDraft();
  window.addEventListener('hashchange',()=>{
    const code=new URLSearchParams(location.hash.slice(1)).get('draft');
    if (code) inspectServerDraft(code,true);
  });
  // Read-only migration bridge. New drafts never write recipient data to localStorage.
  try { document.querySelector('#legacy-draft-banner').hidden = !Object.keys(localStorage).some(key => key.startsWith('hooklight_intake_draft_v1:')); } catch (_) {}
  try { if (!draftResumeCode && !initialDraftReference) {
    const saved = JSON.parse(sessionStorage.getItem('hooklight_pending_intake') || 'null');
    const snapshot = JSON.parse(sessionStorage.getItem('hooklight_pending_form') || 'null');
    if (snapshot) restoreDraft(snapshot);
    if (saved && snapshot && validateRecipientDuplicates() && saved.participants.every(p => ['18-25','26-35','36-45','46-55','56+'].includes(p.age))) {
      pendingPayload = saved; renderAuthorizationDocument(saved); form.classList.add('hidden'); document.querySelector('#review-screen').classList.remove('hidden');
      sessionStorage.setItem('hooklight_pending_intake',JSON.stringify(saved));
      if (snapshot) sessionStorage.setItem('hooklight_pending_form',JSON.stringify(snapshot));
    }
  } } catch (_) {}
}

async function loadInvitation() {
  if (!invitationToken || renewalToken) return;
  const banner = document.querySelector('#invitation-banner');
  const text = document.querySelector('#invitation-banner-text');
  const forget = () => { try { sessionStorage.removeItem('hooklight_intake_invitation'); } catch (_) {} };
  try {
    const response = await fetch('/intake/invitation', { cache: 'no-store', headers: { Authorization: 'Invitation ' + invitationToken } });
    if (!response.ok) {
      forget();
      text.textContent = 'Este enlace de invitación venció o fue anulado. Pedile uno nuevo a quien te lo envió; si completás el formulario igual, la solicitud llega directamente a Hooklight.';
      banner.hidden = false; return;
    }
    const data = await response.json();
    if (data.already_submitted) {
      forget();
      text.textContent = 'Este formulario ya fue enviado con esta invitación. Si necesitás corregir algo, respondé al correo que recibiste.';
      banner.hidden = false; return;
    }
    invitationAccepted = true;
    const fill = (name, value) => { const input = form.elements[name]; if (input && value && !input.value.trim()) input.value = value; };
    fill('organization_name', data.company_name);
    fill('contact_email', data.contact_email);
    text.textContent = data.partner_name
      ? 'Invitación de ' + data.partner_name + '. Completá el formulario: ' + data.partner_name + ' revisa la solicitud y la plataforma la gestiona Hooklight.'
      : 'Invitación de Hooklight. Completá el formulario y revisamos la solicitud.';
    banner.hidden = false;
  } catch (_) {
    text.textContent = 'No se pudo verificar la invitación. Revisá la conexión y recargá la página.';
    banner.hidden = false;
  }
}
loadInvitation();
