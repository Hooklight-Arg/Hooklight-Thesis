const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { token: sessionStorage.getItem('hooklight_partner_token') || '', user: null, data: null, portfolio: '', version: 0 };
const number = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 2 });
const date = new Intl.DateTimeFormat('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'America/Argentina/Buenos_Aires' });
const today = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'America/Argentina/Buenos_Aires'}).format(new Date());
const E = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const N = value => value == null ? '—' : number.format(value);
const D = value => value ? date.format(new Date(value.length === 10 ? value + 'T12:00:00Z' : value)) : '—';
const pct = value => value == null ? '—' : N(value) + ' %';
const manager = () => Boolean(state.data?.capabilities?.manage);
const analyst = () => state.user?.role === 'partner_analyst';
const team = () => Boolean(state.data?.capabilities?.team);
const nameOf = client => client.trade_name || client.legal_name;
const initials = name => String(name || '').trim().split(/\s+/).slice(0,2).map(part => part[0]?.toUpperCase() || '').join('');
const visualPaths = {
  overview:'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  clients:'M3 21h18M5 21V8l7-5 7 5v13M9 21v-5h6v5', campaigns:'M5 21V4M5 4h11l-2 4 2 4H5',
  results:'M4 20V11M10 20V5M16 20v-6M3 20h18', products:'M12 3l7 3v6c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6z',
  authorizations:'M6 5h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM8 12l2.5 2.5L16 9',
  requests:'M4 13l2.5-7h11L20 13v6H4zM4 13h4.5l1.5 2.5h4l1.5-2.5H20',
  team:'M8 5a3 3 0 1 0 0 6 3 3 0 0 0 0-6M2 20c0-7 12-7 12 0M16 6a3 3 0 1 1 0 6M16 15c4 0 6 2 6 5',
  activity:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7.5V12l3 2',
  metrics:'M4 20V11M10 20V5M16 20v-6M3 20h18', account:'M8 5a4 4 0 1 0 8 0 4 4 0 0 0-8 0M4 20c0-8 16-8 16 0', profile:'M4 21V6h16v15M8 10h8M8 14h8',
  home:'m3 11 9-7 9 7M6 10v10h12V10', lock:'M5 11h14v9H5zM8 11V8a4 4 0 0 1 8 0v3',
  report:'M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6', pulse:'M3 12h4l2.5-6 4 12 2.5-6H21',
  plus:'M12 5v14M5 12h14', moon:'M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z',
  sun:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11 1.5 1.5m0-14-1.5 1.5m-11 11L5 19'
};
const icon = name => '<svg class="visual-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="' + (visualPaths[name] || visualPaths.profile) + '"/></svg>';
const metricIcons = {
  'Clientes activos':'clients','Campañas en curso':'campaigns','Clic promedio de la cartera':'results',
  'Análisis de Guard y Verify':'pulse','Autorizaciones por vencer':'authorizations','Autorizaciones vigentes':'authorizations','Participantes únicos':'team',
  'Hicieron clic':'results','Mediana apertura → clic':'activity','Completaron Academy':'authorizations'
};
const clientName = (client,path) => '<span class="client-identity"><span class="client-initials" aria-hidden="true">' +
  E(initials(nameOf(client))) + '</span><span>' + link(path,nameOf(client)) + '<small class="meta">' +
  E([client.industry,client.city || client.locality].filter(Boolean).join(' · ')) + '</small></span></span>';
