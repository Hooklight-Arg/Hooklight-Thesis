const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { token: sessionStorage.getItem('hooklight_partner_token') || '', user: null, data: null, portfolio: '', version: 0 };
const number = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 1 });
const date = new Intl.DateTimeFormat('es-AR', { day: '2-digit', month: '2-digit', timeZone: 'America/Argentina/Buenos_Aires' });
const today = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'America/Argentina/Buenos_Aires'}).format(new Date());
const E = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const N = value => value == null ? '—' : number.format(value);
const D = value => value ? date.format(new Date(value.length === 10 ? value + 'T12:00:00Z' : value)) : '—';
const pct = value => value == null ? '—' : N(value) + ' %';
const manager = () => ['partner_admin','partner_manager'].includes(state.user?.role);
const analyst = () => state.user?.role === 'partner_analyst';
const team = () => ['partner_admin','platform_admin'].includes(state.user?.role);
const nameOf = client => client.trade_name || client.legal_name;
const label = value => ({
  platform_admin:'Administrador de Hooklight', partner_admin:'Administrador', partner_manager:'Gestor', partner_analyst:'Analista',
  draft:'Borrador', contacted:'Contactado', collecting:'Relevamiento', authorization_pending:'Espera autorización',
  ready:'Listo', active:'Activo', suspended:'Suspendido', proposed:'Propuesto', trial:'Piloto', paused:'Pausado',
  closed:'Cerrado', pending:'Pendiente', approved:'Aprobada', rejected:'Rechazada', revoked:'Revocada',
  expired:'Vencida', invited:'Invitado', correction_requested:'Requiere corrección', simulator:'Simulator',
  guard:'Guard', verify:'Verify', academy:'Academy'
}[value] || value || '—');
const link = (path, text) => '<a href="#/' + E(path) + '">' + E(text) + '</a>';
const chip = (text, tone = 'neutral') => '<span class="state-chip ' + tone + '">' + E(text) + '</span>';
const action = (text, attrs, tone = 'primary') => '<button type="button" class="button ' + tone + '" ' + attrs + '>' + E(text) + '</button>';
const table = (headers, rows, title) => rows.length
  ? '<div class="table-wrap" tabindex="0" role="region" aria-label="' + E(title) + '"><table><thead><tr>' +
    headers.map(text => '<th scope="col">' + E(text) + '</th>').join('') + '</tr></thead><tbody>' +
    rows.map(row => '<tr><th scope="row">' + row[0] + '</th>' + row.slice(1).map((cell,index) => '<td data-label="' + E(headers[index+1]) + '">' + cell + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>'
  : '<p class="empty">Todavía no hay datos para mostrar.</p>';
const card = (title, body) => '<article class="panel"><h2>' + E(title) + '</h2>' + body + '</article>';
const metric = (value, title, hint = '', warn = false) => '<article class="metric"><strong>' + E(value) + '</strong><span>' + E(title) +
  '</span>' + (hint ? '<small class="' + (warn ? 'warn' : '') + '">' + E(hint) + '</small>' : '') + '</article>';
const heading = (title, control = '') => '<div class="heading"><h1>' + E(title) + '</h1>' + control + '</div>';
const requestButton = (id = '') => manager() ? action('+ Solicitar campaña', 'data-request="' + E(id) + '"') : '';
const requestState = status => status === 'pending' ? 'Esperando aprobación' : label(status);
const clientPath = client => 'clients/' + encodeURIComponent(client.id);
const setTheme = theme => {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem('hooklight_operator_theme', theme);
  $('#theme').textContent = theme === 'dark' ? 'Tema claro' : 'Tema oscuro';
};
setTheme(localStorage.getItem('hooklight_operator_theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
$('#theme').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');

async function api(path, options = {}) {
  const headers = new Headers(options.headers);
  if (state.token) headers.set('Authorization', 'Bearer ' + state.token);
  if (options.body) headers.set('Content-Type', 'application/json');
  const response = await fetch(path, {...options, headers});
  const body = await response.json();
  if (!response.ok) {
    const detail = body.detail;
    const error = new Error(typeof detail === 'string' ? detail : 'Revisá los datos e intentá otra vez.');
    error.status = response.status;
    throw error;
  }
  return body;
}

function showMessage(text, success = false) {
  $('#global-message').textContent = text;
  $('#global-message').classList.toggle('success', success);
}

function setToken(token) {
  state.token = token;
  if (token) sessionStorage.setItem('hooklight_partner_token', token);
  else sessionStorage.removeItem('hooklight_partner_token');
}

function logout() {
  setToken('');
  state.version++;
  state.user = state.data = null;
  state.portfolio = '';
  $('#app-view').hidden = true;
  $('#auth-view').hidden = false;
  all('form').forEach(form => form.reset());
  if ($('#request-dialog').open) $('#request-dialog').close();
}

const query = () => state.portfolio ? '?portfolio_id=' + encodeURIComponent(state.portfolio) : '';

async function loadSession() {
  state.user = await api('/v1/auth/me');
  const choices = await api('/v1/partner/portfolios');
  if (!choices.length) throw new Error('La cuenta no tiene una cartera Partner disponible.');
  const select = $('#partner-org');
  select.replaceChildren(...choices.map(item => new Option(item.name,item.id)));
  const preferred = new URL(location.href).searchParams.get('portfolio_id') || state.user.organization_id;
  if (choices.some(item => item.id === preferred)) select.value = preferred;
  select.disabled = choices.length === 1;
  state.portfolio = select.value;
  const identity = state.user.display_name || state.user.email;
  $('#identity').innerHTML = '<strong>' + E(identity) + '</strong>' + E(label(state.user.role));
  $('#avatar').textContent = identity.split(/[.\s@]+/).slice(0,2).map(part => part[0]?.toUpperCase() || '').join('');
  await refresh();
  $('#auth-view').hidden = true;
  $('#app-view').hidden = false;
  $('#auth-message').textContent = '';
}

async function refresh() {
  const portfolio = state.portfolio;
  const token = state.token;
  const result = await api('/v1/partner/overview' + query());
  if (portfolio !== state.portfolio || token !== state.token) return;
  state.data = result;
  $('#partner-name').textContent = result.partner.organization_name;
  $('#read-only').hidden = !result.read_only;
  $('#isolation-copy').innerHTML = '<strong>Cartera aislada</strong><br>Solo ves los clientes de ' + E(result.partner.organization_name) + '. Hooklight aprueba y lanza cada campaña.';
  all('[data-manage]').forEach(element => element.hidden = !manager());
  await route();
}

const sections = {
  overview:'Resumen', clients:'Clientes', campaigns:'Campañas', results:'Resultados', products:'Uso de productos',
  authorizations:'Autorizaciones', requests:'Solicitudes', team:'Equipo', activity:'Actividad'
};
const allowedSections = () => Object.keys(sections).filter(section =>
  (section !== 'team' || team()) && (!['authorizations','requests','activity'].includes(section) || !analyst()));

function nav(current) {
  const { clients, requests, authorizations } = state.data;
  const counts = {
    clients: clients.length, campaigns: clients.reduce((sum, c) => sum+c.campaigns.length,0),
    requests: requests.filter(item => item.state === 'pending').length,
    authorizations: authorizations.filter(item => item.status === 'pending').length
  };
  const keys = allowedSections();
  const group = (title, names) => {
    const entries = names.filter(key => keys.includes(key));
    return entries.length ? '<p class="nav-group">' + title + '</p>' + entries.map(key =>
      '<a class="nav-item" href="#/' + key + '"' + (current === key ? ' aria-current="page"' : '') + '>' +
      sections[key] + (Object.hasOwn(counts,key) ? '<span class="nav-count">' + N(counts[key]) + '</span>' : '') + '</a>').join('') : '';
  };
  $('#partner-navigation').innerHTML = group('CARTERA', ['overview','clients','campaigns','results','products']) +
    group('GESTIÓN', ['authorizations','requests','team','activity']);
  $('#mobile-section').replaceChildren(...keys.map(key => new Option(sections[key],key)));
  $('#mobile-section').value = current;
}

const expiringDays = client => client.simulator_valid_until
  ? Math.round((Date.parse(client.simulator_valid_until) - Date.parse(today())) / 86400000) : null;
const expiring = client => expiringDays(client) != null && expiringDays(client) >= 0 && expiringDays(client) <= 30;
function clientStatus(client) {
  if (!analyst() && expiring(client)) return chip('Autorización por vencer','warning');
  if (client.campaigns.some(c => c.state === 'running')) return chip('Campaña en curso','accent');
  if (client.onboarding_status === 'active') return chip('Al día','success');
  return chip(label(client.onboarding_status));
}
const lastClosed = client => client.campaigns.find(campaign => campaign.state === 'completed');

function clientTable(clients) {
  return table(['CLIENTE','PLAN','ÚLTIMA CAMPAÑA','CLIC','ESTADO'], clients.map(client => {
    const latest = client.campaigns.find(row => row.state === 'running') || lastClosed(client) || client.campaigns[0];
    const rate = latest?.click_rate;
    return [link(clientPath(client),nameOf(client)),E(client.plan || '—'),
      latest ? window.HooklightCampaignStatus(latest.state,E) + '<small class="meta">' + D(latest.date) + '</small>' : 'Sin campañas',
      rate == null ? (latest?.state === 'running' ? 'Al cerrar' : '—') : '<span class="bar" aria-hidden="true"><i style="width:' + Number(rate) + '%"></i></span>' + pct(rate),
      clientStatus(client)];
  }), 'Clientes de la cartera');
}

function overview() {
  const {clients,metrics,requests} = state.data;
  const expires = analyst() ? [] : clients.filter(expiring).sort((a,b) => expiringDays(a)-expiringDays(b));
  const active = clients.filter(client => client.onboarding_status === 'active');
  $('#metrics').innerHTML = [
    metric(N(metrics.active_clients),'Clientes activos', !analyst() && active.length && active.every(c => c.simulator_valid_until) ? 'Todos con autorización vigente' : ''),
    metric(N(metrics.running),'Campañas en curso', N(metrics.preparation) + ' en preparación'),
    metric(pct(metrics.click_rate),'Clic promedio de la cartera',metrics.click_delta == null ? '' : (metrics.click_delta > 0 ? '+' : '') + N(metrics.click_delta) + ' pts vs. ciclo anterior'),
    metric(N(metrics.analyses),'Análisis de Guard y Verify','Últimos 30 días'),
    analyst() ? '' : metric(N(expires.length),'Autorizaciones por vencer',expires.length ? 'Próxima: ' + D(expires[0].simulator_valid_until) : '',true)
  ].join('');
  $('#overview-clients').innerHTML = clientTable(clients);
  const attention = expires.map(c => ['warning',link(clientPath(c)+'/authorizations',nameOf(c)) + ' · La autorización de Simulator vence el ' + D(c.simulator_valid_until) + '.'])
    .concat(requests.filter(item => item.state === 'pending').map(item => ['accent',link('requests',item.title) + ' · Esperando aprobación de Hooklight.']))
    .concat(clients.filter(c => c.campaigns.some(campaign => campaign.report_ready)).map(c => ['success',link(clientPath(c),nameOf(c)) + ' · Informe de resultados disponible.']));
  $('#attention').innerHTML = (attention.length ? '<ul class="attention-list">' + attention.slice(0,7).map(([tone,text]) => '<li data-tone="' + tone + '"><span>' + text + '</span></li>').join('') + '</ul>'
    : '<p class="empty">No hay asuntos para atender.</p>') +
    (manager() ? '<div class="form-actions">' + requestButton() + '<a class="button secondary" href="#/authorizations">Registrar autorización</a></div>' : '');
}

function campaignTable(clients, onlyCompleted = false, requests = []) {
  const campaigns = clients.flatMap(c => c.campaigns.filter(row => !onlyCompleted || row.state === 'completed').map(row => ({...row,client:c})));
  const items = campaigns.map(campaign => {
    const period = campaign.start_date ? D(campaign.start_date) + ' – ' + D(campaign.end_date) : D(campaign.date);
    return [E(campaign.name), ...(clients.length === 1 ? [] : [E(nameOf(campaign.client))]), E(period), pct(campaign.click_rate), window.HooklightCampaignStatus(campaign.state,E),
      campaign.report_ready ? action('Ver informe', 'data-report="' + E(campaign.id) + '" data-client="' + E(campaign.client.id) + '"','quiet') : ''];
  });
  requests.forEach(item => {
    const c = clients.find(client => client.id === item.client_id);
    if (c) items.push([E(item.title), ...(clients.length === 1 ? [] : [E(nameOf(c))]), 'Pedida ' + D(item.created_at), '—',
      item.state === 'pending' ? window.HooklightCampaignStatus('request_pending', E) : chip(requestState(item.state)), '']);
  });
  return table(['CAMPAÑA',...(clients.length === 1 ? [] : ['CLIENTE']),'PERÍODO','CLIC','ESTADO','INFORME'],items,'Campañas de la cartera');
}

function productTable(clients) {
  return table(['CLIENTE','GUARD','VERIFY','ACADEMY'],clients.map(c => [link(clientPath(c)+'/products',nameOf(c)),N(c.usage.guard),N(c.usage.verify),N(c.usage.academy)]),'Uso de productos');
}

function authorizationsTable(items) {
  return table(['CLIENTE','PRODUCTO','RESPONSABLE','ESTADO','VIGENCIA','EVIDENCIA'],items.map(a => [
    E(a.client_name), E(label(a.product_code)), E(a.authority_name),chip(label(a.status),a.status==='approved'?'success':'neutral'),
    D(a.valid_from)+' – '+D(a.valid_until),E(a.evidence_reference||'—')
  ]),'Autorizaciones por producto');
}

function renderTeam() {
  $('#team-list').innerHTML = card('Equipo',table(['NOMBRE','CORREO','ROL','ESTADO'],state.data.team.map(m => [
    E(m.display_name),E(m.email),E(label(m.role)),chip(label(m.status),m.status==='active'?'success':'neutral')
  ]),'Equipo de la cartera'));
}

function clientProducts(client) {
  const rows = ['simulator','guard','verify','academy'].map(code => {
    const p = client.products.find(item => item.product_code === code);
    const count = code === 'simulator' ? client.campaigns.length : client.usage[code];
    return [E(label(code)),N(count),chip(label(p?.status),p?.status==='active'?'success':'neutral')];
  });
  return table(['PRODUCTO','USO','ESTADO'],rows,'Uso de productos del cliente') +
    '<p class="meta">Conteos agregados de los últimos 30 días para Guard, Verify y Academy.</p>';
}

const tabs = {results:'Resultados',campaigns:'Campañas',products:'Productos',authorizations:'Autorizaciones',data:'Datos'};
const allowedTabs = () => Object.keys(tabs).filter(tab => !analyst() || tab !== 'authorizations');
function renderClient({client,requests,authorizations}, tab) {
  const latest = lastClosed(client);
  const first = client.campaigns.filter(c => c.click_rate != null).at(-1);
  const delta = latest?.click_rate != null && first && first !== latest ? latest.click_rate-first.click_rate : null;
  const report = '<div class="metric-grid client-metrics">' +
    metric(N(latest?.participants),'Participantes únicos') +
    metric(pct(latest?.click_rate),'Hicieron clic',delta == null ? '' : N(delta) + ' pts vs. primera campaña') +
    metric(latest?.median == null ? '—' : N(latest.median/60)+' min','Mediana apertura → clic') +
    metric(client.usage.academy_active ? pct(client.usage.academy*100/client.usage.academy_active) : '—','Completaron Academy',
      client.usage.academy_active ? N(client.usage.academy)+' de '+N(client.usage.academy_active)+' personas activas en Academy' : '') +
    '</div><div class="two-column">' + card('Campañas del cliente',campaignTable([client],false,requests)) +
    card('Uso de productos (30 días)',clientProducts(client)) + '</div>';
  const fields = [['contact_name','Nombre del contacto'],['contact_email','Correo de contacto'],['contact_phone','Teléfono'],['notes','Notas']];
  const clientData = '<p><strong>' + E(client.legal_name) + '</strong> · ' + E(client.industry) + '</p>' +
    (manager() ? '<form id="client-data-form" class="form-grid" data-client="' + E(client.id) + '">' +
      fields.map(([field,text]) => '<label>' + text + '<input name="' + field + '" value="' + E(client[field]) + '" ' + (field==='contact_name'||field==='contact_email'?'required':'') + '></label>').join('') +
      '<button class="button primary" type="submit">Guardar datos</button></form>' :
      (analyst() ? '' : fields.map(([field,text]) => '<p><strong>' + text + '</strong> ' + E(client[field] || '—') + '</p>').join('')));
  const body = {results:report,campaigns:card('Campañas del cliente',campaignTable([client],false,requests)),
    products:card('Uso de productos (30 días)',clientProducts(client) + (manager() ? productForm(client) : '')),
    authorizations:card('Autorizaciones del cliente',authorizationsTable(authorizations)),
    data:card('Datos del cliente',clientData + (manager() ? onboardingForm(client) : ''))};
  $('#section-client').innerHTML = '<p class="breadcrumb">' + link('clients','Clientes') + ' › ' + E(nameOf(client)) +
    '</p><div class="heading"><div><h1>' + E(nameOf(client)) + '</h1>' + clientStatus(client) + '</div>' + requestButton(client.id) +
    '</div><nav class="tabs" aria-label="Detalle del cliente">' + allowedTabs().map(key => '<a href="#/' + clientPath(client) + '/' + key +
      '"' + (tab===key?' aria-current="page"':'') + '>' + tabs[key] + '</a>').join('') + '</nav>' + body[tab];
}

function onboardingForm(client) {
  const options = ['draft','contacted','collecting','authorization_pending','ready','active','suspended'].map(v =>
    '<option value="' + v + '"' + (client.onboarding_status===v?' selected':'') + '>' + E(label(v)) + '</option>').join('');
  return '<form class="form-grid" data-onboarding="' + E(client.id) + '"><label>Estado del cliente<select name="status">' + options +
    '</select></label><div class="form-actions"><button class="button secondary" type="submit">Actualizar estado</button></div></form>';
}

function productForm(client) {
  return '<h3>Estado comercial</h3>' + ['simulator','guard','verify','academy'].map(code => {
    const current = client.products.find(p => p.product_code === code)?.status;
    const options = ['proposed','trial','active','paused','closed'].map(v => '<option value="' + v + '"' + (current===v?' selected':'') + '>' + E(label(v)) + '</option>').join('');
    return '<form class="form-grid" data-product="' + code + '" data-client="' + E(client.id) + '"><label>' + E(label(code)) +
      '<select name="status">' + options + '</select></label><div class="form-actions"><button class="button secondary" type="submit">Guardar estado</button></div></form>';
  }).join('');
}

function blocked(section, text) {
  const root = $('#section-'+section);
  root.innerHTML = heading('Acceso no disponible') + card('No se pudo abrir esta vista','<p>' + E(text) + '</p>' + link('overview','Volver al resumen'));
}

async function route() {
  if (!state.data) return;
  const revision = ++state.version;
  const [view, id, tab = 'results'] = location.hash.slice(2).split('/');
  const current = view === 'clients' && id ? 'client' : view || 'overview';
  const allowed = allowedSections().includes(view || 'overview');
  const panel = allowed ? current : 'client';
  all('.section').forEach(node => node.classList.toggle('active',node.id === 'section-' + panel));
  nav(current === 'client' ? 'clients' : current);
  if (!allowed) { blocked(panel,'Tu rol no tiene acceso a esta sección.'); return; }
  const {clients,requests,authorizations} = state.data;
  const root = $('#section-'+panel);
  if (panel === 'overview') overview();
  if (panel === 'clients') $('#client-list').innerHTML = clientTable(clients);
  if (panel === 'campaigns') root.innerHTML = heading('Campañas',requestButton()) + card('Campañas de la cartera',campaignTable(clients,false,requests));
  if (panel === 'results') root.innerHTML = heading('Resultados') + card('Resultados por campaña',campaignTable(clients,true));
  if (panel === 'products') root.innerHTML = heading('Uso de productos') + card('Últimos 30 días',productTable(clients));
  if (panel === 'requests') root.innerHTML = heading('Solicitudes',requestButton()) + card('Solicitudes de campaña',table(
    ['SOLICITUD','CLIENTE','FECHA','ESTADO'],requests.map(item => [E(item.title),E(nameOf(clients.find(c => c.id === item.client_id) || {})),D(item.created_at),chip(requestState(item.state))]),'Solicitudes de campaña'));
  if (panel === 'team') renderTeam();
  if (panel === 'authorizations') {
    $('#authorization-list').innerHTML = card('Autorizaciones de la cartera',authorizationsTable(authorizations));
    $('#authorization-form [name=client_id]').replaceChildren(...clients.map(c => new Option(nameOf(c),c.id)));
  }
  if (panel === 'client' || panel === 'activity') {
    root.textContent = 'Cargando…';
    try {
      if (panel === 'client') {
        if (!allowedTabs().includes(tab)) { blocked(panel,'Tu rol no tiene acceso a esta pestaña.'); return; }
        const data = await api('/v1/partner/organizations/' + encodeURIComponent(id) + query());
        if (revision === state.version) renderClient(data,tab);
      } else {
        const {items} = await api('/v1/partner/activity'+query());
        const verbs = {'partner.client.created':'Cliente registrado','partner.client.updated':'Datos actualizados',
          'partner.onboarding.updated':'Estado de cliente actualizado','partner.product.updated':'Producto actualizado',
          'partner.authorization.recorded':'Autorización registrada','partner.team.updated':'Equipo actualizado',
          'partner.organization.linked':'Organización vinculada','partner.campaign.requested':'Campaña solicitada',
          campaign_created:'Campaña creada',campaign_activated:'Campaña activada',campaign_deactivated:'Campaña detenida',
          campaign_results_closed_successfully:'Resultados cerrados'};
        if (revision === state.version) root.innerHTML = heading('Actividad') + card('Actividad de la cartera',table(
          ['ACCIÓN','CLIENTE','ROL','FECHA'],items.map(item => [E(verbs[item.action] || 'Cambio registrado'),E(item.client_name||'—'),
            E(label(item.actor_role)),D(item.occurred_at)]),'Actividad de la cartera'));
      }
    } catch (error) { if (revision === state.version) blocked(panel,error.message); }
  }
}

function formData(form) {
  return Object.fromEntries([...new FormData(form)].map(([key,value]) => [key,value.trim() || null]));
}

async function mutate(form, path, method, body) {
  const button = $('button[type=submit],button:not([type])',form);
  button.disabled = true;
  try {
    await api(path,{method,body:JSON.stringify(body)});
    if (form.id && ['client-form','authorization-form','team-form'].includes(form.id)) {
      form.reset();
      form.hidden = true;
    }
    await refresh();
    showMessage('Cambios guardados.',true);
  } catch (error) { showMessage(error.message); }
  finally { button.disabled = false; }
}

$('#app-view').addEventListener('submit',event => {
  const form = event.target;
  event.preventDefault();
  if (!manager()) return;
  const body = formData(form);
  if (form.id==='client-form') return mutate(form,'/v1/partner/organizations','POST',body);
  if (form.id==='team-form') return mutate(form,'/v1/partner/team','PUT',body);
  if (form.id==='authorization-form') {
    const {client_id,...authorization} = body;
    return mutate(form,'/v1/partner/organizations/'+encodeURIComponent(client_id)+'/authorizations','POST',authorization);
  }
  const id = encodeURIComponent(form.dataset.client || form.dataset.onboarding);
  if (form.id==='client-data-form') return mutate(form,'/v1/partner/organizations/'+id+'/data','PATCH',body);
  if (form.dataset.onboarding) return mutate(form,'/v1/partner/organizations/'+id+'/onboarding','PATCH',body);
  if (form.dataset.product) return mutate(form,'/v1/partner/organizations/'+id+'/products','PUT',{...body,product_code:form.dataset.product});
});

const dialog = $('#request-dialog');
const form = $('#request-form');
let pendingRequest;
function openRequest(id) {
  form.reset();
  pendingRequest = null;
  const candidates = state.data.clients.filter(c => c.simulator_valid_until);
  form.elements.client_id.replaceChildren(...candidates.map(c => new Option(nameOf(c),c.id)));
  if (candidates.some(c => c.id === id)) form.elements.client_id.value = id;
  form.elements.start_date.min = form.elements.end_date.min = today();
  $('[type=submit]',form).disabled = !candidates.length;
  $('#request-message').textContent = candidates.length ? '' : 'Registrá una autorización vigente de Simulator para el cliente.';
  dialog.showModal();
}
$('#cancel-request').onclick = () => dialog.close();
form.onsubmit = async event => {
  event.preventDefault();
  if (!manager()) return;
  const {client_id,...body} = formData(form);
  body.objective ||= '';
  const fingerprint = JSON.stringify([client_id,body]);
  if (pendingRequest?.fingerprint !== fingerprint) pendingRequest = {fingerprint,key:crypto.randomUUID()};
  const button = $('[type=submit]',form);
  button.disabled = true;
  try {
    await api('/v1/partner/organizations/'+encodeURIComponent(client_id)+'/requests',{
      method:'POST',body:JSON.stringify({...body,idempotency_key:pendingRequest.key})
    });
    dialog.close();
    location.hash = '#/requests';
    await refresh();
    showMessage('Solicitud registrada. Esperando aprobación de Hooklight.',true);
  } catch (error) { $('#request-message').textContent = error.message; }
  finally { button.disabled = false; }
};

async function downloadReport(button) {
  const params = new URLSearchParams({campaign_id:button.dataset.report,portfolio_id:state.portfolio});
  const response = await fetch('/v1/partner/organizations/'+encodeURIComponent(button.dataset.client)+'/report?'+params,
    {headers:{Authorization:'Bearer '+state.token}});
  if (!response.ok) throw new Error('El informe no está disponible.');
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'hooklight-informe.pdf';
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$('#app-view').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.toggle && manager()) {
    const target = document.getElementById(button.dataset.toggle);
    target.hidden = !target.hidden;
    if (!target.hidden) $('input,select',target)?.focus();
  }
  if (button.dataset.cancel) {
    document.getElementById(button.dataset.cancel).hidden = true;
    $('[data-toggle="'+button.dataset.cancel+'"]')?.focus();
  }
  if (Object.hasOwn(button.dataset,'request') && manager()) openRequest(button.dataset.request);
  if (button.dataset.report) downloadReport(button).catch(error => showMessage(error.message));
});
$('#login-form').onsubmit = async event => {
  event.preventDefault();
  const button = $('button',event.currentTarget);
  button.disabled = true;
  try {
    const response = await api('/v1/auth/local-login',{method:'POST',body:JSON.stringify({
      email:$('#login-email').value.trim(),password:$('#login-password').value,context:'auto'
    })});
    setToken(response.access_token);
    await loadSession();
  } catch (error) { logout(); $('#auth-message').textContent = error.message; }
  finally { button.disabled = false; $('#login-password').value = ''; }
};
$('#token-form').onsubmit = async event => {
  event.preventDefault();
  setToken($('#technical-token').value.trim());
  $('#technical-token').value = '';
  try { await loadSession(); } catch (error) { logout(); $('#auth-message').textContent = error.message; }
};
$('#logout').onclick = logout;
$('#partner-org').onchange = async event => {
  state.portfolio = event.target.value;
  state.data = null;
  state.version++;
  all('.section').forEach(node => node.classList.remove('active'));
  location.hash = '#/overview';
  try { await refresh(); } catch (error) { showMessage(error.message); }
};
$('#mobile-section').onchange = event => { location.hash = '#/' + event.target.value; };
window.addEventListener('hashchange',() => {
  if (!location.hash.startsWith('#/')) return;
  showMessage('');
  route().then(() => { if (state.data) $('#main-content').focus(); });
});
api('/v1/auth/capabilities').then(result => {
  $('#technical-access').hidden = !result.technical_token_enabled;
  $('#login-form').hidden = !result.local_login_enabled;
  $('#initial-password-label').hidden = !result.local_login_enabled;
  if (result.oidc_enabled) {
    const anchor = document.createElement('a');
    anchor.href = '/operator/';
    anchor.textContent = 'Ingresar desde Hooklight';
    $('.auth-card').append(anchor);
  }
}).catch(() => {});
if (state.token) loadSession().catch(error => { logout(); $('#auth-message').textContent = error.message; });