const label = value => ({
  platform_admin:'Administrador de Hooklight', partner_admin:'Administrador', partner_manager:'Gestor', partner_analyst:'Analista',
  draft:'Borrador', contacted:'Contactado', collecting:'Relevamiento', authorization_pending:'Espera autorización',
  ready:'Listo', active:'Activo', suspended:'Suspendido', proposed:'Propuesto', trial:'Piloto', paused:'Pausado',
  closed:'Cerrado', pending:'Pendiente', approved:'Aprobada', rejected:'Rechazada', revoked:'Revocada',
  expired:'Vencida', invited:'Invitado', correction_requested:'Requiere corrección', simulator:'Simulator',
  guard:'Guard', verify:'Verify', academy:'Academy', baja:'Baja', media:'Media', alta:'Alta', medio:'Medio'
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
const metric = (value, title, hint = '', warn = false) => '<article class="metric"><div class="metric-label"><span class="metric-icon">' +
  icon(metricIcons[title] || 'pulse') + '</span>' + E(title) + '</div><strong>' + E(value) + '</strong>' +
  (hint ? '<small class="metric-pill' + (warn ? ' warn' : '') + '">' + E(hint) + '</small>' : '') + '</article>';
const heading = (title, control = '') => '<div class="heading"><h1>' + E(title) + '</h1>' + control + '</div>';
const requestButton = (id = '') => manager() ? '<button type="button" class="button primary" data-request="' + E(id) + '">' + icon('plus') + 'Solicitar campaña</button>' : '';
const requestState = status => status === 'pending' ? 'Esperando aprobación' : label(status);
const clientPath = client => 'clients/' + encodeURIComponent(client.id);
const setTheme = theme => {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem('hooklight_partner_theme', theme);
  const button = $('#theme');
  const target = theme === 'dark' ? 'claro' : 'oscuro';
  button.setAttribute('aria-label', 'Activar tema '+target);
  button.title = 'Activar tema '+target;
  button.innerHTML = icon(theme === 'dark' ? 'sun' : 'moon');
};
setTheme(localStorage.getItem('hooklight_partner_theme') === 'dark' ? 'dark' : 'light');
$('#theme').onclick = () => {
  setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  setAccountMenu(false, true);
};
const hideLoginPassword = bindPasswordVisibility($('#login-password'), $('#toggle-login-password'));
const LOGIN_PATHS = ['/v1/auth/local-login', '/v1/auth/partner-login', '/v1/auth/exchange'];
const PROVIDER_NAMES = {google:'Google', microsoft:'Microsoft', apple:'Apple'};
const OIDC_KEYS = ['hooklight_partner_oidc_state', 'hooklight_partner_oidc_verifier'];
const providerName = () => PROVIDER_NAMES[state.auth?.operator_identity_provider] || '';

async function api(path, options = {}, {raw = false} = {}) {
  const headers = new Headers(options.headers);
  const token = state.token;
  if (token) headers.set('Authorization', 'Bearer ' + token);
  if (options.body) headers.set('Content-Type', 'application/json');
  const response = await fetch(path, {...options, headers});
  if (response.status === 401 && token && token === state.token && !LOGIN_PATHS.includes(path)) {
    expireSession();
  }
  if (raw && response.ok) return response;
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const error = new Error(typeof detail === 'string' ? detail : 'Revisá los datos e intentá otra vez.');
    error.status = response.status;
    throw error;
  }
  return body;
}

function expireSession() {
  const message = 'La sesión venció. Volvé a ingresar';
  logout();
  $('#auth-message').textContent = message;
  $('#login-email').focus();
  throw new Error(message);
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
  setAccountMenu(false);
  setNotifications(false);
  partnerSearch.reset();
  directory.reset();
  companyInvitations.reset();
  $('#partner-search').replaceChildren();
  campaignDetail.reset();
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
const searchText = value => String(value || '').normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('es-AR');
const partnerSearch = createHooklightSearch({
  context:()=>state, escapeHtml:E, portfolio:()=>state.portfolio
});

async function loadSession() {
  state.user = await api('/v1/auth/me');
  const choices = await api('/v1/partner/portfolios');
  if (!choices.length && state.user.role !== 'platform_admin')
    throw new Error('Tu cuenta todavía no está asociada a ningún Partner. Pedile acceso al administrador de tu empresa.');
  // Hooklight entra igual aunque todavía no haya Partners: ve el panel vacío y cómo dar de alta el primero.
  const empty = !choices.length;
  $('#app-view').classList.toggle('partner-empty', empty);
  if (empty) {
    state.portfolio = '';
    state.data = null;
    state.hasPersonalAccount = false;
    state.displayName = state.user.display_name === state.user.email ? '' : (state.user.display_name || '');
    $('#account-identity').innerHTML = (state.displayName ? '<strong>'+E(state.displayName)+'</strong>' : '')+
      '<span>'+E(state.user.email)+'</span><span class="account-role">'+E(label(state.user.role))+'</span>';
    $('#avatar').textContent = Array.from((state.displayName || state.user.email).trim())[0]?.toLocaleUpperCase('es-AR') || 'P';
    $('#account-link').hidden = true;
    $('#password-link').hidden = true;
    $('#portfolio-name').textContent = 'Partner';
    all('.section').forEach(node => node.classList.toggle('active', node.id === 'section-empty'));
    $('#auth-view').hidden = true;
    $('#app-view').hidden = false;
    $('#auth-message').textContent = '';
    return;
  }
  const select = $('#partner-org');
  select.replaceChildren(...choices.map(item => new Option(item.name,item.id)));
  const preferred = new URL(location.href).searchParams.get('portfolio_id') || state.user.organization_id;
  if (choices.some(item => item.id === preferred)) select.value = preferred;
  select.disabled = choices.length === 1;
  $('#partner-org-label').hidden = state.user.role !== 'platform_admin';
  state.portfolio = select.value;
  const account = state.user.role === 'platform_admin' ? null : await api('/v1/partner/account').catch(error => {
    if (error.status !== 403) throw error;
    return null;
  });
  const name = account?.name || state.user.display_name || '';
  state.displayName = name === state.user.email ? '' : name;
  $('#account-identity').innerHTML = (state.displayName ? '<strong>'+E(state.displayName)+'</strong>' : '')+
    '<span>'+E(state.user.email)+'</span><span class="account-role">'+E(label(state.user.role))+'</span>';
  $('#avatar').textContent = Array.from((state.displayName || state.user.email).trim())[0]?.toLocaleUpperCase('es-AR') || 'P';
  state.hasPersonalAccount = Boolean(account);
  $('#account-link').hidden = !account;
  $('#password-link').hidden = !account?.password_editable;
  await refresh();
  $('#auth-view').hidden = true;
  $('#app-view').hidden = false;
  $('#auth-message').textContent = '';
}

async function refresh() {
  const portfolio = state.portfolio;
  const token = state.token;
  const commercial = await api('/v1/partner/commercial' + query());
  if (portfolio !== state.portfolio || token !== state.token) return;
  state.referred = commercial?.partner_type === 'referred';
  let result;
  if (state.referred) {
    const {details} = await api('/v1/partner/profile' + query());
    result = {partner:{organization_name:details.legal_name || $('#partner-org').selectedOptions[0].textContent,logo:details.logo},
      clients:[],requests:[],authorizations:[],read_only:false,commercial,
      capabilities:{manage:false,team:false,create_client:false,edit_profile:['platform_admin','partner_admin'].includes(state.user.role)}};
  } else result = await api('/v1/partner/overview' + query());
  if (portfolio !== state.portfolio || token !== state.token) return;
  state.data = result;
  $('#portfolio-name').textContent = result.partner.organization_name;
  const logo = result.partner.logo;
  if (logo) {
    const image = document.createElement('img');
    image.src = logo;
    image.alt = '';
    $('#portfolio-mark').replaceChildren(image);
  } else {
    $('#portfolio-mark').textContent = initials(result.partner.organization_name);
  }
  const firstName = state.displayName?.trim().split(/\s+/)[0];
  $('#partner-name').textContent = firstName ? 'Buen día, ' + firstName : 'Buen día';
  $('#portfolio-initials').textContent = initials(result.partner.organization_name);
  $('#read-only').hidden = !result.read_only;
  all('[data-manage]').forEach(element => {
    element.hidden = !manager() || (element.dataset.requiresLocal !== undefined && !result.capabilities.create_client);
  });
  $('#partner-search').hidden = state.referred;
  if (!state.referred && !$('#partner-search input')) partnerSearch.mount($('#partner-search'));
  renderPartnerNotices();
  await route();
}

const sections = {
  overview:'Inicio', clients:'Empresas', campaigns:'Campañas', results:'Resultados',
  requests:'Pendientes', team:'Equipo', activity:'Actividad',
  account:'Mi cuenta', profile:'Datos de la empresa', metrics:'Métricas', referrals:'Referidos'
};
const allowedSections = () => (state.referred ? ['referrals','profile','account'] : Object.keys(sections)).filter(section =>
  (section !== 'account' || state.hasPersonalAccount) && (section !== 'team' || team()) && (!['authorizations','requests','activity'].includes(section) || !analyst()));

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
    return entries.length ? (title ? '<p class="nav-group">' + title + '</p>' : '') + entries.map(key =>
      '<a class="nav-item" href="#/' + key + '"' + (current === key ? ' aria-current="page"' : '') + '>' +
      icon(key) + '<span class="nav-label">' + sections[key] + '</span>' + (Object.hasOwn(counts,key) ? '<span class="nav-count">' + N(counts[key]) + '</span>' : '') + '</a>').join('') : '';
  };
  $('#partner-navigation').innerHTML = state.referred ? group('', ['referrals','profile','account']) : group('', ['overview']) +
    group('GESTIÓN', ['clients','campaigns','requests','activity']) +
    group('HERRAMIENTAS', ['metrics']) + group('COMERCIAL', ['referrals']) + group('ADMINISTRACIÓN', ['team']);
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

const preparationStates = ['pending','draft','approved','scheduled'];
const directory = createOrganizationDirectory({
  context:()=>({...state,user:{...state.user,organization_id:state.portfolio}}),
  escapeHtml:E, onError:error=>showMessage(error.message),
  portfolio:params=>{
    const term = searchText(params.get('search'));
    const industries = params.getAll('industries');
    const states = params.getAll('campaign_states');
    const offset = Number(params.get('offset'));
    const limit = Number(params.get('limit'));
    const clients = state.data.clients;
    const rows = clients.filter(client=>
      (searchText(nameOf(client)).includes(term) || searchText(client.legal_name).includes(term))
      && (!industries.length || industries.includes(client.industry))
      && (!states.length || client.campaigns.some(c=>states.includes(c.state)) || (!client.campaigns.length && states.includes('none')))
      && (!params.get('locality') || params.get('locality') === client.locality)
      && (params.get('needs_attention') !== 'true' || expiring(client) || client.pending_authorizations > 0)
    ).map(client=>{
      const count = states=>client.campaigns.filter(campaign=>states.includes(campaign.state)).length;
      return {id:client.id,name:nameOf(client),industry:client.industry,created_at:client.created_at,
        campaigns:client.campaigns.length,running_campaigns:count(['running']),preparation_campaigns:count(preparationStates),
        completed_campaigns:count(['completed']),cancelled_campaigns:count(['cancelled']),
        status_label:label(client.onboarding_status)};
    });
    const sort = params.get('sort');
    const compare = {
      name_desc:(a,b)=>b.name.localeCompare(a.name,'es-AR'),
      newest:(a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at),
      oldest:(a,b)=>Date.parse(a.created_at)-Date.parse(b.created_at),
      campaigns_desc:(a,b)=>b.campaigns-a.campaigns,
      campaigns_asc:(a,b)=>a.campaigns-b.campaigns
    }[sort];
    rows.sort((a,b)=>compare?.(a,b) || a.name.localeCompare(b.name,'es-AR') || a.id.localeCompare(b.id));
    return {items:rows.slice(offset,offset+limit),matched_total:rows.length,
      industries:[...new Set(clients.map(client=>client.industry).filter(Boolean))].sort(),
      can_view_pending:!analyst(),can_manage:false};
  }
});

function pendingGroups() {
  const expires = analyst() ? [] : state.data.clients.filter(expiring).filter(client=>client.show_reminders !== false);
  const requests = state.data.requests.filter(item=>item.state === 'pending' || item.state === 'correction_requested');
  const plans = requests.filter(item=>item.request_type === 'partner_plan');
  return [
    {count:requests.length-plans.length, single:'Solicitud pendiente', plural:'Solicitudes pendientes', path:'requests', icon:'requests',
      stamp:requests.find(item=>item.request_type!=='partner_plan')?.created_at},
    {count:plans.length, single:'Cambio de plan esperando aprobación', plural:'Cambios de plan esperando aprobación', path:'requests', icon:'requests',
      stamp:plans[0]?.created_at},
    {count:expires.length, single:'Autorización por vencer', plural:'Autorizaciones por vencer', path:expires.length?clientPath(expires[0])+'/authorizations':'overview', icon:'authorizations',
      expiresIn:expires.length?Math.min(...expires.map(expiringDays)):null,
      detail:expires.map(client=>nameOf(client)+' · vence el '+D(client.simulator_valid_until)).join(' · ')}
  ].filter(group=>group.count);
}

const partnerNotificationList=createNotificationList($('#partner-notification-list'),E,{productFilters:false});

function renderPartnerNotices(quotaNotices = []) {
  const groups = pendingGroups();
  const total = groups.reduce((sum,group)=>sum+group.count,0)+quotaNotices.length;
  $('#notification-count').textContent = N(total);
  $('#notification-count').hidden = !total;
  const rows = groups.map(group=>{
    const age=group.stamp?Math.max(0,Math.floor((Date.now()-Date.parse(group.stamp))/86400000)):null;
    const timing=group.expiresIn==null?(age==null?'':age===0?'Hoy':age===1?'Hace 1 día':'Hace '+N(age)+' días'):
      group.expiresIn===0?'Vence hoy':'Vence en '+N(group.expiresIn)+(group.expiresIn===1?' día':' días');
    return '<li><span class="attention-icon">'+icon(group.icon)+'</span><div>'+
      link(group.path,N(group.count)+' · '+(group.count === 1 ? group.single : group.plural))+
      (group.icon==='authorizations' ? state.data.clients.filter(client=>!analyst()&&expiring(client)&&client.show_reminders!==false).map(client=>'<small class="meta">'+link(clientPath(client)+'/authorizations',nameOf(client)+' · vence el '+D(client.simulator_valid_until))+'</small>').join('') : (group.detail ? '<small class="meta">'+E(group.detail)+'</small>' : ''))+'</div>'+
      (timing?'<div class="attention-timing">'+chip(timing,'warning')+'</div>':'')+'</li>';
  }).join('');
  const markup = rows ? '<ul class="attention-list">'+rows+'</ul>' : '<p class="empty">No hay asuntos para revisar.</p>';
  $('#attention').innerHTML = markup;
  const {clients,requests}=state.data;
  partnerNotificationList.update([
    ...quotaNotices.map(item=>({...item,product:'partner',title:'Aviso de Hooklight · Cuota de Verify',
      href:'#/clients/'+encodeURIComponent(item.client_id)})),
    ...requests.filter(item=>['pending','correction_requested'].includes(item.state)).map(item=>({
      id:item.id,title:item.title,resource_name:nameOf(clients.find(client=>client.id===item.client_id)||{}),
      created_at:item.created_at,href:'#/requests',product:item.request_type==='partner_campaign'?'simulator':
        'partner',
    })),
    ...clients.filter(client=>!analyst()&&expiring(client)&&client.show_reminders!==false).map(client=>({
      id:client.id,title:'Autorización de Simulator · vence el '+D(client.simulator_valid_until),
      resource_name:nameOf(client),href:'#/'+clientPath(client)+'/authorizations',product:'simulator',
    })),
  ]);
}

function overview() {
  const {clients,metrics} = state.data;
  const total = pendingGroups().reduce((sum,group)=>sum+group.count,0);
  $('#metrics').innerHTML = [
    ['clients', metric(N(clients.length),'Empresas','En tu cartera')],
    ['campaigns', metric(N(metrics.running),'Campañas activas','En curso ahora')],
    analyst() ? null : ['requests',metric(N(total),'Pendientes','Asuntos por revisar')]
  ].filter(Boolean).map(([path,markup])=>'<a class="home-card" href="#/'+path+'">'+markup+'</a>').join('')+
    '<div class="home-tools"><a href="#/metrics"><strong>Métricas</strong><span>Resultados e informes de tus empresas</span></a>'+
    '</div>';
  const owner = state.portfolio;
  const revision = state.version;
  $('#home-activity').hidden = analyst();
  $('#recent-activity').textContent = 'Cargando…';
  if (analyst()) return;
  api('/v1/partner/activity'+query()).then(({items})=>{
    if (owner !== state.portfolio || revision !== state.version) return;
    $('#recent-activity').innerHTML = items.length ? '<ul class="activity-day-list">'+items.slice(0,5).map(item=>
      '<li>'+partnerActivityRow(item)+'</li>').join('')+
      '</ul><p class="home-feed-more">'+link('activity','Ver actividad')+'</p>' : '<p class="empty">Todavía no hay actividad.</p>';
  }).catch(()=>{
    if (revision === state.version) $('#recent-activity').textContent = 'No se pudo cargar la actividad.';
  });
}

const partnerActivityTitle = ({action}) => ({
  'partner.client.created':'Cliente registrado','partner.client.updated':'Datos actualizados',
  'partner.onboarding.updated':'Estado de cliente actualizado','partner.product.updated':'Producto actualizado',
  'partner.authorization.recorded':'Autorización registrada','partner.team.updated':'Equipo actualizado',
  'partner.authorization.linked':'Constancia institucional archivada','partner.campaign.note_updated':'Seguimiento de campaña actualizado','partner.enrollment.approved':'Inscripción aprobada por Hooklight','partner.enrollment.activated':'Cuenta de administración activada',
  'partner.client.settings_updated':'Preferencias de producto actualizadas','partner.plan_change.requested':'Cambio de plan solicitado',
  'partner.profile.updated':'Datos de la empresa actualizados',
  'password_recovery_requested':'Recupero de contraseña solicitado','password_recovery_changed':'Contraseña recuperada',
  'partner.organization.linked':'Organización vinculada','partner.campaign.requested':'Campaña solicitada',
  campaign_created:'Campaña creada',campaign_activated:'Campaña activada',campaign_deactivated:'Campaña detenida',
    campaign_results_closed_successfully:'Resultados cerrados',
    'individual_report.generated':'Informes individuales generados'
}[action] || 'Cambio registrado');

function partnerActivityRow(item, history=false) {
  const detail=[item.client_name||'Cartera Partner',item.actor_name||label(item.actor_role)].filter(Boolean).join(' · ');
  const presentation={parts:[{type:'action',text:partnerActivityTitle(item)}],detail,tone:'info'};
  const extra=history&&item.action==='partner.authorization.linked'
    ? authorizationReceipt(state.data.authorizations.find(row=>row.id===item.resource_id)) : '';
  return HooklightNavigation.activityRow(item,{history,E,presentation,icon:icon('activity'),extra});
}

function campaignTable(clients, onlyCompleted = false, requests = []) {
  requests = requests.filter(item=>item.request_type !== 'partner_plan');
  const campaigns = clients.flatMap(c => c.campaigns.filter(row => !onlyCompleted || row.state === 'completed').map(row => ({...row,client:c})));
  const items = campaigns.map(campaign => {
    const period = campaign.start_date ? D(campaign.start_date) + ' – ' + D(campaign.end_date) : D(campaign.date);
    return [link(clientPath(campaign.client)+'/campaigns/'+encodeURIComponent(campaign.id),campaign.name), ...(clients.length === 1 ? [] : [E(nameOf(campaign.client))]), E(period), pct(campaign.click_rate), window.HooklightCampaignStatus(campaign.state,E),
      campaign.report_ready ? action('Ver informe', 'data-report="' + E(campaign.id) + '" data-client="' + E(campaign.client.id) + '"','quiet') : ''];
  });
  requests.forEach(item => {
    const c = clients.find(client => client.id === item.client_id);
    if (c) items.push([E(item.title), ...(clients.length === 1 ? [] : [E(nameOf(c))]), 'Pedida ' + D(item.created_at), '—',
      item.state === 'pending' ? window.HooklightCampaignStatus('request_pending', E) : chip(requestState(item.state)), '']);
  });
  return table(['CAMPAÑA',...(clients.length === 1 ? [] : ['CLIENTE']),'PERÍODO','CLIC','ESTADO','INFORME'],items,'Campañas de la cartera');
}

const createPortfolioCampaignDirectory = fixedStates => createCampaignDirectory({
  api, context: () => ({token:state.token, user:{...state.user, organization_id:state.portfolio}}),
  escapeHtml:E, onError:error=>showMessage(error.message), fixedStates, showOpens:false,
  href:row=>'#/'+clientPath(row.client)+'/campaigns/'+encodeURIComponent(row.id),
  read:query=>{
    const rows=state.data.clients.flatMap(client=>client.campaigns.map(campaign=>({
      ...campaign, client, organization_id:client.id, organization_name:nameOf(client),
      industry:client.industry, open_rate:null, date_label:''
    })));
    const needle=(query.get('search')||'').toLocaleLowerCase('es');
    const company=query.get('organization_id');
    const statuses=query.getAll('states');
    const fixed=query.getAll('fixed_states');
    const stages={running:['running'],preparation:['draft','approved','scheduled'],closed:['completed','cancelled']};
    const filtered=rows.filter(row=>
      (!company||row.organization_id===company)&&Object.values(stages).flat().includes(row.state)&&
      (!fixed.length||fixed.includes(row.state))&&
      (!statuses.length||statuses.includes(row.state))&&
      [row.name,row.organization_name,row.industry].some(value=>value?.toLocaleLowerCase('es').includes(needle)));
    const sort=query.get('sort');
    const metric=sort.startsWith('clicks')?'click_rate':sort.startsWith('participants')?'participants':sort.startsWith('opens')?'open_rate':null;
    const direction=sort==='oldest'||sort.endsWith('_asc')?1:-1;
    filtered.sort((a,b)=>{
      if(metric&&(a[metric]==null)!==(b[metric]==null))return a[metric]==null?1:-1;
      const comparison=metric ? (a[metric]??0)-(b[metric]??0) : Date.parse(a.date)-Date.parse(b.date);
      return direction*comparison||a.id.localeCompare(b.id);
    });
    const offset=Number(query.get('offset')),limit=Number(query.get('limit'));
    return {
      items:filtered.slice(offset,offset+limit), matched_total:filtered.length,
      organizations:state.data.clients.map(client=>({id:client.id,name:nameOf(client)})),
      stage_counts:Object.fromEntries(Object.entries(stages).map(([key,values])=>[
        key,filtered.filter(row=>values.includes(row.state)).length
      ]))
    };
  }
});
const portfolioCampaignDirectory=createPortfolioCampaignDirectory([]);
const portfolioResultsDirectory=createPortfolioCampaignDirectory(['completed']);

function authorizationReceipt(item) {
  return item?.receipt_available
    ? action('Ver / descargar PDF','data-authorization="'+E(item.id)+'"','quiet')
    : 'Sin constancia archivada';
}

function authorizationsTable(items) {
  return table(['CLIENTE','PRODUCTO','RESPONSABLE','ESTADO','VIGENCIA','AUTORIZACIÓN'],items.map(a => [
    E(a.client_name), E(label(a.product_code)), E(a.authority_name),chip(label(a.status),a.status==='approved'?'success':'neutral'),
    authorizationPeriod(a),authorizationReceipt(a)
  ]),'Autorizaciones por producto');
}

function authorizationPeriod(authorization) {
  const range = D(authorization.valid_from)+' – '+D(authorization.valid_until);
  const days = expiringDays({simulator_valid_until:authorization.valid_until});
  return range + (authorization.status === 'approved' && days >= 0 && days !== null
    ? '<small class="meta">'+(days === 0 ? 'Vence hoy' : 'Vence en '+days+(days === 1 ? ' día' : ' días'))+'</small>' : '');
}

function renderTeam() {
  const writable=state.user.role==='partner_admin'&&manager();
  const form=$('#team-form');
  const roles={
    partner_admin:{label:'Administrador',description:'Gestiona Simulator, empresas y equipo.'},
    partner_manager:{label:'Gestor',description:'Gestiona empresas y campañas de la cartera.'},
    partner_analyst:{label:'Analista',description:'Consulta empresas, resultados y métricas.'},
  };
  const members=state.data.team.map(member=>({...member,self:member.email===state.user.email}));
  renderTeamDirectory({host:$('#team-list'),members,roles,E,onEdit:writable?(member)=>{
    form.reset();
    for(const key of ['email','display_name','role','status']){
      if(member)form.elements[key].value=member[key];
    }
    form.elements.email.readOnly=Boolean(member);
    form.hidden=false;
    form.elements[member?'display_name':'email'].focus();
  }:null,onToggle:writable?async member=>{
    const status=member.status==='active'?'suspended':'active';
    const accepted=await HooklightOrder.confirm({title:status==='suspended'?'Desactivar integrante':'Activar integrante',body:member.display_name});
    if(!accepted||!form.isConnected)return;
    try{
      await api('/v1/partner/team',{method:'PUT',body:JSON.stringify({email:member.email,display_name:member.display_name,role:member.role,status})});
      await refresh();
    }catch(error){showMessage(error.message);}
  }:null});
}

function productUsage(client) {
  const usage = client.usage;
  const quota = usage.verify_quota;
  const share = (part, whole) => part != null && whole > 0 ? 100 * part / whole : null;
  const estimate = client.employee_count_estimate;
  const adoption = share(usage.academy, usage.academy_active);
  const quotaUsed = share(quota?.used, quota?.limit);
  return {
    simulator: {summary: N(client.campaigns.length) + ' campañas', values: [
      ['Campañas del cliente', N(client.campaigns.length)]
    ]},
    guard: {summary: N(usage.guard) + ' análisis', values: [
      ['Análisis en 30 días', N(usage.guard)],
      ['Personas con análisis en 30 días', N(usage.guard_people)],
      ['Del total estimado', pct(share(usage.guard_people, estimate))]
    ]},
    verify: {summary: quota ? N(quota.used) + ' / ' + N(quota.limit) + ' consultas' : 'Cuota sin datos',
      progress: quotaUsed, progressLabel: 'Mayor uso individual', values: [
        ['Mayor uso individual' + (quota ? ' en ' + N(quota.window_hours) + ' h' : ''), pct(quotaUsed)],
        ['Consultas en 30 días', N(usage.verify)]
      ]},
    academy: {summary: usage.academy_active == null ? 'Sin datos de adopción' : N(usage.academy) + ' / ' + N(usage.academy_active) + ' personas',
      progress: adoption, progressLabel: 'Adopción de Academy', values: [
        ['Adopción en 30 días', pct(adoption)],
        ['Del total estimado', pct(share(usage.academy, estimate))]
      ]}
  };
}

function clientProducts(client) {
  return '<div class="product-usage-grid">' + Object.entries(productUsage(client)).map(([code, usage]) => {
    const status = client.products.find(item => item.product_code === code)?.status;
    const progress = usage.progress == null ? '' : '<progress max="100" value="' + Math.min(100, usage.progress) +
      '" aria-label="' + E(usage.progressLabel) + '"></progress>';
    return '<section class="product-usage-card"><div class="product-usage-head"><h3>' + label(code) +
      '</h3>' + (status ? chip(label(status),status === 'active' ? 'success' : 'neutral') : '') +
      '</div><p class="meta">' + E(usage.summary) + '</p>' + progress + '<dl class="product-usage-values">' +
      usage.values.filter(([title,value])=>!title.includes('total estimado') || value !== '—')
        .map(([title, value]) => '<div><dt>' + E(title) + '</dt><dd>' + E(value) + '</dd></div>').join('') +
      '</dl></section>';
  }).join('') + '</div>';
}

function renderPortfolioUsage(root, clients, product) {
  const codes = ['simulator','guard','verify','academy'];
  const selected = codes.includes(product) ? product : 'simulator';
  const tabs = codes.map(code=>'<a class="usage-'+code+'" href="#/products/'+code+'"' +
    (code === selected ? ' aria-current="page"' : '')+'>'+label(code)+'</a>').join('');
  const units = {simulator:'Campañas terminadas',guard:'Análisis de correos',verify:'Consultas de Verify',academy:'Personas que completaron'};
  const rows = clients.flatMap(client=>{
    const service=client.products.find(item=>item.product_code===selected);
    if(!service)return [];
    const expired=service.ends_at&&Date.parse(service.ends_at)<Date.parse(today());
    return [{client,service,status:expired?'expired':service.status}];
  });
  const plans = [...new Set(rows.map(({client})=>client.plan).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'es'));
  root.innerHTML = '<div class="heading portfolio-usage-heading"><div><h1>Uso de productos</h1><p class="lede">Cómo usan tus empresas cada producto. Lo de una sola empresa está en la pestaña Productos de su ficha.</p></div></div>'+
    '<nav class="tabs portfolio-product-tabs" aria-label="Productos">'+tabs+'</nav>'+
    '<div class="metric-grid portfolio-usage-metrics usage-'+selected+'" data-usage-metrics aria-live="polite"></div>'+
    '<article class="panel"><form id="portfolio-usage-filter" class="portfolio-usage-filters">'+
    '<label>Buscar empresa<input type="search" name="search" placeholder="Nombre de la empresa"></label>'+
    '<label>Estado<select name="status"><option value="">Todos</option><option value="active">Activo</option>'+
    '<option value="paused">Pausado</option><option value="expired">Vencido</option>'+
    '<option value="trial">Piloto</option><option value="proposed">Propuesto</option></select></label>'+
    '<label>Plan<select name="plan"><option value="">Todos</option>'+
    plans.map(plan=>'<option>'+E(plan)+'</option>').join('')+'</select></label>'+
    '<label>Período<select name="period"><option value="30">Últimos 30 días</option>'+
    (selected==='simulator'?'<option value="90">Últimos 90 días</option><option value="year">Este año</option>':'')+
    '</select></label><label class="usage-check"><input name="unused" type="checkbox">Solo empresas sin uso</label></form><div id="portfolio-usage-summary"></div></article>';
  const form = $('#portfolio-usage-filter',root);
  function draw() {
    const {search,status,plan,period,unused} = Object.fromEntries(new FormData(form));
    const day=Date.parse(today());
    const since=period==='year'?Date.parse(today().slice(0,4)+'-01-01'):day-Number(period)*86400000;
    const visible=rows.filter(row=>(!status||row.status===status)&&(!plan||row.client.plan===plan)&&
      searchText(nameOf(row.client)+' '+row.client.legal_name).includes(searchText(search)));
    const data=visible.map(row=>{
      const {client}=row;
      const completed=client.campaigns.filter(c=>c.state==='completed'&&Date.parse(c.date)>=since&&Date.parse(c.date)<day+86400000);
      return {
        ...row,
        count:selected==='simulator'?completed.length:client.usage[selected],
        people:({simulator:completed.find(c=>c.participants!=null)?.participants,guard:client.usage.guard_people,
          academy:client.usage.academy_active})[selected],
        quota:selected==='verify'?client.usage.verify_quota:null,
        last:({guard:client.usage.guard_last_use,verify:client.usage.verify_last_use,
          simulator:completed[0]?.date})[selected],
      };
    });
    const measured=data.filter(row=>row.count!=null);
    const total=measured.reduce((sum,row)=>sum+row.count,0);
    const quota=data.filter(row=>row.quota?.limit);
    const quotaMean=quota.reduce((sum,row)=>sum+row.quota.used/row.quota.limit,0)/quota.length;
    const peopleLabel={guard:'Personas que analizaron',academy:'Personas activas',simulator:'Participantes de la última campaña'}[selected];
    const knownPeople=data.filter(row=>row.people!=null);
    const peopleTotal=knownPeople.reduce((sum,row)=>sum+row.people,0);
    const comparable=knownPeople.filter(row=>row.client.employee_count_estimate>0);
    const population=comparable.reduce((sum,row)=>sum+row.client.employee_count_estimate,0);
    const compared=comparable.reduce((sum,row)=>sum+row.people,0);
    $('[data-usage-metrics]',root).innerHTML=metric(measured.length?N(total):'—',units[selected])+
      metric(N(measured.filter(row=>row.count>0).length)+' de '+N(measured.length),'Empresas con uso')+
      (peopleLabel?metric(knownPeople.length?N(peopleTotal):'—',peopleLabel,population?pct(100*compared/population)+' del total estimado disponible':''):'')+
      (selected==='verify'?metric(quota.length?pct(100*quotaMean):'—','Promedio del mayor uso individual'):'');
    const columns=[
      ['EMPRESA',row=>clientName(row.client,clientPath(row.client)+'/products')],
      ['PLAN',row=>E(row.client.plan||'—')],
      [units[selected],row=>row.count===0?chip(period==='30'?'Sin uso en los últimos 30 días':'Sin uso en el período')+
        '<small class="meta">'+({guard:'Recordales cómo usar la extensión.',simulator:'Revisá si hay una campaña en preparación.',verify:'Compartí el acceso a Verify.',academy:'Recordales dónde encontrar los ejercicios.'})[selected]+'</small>':N(row.count)],
    ];
    if(peopleLabel&&knownPeople.length)columns.push([peopleLabel,row=>N(row.people)]);
    if(population&&['guard','academy'].includes(selected))columns.push(['DEL TOTAL ESTIMADO',row=>{
      if(row.people==null||!row.client.employee_count_estimate)return '—';
      const percentage=100*row.people/row.client.employee_count_estimate;
      return '<progress max="100" value="'+Math.min(100,percentage)+'" aria-label="Porcentaje del total estimado"></progress> '+pct(percentage);
    }]);
    if(data.some(row=>row.last))columns.push(['ÚLTIMO USO',row=>D(row.last)]);
    if(quota.length)columns.push(['MAYOR USO INDIVIDUAL',row=>row.quota?N(row.quota.used)+' / '+N(row.quota.limit)+' · '+N(row.quota.window_hours)+' h':'—']);
    columns.push(['ESTADO',row=>chip(label(row.status),row.status==='active'?'success':row.status==='expired'?'warning':'neutral')]);
    const displayed=unused?data.filter(row=>row.count===0):data;
    $('#portfolio-usage-summary',root).innerHTML=table(columns.map(([title])=>title),
      displayed.map(row=>columns.map(([,cell])=>cell(row))),'Uso de '+label(selected));
  }
  form.onsubmit=event=>event.preventDefault();
  form.elements.search.oninput=draw;
  form.onchange = draw;
  draw();
}

const tabs = {results:'Resumen',campaigns:'Campañas',authorizations:'Autorizaciones y constancias',data:'Datos'};
const allowedTabs = () => Object.keys(tabs).filter(tab => !analyst() || !['authorizations','receipts','data'].includes(tab));
function renderClient({client,requests,authorizations}, tab) {
  const latest = lastClosed(client);
  const completed=client.campaigns.filter(c=>c.state==='completed').length;
  const preparing=client.campaigns.filter(c=>preparationStates.includes(c.state)).length;
  const exposure=latest?.exposure_score;
  const band=exposure==null?'':exposure<=25?'Bajo':exposure<=50?'Medio':exposure<=75?'Alto':'Crítico';
  const summary = [
    ['Campañas',N(client.campaigns.length),E(N(completed)+' terminadas · '+N(preparing)+' en preparación')],
    ['Participantes únicos',N(latest?.participants),latest?'Personas únicas en la última campaña':''],
    ['Índice de exposición',exposure==null?'—':N(exposure)+'/100',band?chip(band,exposure<=25?'success':'warning'):''],
    ['Última simulación',D(latest?.date),latest?.click_rate==null?'':E(pct(latest.click_rate)+' hizo clic')],
  ];
  const facts = entries => '<dl class="details-grid">'+entries.map(([title,value])=>
    '<div class="fact"><dt class="k">'+E(title)+'</dt><dd class="v">'+E(value ?? '—')+'</dd></div>').join('')+'</dl>';
  const identity = facts([['Razón social',client.legal_name],['Sector',client.industry],
    ['Personas (estimado)',N(client.employee_count_estimate)],['Ubicación',client.locality],['CUIT',client.cuit]]);
  const contactAuthorization=authorizations.find(a=>a.authority_email&&a.authority_email.toLowerCase()===client.contact_email?.toLowerCase());
  const day=today();
  const simulator=authorizations.find(a=>a.product_code==='simulator'&&a.status==='approved'&&a.valid_from<=day&&a.valid_until>=day);
  const contactData = analyst()?'':card('Responsable / contacto',facts([['Responsable',client.contact_name],
    ...(contactAuthorization?.authority_role?[['Cargo',contactAuthorization.authority_role]]:[]),
    ['Correo',client.contact_email],['Teléfono',client.contact_phone],
    ...(simulator?[['Autorización de Simulator','Vence el '+D(simulator.valid_until)]]:[])]));
  const report = '<div class="sumcard">'+summary.map(([title,value,hint])=>'<div class="sumcell"><div class="k">'+E(title)+
    '</div><div class="v">'+E(value)+'</div>'+(hint?'<div class="meta">'+hint+'</div>':'')+'</div>').join('')+'</div><div class="section-grid">'+
    card('Identidad',identity)+contactData+'</div>'+
    '<article class="panel"><div class="client-campaign-heading"><h2>Campañas del cliente</h2>'+
    link(clientPath(client)+'/campaigns','Ver todas →')+'</div>'+campaignTable([client],false,requests)+'</article>';
  const fields = [['contact_name','Nombre del contacto'],['contact_email','Correo de contacto'],['contact_phone','Teléfono'],['notes','Notas']];
  const clientData = '<p><strong>' + E(client.legal_name) + '</strong> · ' + E(client.industry) + '</p>' +
    (manager() ? '<form id="client-data-form" class="form-grid" data-client="' + E(client.id) + '">' +
      fields.map(([field,text]) => '<label>' + text + '<input name="' + field + '" value="' + E(client[field]) + '" ' + (field==='contact_name'||field==='contact_email'?'required':'') + '></label>').join('') +
      '<button class="button primary" type="submit">Guardar datos</button></form>' :
      (analyst() ? '' : fields.map(([field,text]) => '<p><strong>' + text + '</strong> ' + E(client[field] || '—') + '</p>').join('')));
  const body = {results:report,campaigns:card('Campañas del cliente',campaignTable([client],false,requests)),
    authorizations:(client.authorized_systems?.length ? card('Sistemas autorizados', '<p>Última autorización registrada</p><ul>'+client.authorized_systems.map(system=>'<li>'+E(system)+'</li>').join('')+'</ul>') : '')
      +card('Autorizaciones y constancias',authorizationsTable(authorizations)),
    data:card('Datos del cliente',clientData + (manager() ? onboardingForm(client) : '')) +
      (manager()&&client.operational_organization_id?card('Plan de Simulator',simulatorPlanForm(client)):'')};
  renderBreadcrumb('clients',nameOf(client));
  const root = $('#section-client');
  const view = document.createElement('section');
  view.className = 'organization-detail partner-organization-detail';
  const edit = manager() ? '<a class="button secondary" href="#/'+clientPath(client)+'/data">Editar</a>' : '';
  view.innerHTML = organizationDetailLayout({
    title:E(nameOf(client)),
    subtitle:clientStatus(client)+' '+E([client.industry,client.locality,client.cuit && 'CUIT '+client.cuit].filter(Boolean).join(' · ')),
    icon:E(initials(nameOf(client))),
    actions:'<div class="heading-actions">'+organizationSimulationControl({
      availability:client.renewal_availability,canIssue:manager(),
      canStart:manager()&&client.can_start_simulation,
      missingSignedForm:client.missing_signed_form,
      startAction:'data-request="'+E(client.id)+'"',
      renewalAction:'data-partner-renewal="'+E(client.id)+'"'
    })+edit+'</div>',
    tabs:allowedTabs().map(key=>[key,tabs[key]]),
    selected:tab,
    content:body[tab]
  });
  const tabList = $('[role=tablist]',view);
  const selectTab = button => { location.hash = '#/' + clientPath(client) + '/' + button.dataset.odTab; };
  tabList.onclick = event => {
    const button = event.target.closest('[data-od-tab]');
    if (button) selectTab(button);
  };
  tabList.onkeydown = event => {
    const buttons = all('[data-od-tab]',tabList);
    const current = buttons.indexOf(event.target);
    const next = {ArrowLeft:current-1,ArrowRight:current+1,Home:0,End:buttons.length-1}[event.key];
    if (current < 0 || next === undefined) return;
    event.preventDefault();
    buttons[(next+buttons.length)%buttons.length].focus();
  };
  root.replaceChildren(view);
}

function onboardingForm(client) {
  const options = ['draft','contacted','collecting','authorization_pending','ready','active','suspended'].map(v =>
    '<option value="' + v + '"' + (client.onboarding_status===v?' selected':'') + '>' + E(label(v)) + '</option>').join('');
  return '<form class="form-grid" data-onboarding="' + E(client.id) + '"><label>Estado del cliente<select name="status">' + options +
    '</select></label><div class="form-actions"><button class="button secondary" type="submit">Actualizar estado</button></div></form>';
}

function simulatorPlanForm(client) {
  return '<form class="form-grid" data-client="'+E(client.id)+'" data-plan>'+
    '<input type="hidden" name="product" value="simulator">'+
    '<label>Cambio solicitado<textarea name="request" required minlength="10" maxlength="1200"></textarea></label>'+
    '<button type="submit" class="button secondary">Solicitar cambio de plan de Simulator</button></form>';
}

function blocked(section, text) {
  const root = $('#section-'+section);
  root.innerHTML = heading('Acceso no disponible') + card('No se pudo abrir esta vista','<p>' + E(text) + '</p>' + link('overview','Volver al resumen'));
}

function renderBreadcrumb(section, clientName) {
  const separator = '<span aria-hidden="true">/</span>';
  const home = '<a href="#/overview" aria-label="Inicio de Partner">' + icon('home') + '</a>';
  const title = sections[section] || 'Partner';
  const parent = clientName ? link('clients','Empresas') + separator : '';
  $('#section-breadcrumb').innerHTML = home + separator + parent +
    '<span aria-current="page">' + E(clientName || title) + '</span>';
}

const companyInvitations = createCompanyInvitations({api,endpoint:'/v1/partner/company-invitations',escapeHtml:E});
const partnerIntake = createPartnerIntake({api,escapeHtml:E,token:()=>state.token,onChanged:()=>refresh()});

async function route() {
  if (!state.data) return;
  if(location.hash.split('?')[0]==='#/authorizations'){location.replace('#/overview');return;}
  const revision = ++state.version;
  companyInvitations.reset();
  partnerIntake.reset();
  const [view, id, requestedTab = 'results', campaign] = location.hash.slice(2).split('?')[0].split('/');
  if (state.referred && (!view || view === 'overview')) { location.replace('#/referrals'); return; }
  const tab=requestedTab==='receipts'?'authorizations':requestedTab;
  campaignDetail.reset();
  portfolioCampaignDirectory.reset();
  portfolioResultsDirectory.reset();
  if (view !== 'metrics') partnerMetrics?.reset();
  const current = view === 'clients' && id ? 'client' : view || 'overview';
  const allowed = allowedSections().includes(view || 'overview');
  const panel = allowed ? current : 'client';
  all('.section').forEach(node => node.classList.toggle('active',node.id === 'section-' + panel));
  nav(current === 'client' ? 'clients' : current);
  renderBreadcrumb(current === 'client' ? 'clients' : current);
  if (!allowed) { blocked(panel,'Tu rol no tiene acceso a esta sección.'); return; }
  const {clients,requests,authorizations} = state.data;
  const root = $('#section-'+panel);
  for (const link of all('#account-panel a')) {
    if (link.getAttribute('href')===location.hash) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  if (panel === 'overview') overview();
  if (panel === 'referrals') {
    const commercial = await api('/v1/partner/commercial' + query());
    if (revision === state.version) {
      root.innerHTML = heading('Tus referidos') + commercialCard(commercial) +
        '<div class="metric-grid">'+metric(N(commercial?.registered_clients || 0),'Cuentas registradas')+metric(N(commercial?.contact_leads || 0),'Consultas recibidas')+'</div>';
      wireCommercial(root,commercial);
    }
  }
  if (panel === 'clients') {
    const list = $('#client-list');
    await directory.mount(list);
    if (revision !== state.version) return;
    if (manager()) await companyInvitations.mount(list);
  }
  else directory.reset();
  if (panel === 'campaigns' || panel === 'results') {
    root.innerHTML = heading(panel==='campaigns'?'Campañas':'Resultados',panel==='campaigns'?requestButton():'')+
      '<div data-portfolio-campaigns><p role="status">Cargando campañas…</p></div>'+
      (panel==='campaigns'&&requests.some(row=>row.request_type==='partner_campaign')?
        '<p><a href="#/requests">Ver solicitudes de campaña</a></p>':'');
    try {
      const directory=panel==='results'?portfolioResultsDirectory:portfolioCampaignDirectory;
      await directory.mount($('[data-portfolio-campaigns]',root),panel==='results'?'completed':'');
    } catch(error) { if(revision===state.version)blocked(panel,error.message); }
  }
  if (panel === 'requests' && id) {
    // B2: revisión de un formulario de la cartera (empresa invitada o renovación).
    root.innerHTML = '';
    await partnerIntake.detail(root, decodeURIComponent(id));
  }
  else if (panel === 'requests') {
    const pending = requests.filter(item=>item.state === 'pending' || item.state === 'correction_requested');
    const requestTable = items=>table(['SOLICITUD','EMPRESA','FECHA','ESTADO'],items.map(item=>[
      E(item.title),E(nameOf(clients.find(client=>client.id===item.client_id) || {})),D(item.created_at),chip(requestState(item.state))
    ]),'Solicitudes pendientes');
    const plans = pending.filter(item=>item.request_type === 'partner_plan');
    root.innerHTML = heading('Pendientes') + '<div data-partner-intake></div><label>Buscar solicitud<input type="search" data-request-search></label><div data-request-lists></div>';
    const forms=$('[data-partner-intake]',root);
    partnerIntake.list(forms).then(()=>{
      if(revision!==state.version)return;
      const rows=forms.querySelector('.partner-intake-list');
      if(rows)HooklightNavigation.paginateRows([...rows.children],rows);
    });
    const search=$('[data-request-search]',root);
    const renderRequests=()=>{
      const filter=items=>HooklightNavigation.filterReview(items.map(item=>({...item,name:item.title,
        organization_name:nameOf(clients.find(client=>client.id===item.client_id)||{})})),{query:search.value.trim()});
      const lists=$('[data-request-lists]',root);
      lists.innerHTML=card('Solicitudes de campaña',requestTable(filter(pending.filter(item=>item.request_type !== 'partner_plan')))) +
        card('Cambios de plan esperando aprobación',requestTable(filter(plans)));
      for(const table of lists.querySelectorAll('table')){
        HooklightNavigation.paginateRows(table.querySelectorAll('tbody tr'),table.closest('.table-wrap')||table);
      }
    };
    search.oninput=renderRequests;
    renderRequests();
  }
  if (panel === 'team') renderTeam();
  if (panel === 'account' || panel === 'profile') renderSettings(root,panel,revision).catch(error => { if (revision === state.version) blocked(panel,error.message); });
  if (panel === 'metrics') mountMetrics(root);
  if (panel === 'authorizations') {
    $('#authorization-list').innerHTML = card('Autorizaciones de la cartera',authorizationsTable(authorizations));
  }
  if (panel === 'client' || panel === 'activity') {
    root.textContent = 'Cargando…';
    try {
      if (panel === 'client') {
        if (!allowedTabs().includes(tab)) { blocked(panel,'Tu rol no tiene acceso a esta pestaña.'); return; }
        if (tab === 'campaigns' && campaign) {
          const client = clients.find(item => item.id === decodeURIComponent(id));
          if (!client) { blocked(panel,'Cliente no disponible en esta cartera.'); return; }
          await renderCampaign(root,client,decodeURIComponent(campaign));
        } else {
          const data = await api('/v1/partner/organizations/' + encodeURIComponent(id) + query());
          if (revision === state.version) renderClient(data,tab);
        }
      } else {
        const {items} = await api('/v1/partner/activity'+query());
        if (revision !== state.version) return;
        const options=clients.map(client=>`<option value="${E(client.id)}">${E(nameOf(client))}</option>`).join('');
        root.innerHTML=heading('Actividad')+`<form class="activity-filters" aria-label="Filtrar actividad">
          <label>Organización<select name="organization"><option value="">Todas las organizaciones</option>${options}</select></label>
          <label>Desde<input name="from" type="date"></label><label>Hasta<input name="to" type="date"></label>
          <label class="activity-search">Buscador<input name="query" type="search" placeholder="Buscar en la actividad"></label>
          <div class="activity-filter-actions"><button class="button quiet" type="reset">Limpiar</button></div></form>
          <div class="activity-summary"><p data-activity-count role="status"></p>
          <label>Por página <select data-activity-size><option>15</option><option>30</option><option>50</option></select></label></div>
          <div data-activity-list></div>`;
        const form=$('form',root), size=$('[data-activity-size]',root);
        let page=0;
        const draw=()=>{
          const filters=Object.fromEntries(new FormData(form)),pageSize=Number(size.value);
          const filtered=HooklightNavigation.filterActivity(items.map(item=>({...item,
            organization_id:item.client_id,
            organization_name:[item.client_name,partnerActivityTitle(item),item.actor_name||label(item.actor_role)].filter(Boolean).join(' ')
          })),filters);
          const pages=Math.max(1,Math.ceil(filtered.length/pageSize));
          page=Math.min(page,pages-1);
          const list=$('[data-activity-list]',root);
          $('[data-activity-count]',root).textContent=filtered.length+(filtered.length===1?' resultado':' resultados');
          const rows=filtered.slice(page*pageSize,(page+1)*pageSize);
          list.innerHTML=(rows.length?HooklightNavigation.activityTimeline(rows,item=>partnerActivityRow(item,true),E):
            '<p class="empty">No hay actividad para estos filtros.</p>')+
            HooklightNavigation.pagination(page,pageSize,filtered.length);
          for(const [attribute,change] of [['previous',-1],['next',1]])$('[data-page-'+attribute+']',list).onclick=()=>{
            page+=change;
            draw();
            const target=$('[data-page-'+attribute+']:not(:disabled)',list)||$('[data-page-'+(change===1?'previous':'next')+']',list);
            target.focus();
          };
        };
        const filter=()=>{
          const {from,to}=form.elements;
          to.setCustomValidity(from.value&&to.value&&from.value>to.value?'La fecha Hasta debe ser igual o posterior a Desde.':'');
          if(!form.checkValidity())return;
          page=0;
          draw();
        };
        form.onsubmit=event=>{event.preventDefault();filter();form.reportValidity();};
        form.oninput=filter;
        form.onreset=()=>queueMicrotask(filter);
        size.onchange=()=>{page=0;draw();};
        draw();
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
    const result = await api(path,{method,body:JSON.stringify(body)});
    if (form.id && ['client-form','team-form'].includes(form.id)) {
      form.reset();
      form.hidden = true;
    }
    await refresh();
    showMessage(result.requested ? 'Solicitud enviada a Hooklight.' : 'Cambios guardados.',true);
  } catch (error) { showMessage(error.message); }
  finally { button.disabled = false; }
}

$('#app-view').addEventListener('submit',event => {
  const form = event.target;
  event.preventDefault();
  if (form.id === 'partner-profile-form') return saveProfile(form);
  if (!manager()) return;
  const body = formData(form);
  if (form.id==='client-form') return mutate(form,'/v1/partner/organizations','POST',body);
  if (form.id==='team-form') return mutate(form,'/v1/partner/team','PUT',body);
  const id = encodeURIComponent(form.dataset.client || form.dataset.onboarding);
  if (form.id==='client-data-form') return mutate(form,'/v1/partner/organizations/'+id+'/data','PATCH',body);
  if (form.dataset.onboarding) return mutate(form,'/v1/partner/organizations/'+id+'/onboarding','PATCH',body);
  if ('plan' in form.dataset) {
    const fingerprint = JSON.stringify(body);
    if (form.dataset.planBody !== fingerprint) {
      form.dataset.planBody = fingerprint;
      form.dataset.planKey = crypto.randomUUID();
    }
    return mutate(form,'/v1/partner/organizations/'+id+'/plan-requests','POST',
      {...body,idempotency_key:form.dataset.planKey});
  }
  if ('campaignNote' in form.dataset) return mutate(form,'/v1/partner/organizations/'+id+'/campaign-note','PUT',{campaign_id:form.dataset.campaignNote,note:body.note || ''});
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
  const chooseDifficulty = () => { form.elements.difficulty.value = candidates.find(c=>c.id===form.elements.client_id.value)?.default_difficulty || 'media'; };
  form.elements.client_id.onchange = chooseDifficulty;
  chooseDifficulty();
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

async function downloadReport(client, campaign, brand = 'partner') {
  const params = new URLSearchParams({campaign_id:campaign,portfolio_id:state.portfolio,brand});
  return downloadFile('/v1/partner/organizations/'+encodeURIComponent(client)+'/report?'+params,brand+'-informe.pdf');
}

async function downloadFile(path,filename) {
  const token = state.token;
  const response = await fetch(path,
    {headers:{Authorization:'Bearer '+token}});
  if (response.status === 401 && token && token === state.token) expireSession();
  if (token !== state.token) return;
  if (!response.ok) throw new Error('El documento no está disponible.');
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$('#app-view').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.hasAttribute('data-company-invite') && manager()) companyInvitations.open(button);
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
  if (button.dataset.report) downloadReport(button.dataset.client,button.dataset.report).catch(error => showMessage(error.message));
  if (button.dataset.authorization) downloadFile('/v1/partner/authorizations/'+encodeURIComponent(button.dataset.authorization)+'/receipt.pdf'+query(),'hooklight-autorizacion.pdf').catch(error => showMessage(error.message));
  if (button.dataset.partnerRenewal) copyRenewal(button).catch(error => showMessage(error.message));
});
$('#login-form').onsubmit = async event => {
  event.preventDefault();
  const button = $('button[type=submit]',event.currentTarget);
  button.disabled = true;
  $('#auth-message').textContent = '';
  try {
    const path = state.auth?.partner_password_login_enabled ? '/v1/auth/partner-login' : '/v1/auth/local-login';
    const response = await api(path,{method:'POST',body:JSON.stringify({
      email:$('#login-email').value.trim(),password:$('#login-password').value,context:'auto'
    })});
    setToken(response.access_token);
    await loadSession();
  } catch (error) { logout(); $('#auth-message').textContent = error.message; }
  finally { button.disabled = !passwordAvailable(); $('#login-password').value = ''; hideLoginPassword(); }
};

// Acceso igual que en el Panel operativo: correo y contraseña, o el proveedor de identidad configurado.
const passwordAvailable = () => Boolean(state.auth?.partner_password_login_enabled ?? state.auth?.local_login_enabled);
const randomBase64Url = (length = 48) => btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(length))))
  .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
async function sha256Base64Url(value) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function applyAuthCapabilities(result) {
  state.auth = result;
  const password = passwordAvailable();
  const provider = Boolean(result.partner_oidc_enabled);
  $('#technical-access').hidden = !result.technical_token_enabled;
  for (const control of all('input, button', $('#login-form'))) control.disabled = !password;
  $('#password-availability').hidden = password || !provider;
  $('#password-help').hidden = !(result.partner_password_recovery_enabled ?? password);
  $('#auth-divider').hidden = !provider;
  const button = $('#provider-login');
  button.hidden = !provider;
  button.replaceChildren();
  const name = providerName();
  if (name) {
    const image = document.createElement('img');
    image.src = '/operator/sso-' + (result.operator_identity_provider === 'apple' ? 'apple-black' : result.operator_identity_provider) + '.svg?v=20261202-2';
    image.alt = ''; image.width = 20; image.height = 20;
    button.append(image);
  }
  button.append(document.createTextNode('Continuar con ' + (name || 'tu cuenta')));
  const initialPassword = $('#initial-password-label');
  if (initialPassword) initialPassword.hidden = !result.local_login_enabled;
  if (!password && !provider) $('#auth-message').textContent = 'No hay un método de inicio de sesión configurado.';
}

function forgetProviderLogin() {
  for (const key of OIDC_KEYS) sessionStorage.removeItem(key);
}

async function beginProviderLogin() {
  $('#auth-message').textContent = '';
  try {
    const config = await api('/v1/auth/config');
    if (!config.partner_redirect_uri) throw new Error('El ingreso con tu cuenta todavía no está configurado.');
    const verifier = randomBase64Url(64);
    const oauthState = randomBase64Url(32);
    sessionStorage.setItem(OIDC_KEYS[0], oauthState);
    sessionStorage.setItem(OIDC_KEYS[1], verifier);
    const url = new URL(config.authorization_endpoint);
    url.search = new URLSearchParams({
      response_type:'code', client_id:config.client_id, redirect_uri:config.partner_redirect_uri,
      scope:config.scope, state:oauthState, code_challenge:await sha256Base64Url(verifier), code_challenge_method:'S256',
    }).toString();
    location.assign(url.toString());
  } catch (error) { $('#auth-message').textContent = error.message; }
}

async function completeProviderLogin() {
  const params = new URLSearchParams(location.search);
  if (!params.has('code') && !params.has('error')) return;
  const expected = sessionStorage.getItem(OIDC_KEYS[0]);
  const verifier = sessionStorage.getItem(OIDC_KEYS[1]);
  // El código sirve una sola vez: la dirección y los datos temporales se limpian pase lo que pase.
  history.replaceState({}, document.title, '/partner/' + location.hash);
  forgetProviderLogin();
  const name = providerName();
  if (params.has('error')) throw new Error('Cancelaste el ingreso con ' + (name || 'tu cuenta') + '. Podés volver a intentar.');
  if (!params.get('state') || params.get('state') !== expected || !verifier) throw new Error('El ingreso no se pudo completar. Volvé a intentar.');
  try {
    const config = await api('/v1/auth/config');
    const result = await api('/v1/auth/exchange', {method:'POST', body:JSON.stringify({
      code:params.get('code'), code_verifier:verifier, redirect_uri:config.partner_redirect_uri, context:'auto'})});
    setToken(result.access_token);
  } catch (error) {
    if (error.status === 403) throw new Error('Esa cuenta' + (name ? ' de ' + name : '') + ' no tiene acceso a Partner. Probá con otra cuenta o pedile acceso al administrador de tu empresa.');
    throw error;
  }
}
$('#provider-login').onclick = beginProviderLogin;
$('#token-form').onsubmit = async event => {
  event.preventDefault();
  setToken($('#technical-token').value.trim());
  $('#technical-token').value = '';
  try { await loadSession(); } catch (error) { logout(); $('#auth-message').textContent = error.message; }
};
$('#logout').onclick = logout;
function setAccountMenu(open, restoreFocus = false) {
  $('#account-panel').hidden = !open;
  $('#account-button').setAttribute('aria-expanded', String(open));
  if (restoreFocus) $('#account-button').focus();
}
function setNotifications(open) {
  $('#partner-notifications').hidden = !open;
  $('#partner-bell').setAttribute('aria-expanded', String(open));
}
$('#partner-bell > span').innerHTML = '<svg class="visual-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 17h14l-2-3V9a5 5 0 0 0-10 0v5zm5 3a2 2 0 0 0 4 0"/></svg>';
$('#partner-bell').onclick = async () => {
  setAccountMenu(false);
  const open=$('#partner-notifications').hidden;
  setNotifications(open);
  if(!open)return;
  const token=state.token,portfolio=state.portfolio;
  try {
    const result=await api('/v1/partner/quota-notices'+query());
    if(token===state.token&&portfolio===state.portfolio)renderPartnerNotices(result.items);
  } catch(error) {
    if(token===state.token&&portfolio===state.portfolio)partnerNotificationList.status(error.message);
  }
};
$('#partner-notifications').addEventListener('click', event => { if (event.target.closest('a')) setNotifications(false); });
$('#account-button').onclick = () => { setNotifications(false); setAccountMenu($('#account-panel').hidden); };
$('#account-panel').addEventListener('click', event => {
  if (event.target.closest('a')) setAccountMenu(false);
});
document.addEventListener('click', event => {
  if (!event.target.closest('.header-disclosure')) { setAccountMenu(false); setNotifications(false); }
  if (!event.target.closest('.header-search-field')) partnerSearch.close();
});
$('#partner-go').onclick=()=>$('#partner-search input')?.focus();
document.querySelectorAll('[data-os-shortcut]').forEach(node=>{node.textContent=/Mac|iPhone|iPad/.test(navigator.userAgentData?.platform||navigator.platform)?'(⌘ K)':'(Ctrl + K)';});
document.addEventListener('keydown', event => {
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();$('#partner-go').click();return;}
  if (event.key !== 'Escape') return;
  if (!$('#account-panel').hidden) setAccountMenu(false, true);
  if (!$('#partner-notifications').hidden) { setNotifications(false); $('#partner-bell').focus(); }
});
$('#partner-org').onchange = async event => {
  partnerSearch.reset();
  $('#partner-search').replaceChildren();
  setNotifications(false);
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
  route().then(() => { if (state.data && location.hash !== '#/account/password') $('#main-content').focus({preventScroll:true}); });
});
// Mientras vuelve del proveedor o recupera la sesión no se ofrecen los formularios, igual que en el Panel operativo.
function setAuthPending(pending) {
  $('#auth-entry').hidden = pending;
  $('#auth-progress').hidden = !pending;
  $('#auth-title').textContent = pending ? 'Comprobando tu acceso…' : 'Ingresá a tu panel Partner';
  $('#auth-lede').textContent = pending ? 'Esperá un momento mientras abrimos tu sesión.' : 'Usá la cuenta que te dio el administrador de tu empresa.';
  $('#auth-view').setAttribute('aria-busy', String(pending));
}

(async function boot() {
  setAuthPending(true);
  try { applyAuthCapabilities(await api('/v1/auth/capabilities')); }
  catch { $('#auth-message').textContent = 'No se pudo consultar la configuración de acceso. Recargá la página.'; }
  try {
    await completeProviderLogin();
    if (state.token) await loadSession();
  } catch (error) { logout(); $('#auth-message').textContent = error.message; }
  finally { setAuthPending(false); }
})();

const partnerMetrics = window.createOperatorMetrics?.({
  portfolio:true,
  campaignHref:campaign => '#/clients/'+encodeURIComponent(campaign.client_id)+'/campaigns/'+encodeURIComponent(campaign.id),
  api:(path,options) => {
    const url = new URL(path.replace('/v1/operator/metrics','/v1/partner/metrics'), location.origin);
    url.searchParams.set('portfolio_id',state.portfolio);
    const period = state.data.metrics.period;
    if (period && url.searchParams.get('period') === '90' && !url.searchParams.has('from') && !url.searchParams.has('to')) {
      url.searchParams.set('from',period.start);
      url.searchParams.set('to',period.end);
    }
    return api(url.pathname+url.search,options);
  }
});
function mountMetrics(root) {
  root.innerHTML = heading('Métricas de la cartera', '<p class="state-chip metrics-fixed">' + icon('lock') +
    'Filtro fijo · ' + E(state.data.partner.organization_name) + '</p>') + '<div data-metrics-host></div>';
  partnerMetrics?.mount($('[data-metrics-host]',root));
}

const partnerCampaignActions = createPartnerCampaignActions({api,escapeHtml:E});
const campaignDetail = createCampaignDetail({partner: {
  // Admin y gestor del partner: preparación y lanzamiento (090). El analista no ve acciones.
  actions: (box,resource,reload) => manager() ? partnerCampaignActions.mount(box,resource,reload) : box.remove(),
  href: ({client,id}) => '#/' + clientPath(client) + '/campaigns/' + encodeURIComponent(id),
  load: ({client,id}) => api('/v1/partner/organizations/' + encodeURIComponent(client.id) + '/campaign-detail?' +
    new URLSearchParams({campaign_id:id,portfolio_id:state.portfolio})),
  download: ({client,id},brand) => downloadReport(client.id,id,brand),
  role: () => state.user?.role,
  individualReport: ({client,id}) => ({includePeople,body}={}) => {
    const path = '/v1/partner/organizations/' + encodeURIComponent(client.id) + '/campaigns/' +
      encodeURIComponent(id) + '/individual-reports' + (includePeople ? '?include_people=true' : '');
    return api(path, body ? {method:'POST',body:JSON.stringify(body)} : {}, {raw: Boolean(body)});
  },
  noteForm: (data,{client,id}) => data.can_note ? '<div class="card"><h2>Seguimiento de Partner</h2>' +
    '<form class="form-grid" data-client="' + E(client.id) + '" data-campaign-note="' + E(id) + '">' +
    '<label>Nota de seguimiento<textarea name="note" maxlength="1200">' + E(data.note) + '</textarea></label>' +
    '<button type="submit" class="button secondary">Guardar nota</button></form></div>' : ''
}});

function renderCampaign(root,client,id) {
  renderBreadcrumb('clients',nameOf(client));
  root.innerHTML = '<p class="detail-back">' + link(clientPath(client)+'/campaigns','← Campañas del cliente') + '</p><div data-campaign-detail></div>';
  const tab = new URLSearchParams(location.hash.split('?')[1]).get('tab') || '';
  return campaignDetail.mount($('[data-campaign-detail]',root),{client,id},tab);
}

function commercialCard(commercial) {
  const c = commercial || {};
  const type = c.partner_type === 'referred' ? 'Referido' : c.partner_type === 'reseller' ? 'Revendedor / MSSP' : 'Pendiente de confirmar';
  const admin = state.user.role === 'platform_admin';
  return '<article class="panel commercial-card"><h2>Tipo y condiciones comerciales</h2><dl class="form-grid">'+
    '<div><dt>Tipo de Partner</dt><dd>'+E(type)+'</dd></div><div><dt>Comisión</dt><dd>'+E(c.commission_percent == null ? 'Pendiente' : c.commission_percent+'%')+'</dd></div>'+
    '<div><dt>Consola</dt><dd>'+E(c.pays_console == null ? 'Pendiente' : c.pays_console ? 'USD '+N(c.console_monthly_usd)+' / mes' : 'Sin costo')+'</dd></div></dl>'+
    '<p>El cliente paga el mismo precio de lista. La comisión es interna entre Hooklight y el Partner.</p>'+
    (c.partner_type ? '<div class="form-grid"><label>Código de referido<input data-referral-code readonly value="'+E(c.referral_code)+'"></label>'+
      '<label>Link de referido<input data-referral-link readonly value="'+E(c.referral_link)+'"></label></div>'+
      '<div class="form-actions"><button class="button secondary" type="button" data-copy-referral>Copiar link</button></div>' :
      '<p>El código se podrá compartir cuando Hooklight confirme el tipo comercial.</p>')+
    (admin ? '<form data-commercial-form><label>Confirmar tipo de Partner<select name="partner_type" required><option value="">Elegí un tipo</option>'+
      '<option value="referred" '+(c.partner_type==='referred'?'selected':'')+'>Referido · 30% · sin costo</option><option value="reseller" '+(c.partner_type==='reseller'?'selected':'')+'>Revendedor / MSSP · 50% · USD 19 / mes</option></select></label>'+
      '<button class="button primary" type="submit">Guardar tipo comercial</button></form>' : '')+
    '<p role="status" data-commercial-status></p></article>';
}

function wireCommercial(root,commercial) {
  const message = root.querySelector('[data-commercial-status]');
  const copy = root.querySelector('[data-copy-referral]');
  if (copy) copy.onclick = async () => {
    try { await navigator.clipboard.writeText(commercial.referral_link); message.textContent = 'Link copiado.'; }
    catch { root.querySelector('[data-referral-link]').select(); message.textContent = 'Seleccioná y copiá el link.'; }
  };
  const form = root.querySelector('[data-commercial-form]');
  if (form) form.onsubmit = async event => {
    event.preventDefault(); event.stopPropagation();
    try {
      await api('/v1/administration/partners/'+encodeURIComponent(state.portfolio)+'/commercial',{
        method:'PUT',body:JSON.stringify({partner_type:form.elements.partner_type.value})});
      await refresh();
    } catch(error) { message.textContent = error.message; }
  };
}

const profileFields = [
  ['legal_name','Nombre o razón social','text'],['cuit','CUIT','text'],
  ['support_email','Correo de soporte','email'],['phone','Teléfono','tel'],['website','Sitio web','url'],
  ['address','Dirección','text'],['responsible','Responsable','text'],['industry','Rubro','text'],
  ['description','Descripción','text']
];

async function renderSettings(root, panel, revision) {
  root.textContent = 'Cargando…';
  if (panel === 'account') {
    root.innerHTML=heading('Mi cuenta')+'<div data-account-content></div>';
    await HooklightOrder.account({host:$('[data-account-content]',root),api,E,
      current:()=>revision===state.version,endpoint:'/v1/partner/account',
      roleLabel:label(state.user.role),signOut:logout,openPassword:location.hash==='#/account/password'});
    return;
  }
  const {details,commercial} = await api('/v1/partner/profile'+query());
  if (revision !== state.version) return;
  const editable = state.data.capabilities.edit_profile;
  const logo = '<div class="profile-logo-tile"><span data-logo-placeholder '+(details.logo?'hidden':'')+'>'+
    E(initials(details.legal_name))+'</span><img class="profile-logo" alt="Vista previa del logo" '+
    (details.logo ? 'src="'+E(details.logo)+'"' : 'hidden')+'></div>';
  const fields = profileFields.map(([key,title,type]) => editable ?
    key==='description' ? '<label class="wide">'+title+'<textarea name="description" rows="3">'+E(details[key])+'</textarea></label>' :
      '<label>'+title+(['legal_name','support_email'].includes(key)?' *':'')+'<input name="'+key+'" type="'+type+'" value="'+E(details[key])+'" '+
      (['legal_name','support_email'].includes(key) ? 'required' : '')+'></label>' :
    '<div><dt>'+title+'</dt><dd>'+E(details[key] || '—')+'</dd></div>').join('');
  const logoBlock = '<div class="profile-logo-block">'+logo+'<div><strong>Logo de la empresa</strong>'+
    '<p class="meta">Aparece en el encabezado y en los informes.</p>'+
    (editable ? '<small class="meta">PNG, JPG o WebP · Hasta 1,5 MB</small><div class="profile-logo-actions">'+
      '<input hidden id="partner-logo-file" name="logo" type="file" accept="image/png,image/jpeg,image/webp">'+
      '<button class="button secondary" type="button" data-choose-profile-logo>Cambiar logo</button>'+
      '<button class="button quiet" type="button" data-remove-profile-logo '+(details.logo?'':'hidden')+'>Quitar</button></div>' : '')+
    '</div></div>';
  root.innerHTML = '<div class="heading profile-heading"><div><h1>Datos de la empresa</h1><p class="lede">'+
    'Aparecen en los informes PDF y en los correos de invitación. Solo el administrador puede editarlos; el resto del equipo los ve en modo lectura.'+
    '</p></div></div><article class="panel profile-card">'+
    (editable ? '<form id="partner-profile-form">'+logoBlock+'<div class="form-grid">'+fields+'</div>'+
    '<div class="form-actions"><button class="button primary" type="submit">Guardar datos de la empresa</button></div></form>' :
    logoBlock+'<dl class="form-grid profile-readonly">'+fields+'</dl>')+'</article>'+commercialCard(commercial);
  wireCommercial(root,commercial);
  const form = $('#partner-profile-form',root);
  if (form) {
    form.dataset.logo = details.logo || '';
    const input = form.elements.logo;
    const preview = $('.profile-logo',root);
    const placeholder = $('[data-logo-placeholder]',root);
    const remove = $('[data-remove-profile-logo]',root);
    const drawLogo = source => {
      preview.hidden = !source;
      placeholder.hidden = Boolean(source);
      remove.hidden = !source;
      if (source) preview.src = source;
      else preview.removeAttribute('src');
    };
    $('[data-choose-profile-logo]',root).onclick = () => input.click();
    remove.onclick = () => {
      input.value = '';
      form.dataset.logo = '';
      drawLogo('');
      $('[data-choose-profile-logo]',root).focus();
    };
    input.addEventListener('change', async () => {
      const file = input.files[0];
      try {
        const source = file ? await readProfileLogo(file) : form.dataset.logo;
        if (!form.isConnected || input.files[0] !== file) return;
        drawLogo(source);
        showMessage('');
      } catch (error) {
        if (form.isConnected && input.files[0] === file) {
          input.value = '';
          drawLogo(form.dataset.logo);
          showMessage(error.message);
        }
      }
    });
  }
}

function readProfileLogo(image) {
  if (!['image/png','image/jpeg','image/webp'].includes(image.type)) throw new Error('Elegí una imagen PNG, JPG o WebP.');
  if (image.size > 1500000) throw new Error('Elegí una imagen de hasta 1,5 MB.');
  return readHooklightImage(image);
}

async function saveProfile(form) {
  const fields = new FormData(form);
  const body = Object.fromEntries(profileFields.map(([key]) => [key,String(fields.get(key)).trim()]));
  body.cuit ||= null;
  body.website ||= null;
  const image = fields.get('logo');
  try {
    body.logo = form.dataset.logo || null;
    if (image?.size) body.logo = await readProfileLogo(image);
    await mutate(form,'/v1/partner/profile','PUT',body);
  } catch (error) { showMessage(error.message); }
}

async function copyRenewal(button) {
  const result = await api('/v1/partner/organizations/'+encodeURIComponent(button.dataset.partnerRenewal)+'/renewal-link'+query(),{method:'POST'});
  HooklightLinkModal.open({title:'Formulario de nueva simulación',intro:'Compartí este enlace privado con el responsable autorizado.',
    url:result.url,expiresAt:result.expires_at,sentTo:result.sent_to,emailed:result.emailed});
}
