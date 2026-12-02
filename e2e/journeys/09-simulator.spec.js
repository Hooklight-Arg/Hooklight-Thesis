// J9 · Simulator de punta a punta: solicitud de la empresa → revisión humana y alta → campaña y correo →
//      generación (sin IA, modo OFFLINE) → revisión y aprobación → agenda → activación → envío real a Mailpit →
//      clic del participante → métrica en el panel y en el tablero de Grafana.
// Única intervención sobre el reloj: en la base E2E descartable se adelanta hooklight_execution_now() para que
// las unidades agendadas venzan (igual que la validación del producto); nunca se toca una campaña en curso real.
const { test, expect } = require('@playwright/test');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { api, tokenPanel, ingresarPanel } = require('../soporte/sesion');
const { esperarCorreo, buscar, enlaces, cabeceras } = require('../soporte/mailpit');
const { consultar, valor } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');
const { URLS, estado, cuenta } = require('../soporte/entorno');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const hoy = new Date(Date.now() - 3 * 3600_000).toISOString().slice(0, 10); // fecha en Argentina
const sumarDias = (d, n) => new Date(Date.parse(d) + n * 86400_000).toISOString().slice(0, 10);
// Primer día hábil desde hoy+2 (sin fin de semana ni feriados nacionales del catálogo del producto).
const feriados = new Set(JSON.stringify(require(require('node:path').join(require('../soporte/entorno').entorno().producto,
  'project/hooklight-ai/api/app/campaign_holidays_ar.json'))).match(/\d{4}-\d{2}-\d{2}/g) || []);
function habilDesde(d, n) { let f = sumarDias(d, n); while ([0, 6].includes(new Date(`${f}T12:00:00Z`).getUTCDay()) || feriados.has(f)) f = sumarDias(f, 1); return f; }
const sufijo = Date.now();
const dominio = `faro-${sufijo}.example.org`;
const participantes = [
  { first_name: 'Eva', last_name: 'Ejemplo', email: `eva@${dominio}`, area: 'Administración', role: 'Analista', age: '26-35' },
  { first_name: 'Leo', last_name: 'Prueba', email: `leo@${dominio}`, area: 'Ventas', role: 'Vendedor', age: '36-45' },
];

test.describe.serial('J9 · Simulator: generar, revisar, enviar y medir', () => {
  const s = {};
  test.afterAll(async () => {
    if (!s.cid) return;
    // La agenda se adelantó con reloj de QA, pero los eventos conservan la
    // hora real. Cancelar esta fixture al terminar evita que el reloj futuro
    // de J13 intente cerrar y notificar una campaña ajena a su recorrido.
    const r = await api(`/v1/operator/campaigns/${s.cid}/deactivate`, {
      metodo: 'POST', token: await tokenOrg('aprobador'),
      cuerpo: { reason: 'Fin del recorrido J9 en la base E2E descartable.' },
    });
    expect(r.status, 'limpieza de J9 por el circuito normal de desactivación').toBe(200);
  });
  async function tokenOrg(clave) {
    const r = await api('/v1/auth/organization', { metodo: 'POST', token: await tokenPanel(clave), cuerpo: { organization_id: s.org } });
    expect(r.status, JSON.stringify(r.datos)).toBe(200);
    return r.datos.access_token;
  }
  async function llamar(metodo, ruta, cuerpo, esperado = [200, 201]) {
    const r = await api(ruta, { metodo, token: s.token, cuerpo });
    expect(esperado, `${metodo} ${ruta} → ${r.status} ${JSON.stringify(r.datos).slice(0, 300)}`).toContain(r.status);
    return r.datos;
  }

  test('la empresa envía su solicitud y el Aprobador la revisa; se da de alta la organización', async () => {
    const cuerpo = { submission_key: randomUUID(), organization_name: `Institución Faro E2E ${sufijo}`, organization_sector: 'Education',
      organization_domain: dominio, organization_country: 'Argentina', organization_province: 'Mendoza', organization_department: 'Capital',
      contact_name: 'Ana Ficticia', contact_role: 'Responsable', contact_email: `ana@${dominio}`, recipient_mode: 'individual',
      participants: participantes, allowed_start_date: habilDesde(hoy, 2), allowed_end_date: sumarDias(hoy, 16),
      campaign_goal: 'Concientización sobre accesos al portal interno', campaign_difficulty: 'media', authorization_confirmed: true,
      detailed_information_opened: true, information_acknowledged: true, participants_informed: true,
      systems: [{ name: 'Google Workspace', sector: 'Education', declared_usage: 'Portal interno de tareas', visibility: 'custom_internal' }] };
    const recibido = await api('/intake/submissions', { metodo: 'POST', cuerpo });
    expect([200, 201, 202], JSON.stringify(recibido.datos).slice(0, 300)).toContain(recibido.status);
    s.solicitud = recibido.datos.submission_id;
    s.token = await tokenPanel('administrador', 'global');
    const detalle = await llamar('GET', `/v1/operator/requests/${s.solicitud}`);
    const revisado = await llamar('POST', `/v1/operator/requests/${s.solicitud}/review`, { expected_version: detalle.version || 1,
      idempotency_key: randomUUID(), action: 'approved', notes: 'Solicitud y sistema revisados (E2E)' });
    s.token = await tokenPanel('administrador', 'global');
    const alta = await llamar('POST', `/v1/operator/requests/${s.solicitud}/resolve`, { expected_version: revisado.version,
      idempotency_key: randomUUID(), confirmation: 'CREAR ORGANIZACIÓN FICTICIA' }, [200, 201, 409, 422]);
    s.org = alta.organization_id || valor("SELECT id FROM organizations WHERE corporate_domain=:'p1'", [dominio]);
    expect(s.org, `alta de la organización: ${JSON.stringify(alta).slice(0, 300)}`).toBeTruthy();
    await llamar('POST', '/v1/administration/entitlements/subscribers', { kind: 'company', organization_id: s.org,
      plan_code: 'pro', reason: 'Organización ficticia del recorrido J9' });
    // El Administrador agrega el cliente al alcance de ambos puestos por la API normal.
    for (const rol of ['gestor', 'aprobador']) {
      const op = (await llamar('GET', '/v1/platform/users')).operators.find(o => o.email === cuenta(rol).email);
      if (!op.scope_restricted || op.scopes.some(x => x.organization_id === s.org)) continue;
      const cambio = { expected_version: op.version, organization_ids: [...op.scopes.map(x => x.organization_id), s.org], scope_restricted: true };
      const prep = await llamar('POST', `/v1/platform/users/${op.id}/prepare-access-change`, cambio);
      await new Promise(res => setTimeout(res, (prep.hold_seconds + 0.5) * 1000));
      await llamar('PATCH', `/v1/platform/users/${op.id}`, { ...cambio, confirmation_token: prep.confirmation_token });
    }
    s.token = await tokenOrg('administrador');
    let ficha = await llamar('GET', `/v1/operator/organization-detail/${s.org}`);
    if (!ficha.organization.department) {
      const o = ficha.organization;
      await llamar('PUT', `/v1/operator/organization-detail/${s.org}/profile`, { expected_version: o.version,
        name: o.name, industry: o.industry, country: o.country, province: o.province, department: 'Capital',
        domain: o.domain || dominio, contact_name: o.contact_name, contact_role: o.contact_role, contact_email: o.contact_email });
      ficha = await llamar('GET', `/v1/operator/organization-detail/${s.org}`);
    }
    if (ficha.organization.review_state !== 'approved') await llamar('POST', `/v1/operator/organization-detail/${s.org}/review`, {
      expected_version: ficha.organization.review_version, expected_profile_hash: ficha.profile_hash,
      decision: 'approved', checked: true, reason: 'Datos ficticios contrastados con el formulario del recorrido J9' });
  });

  test('el Gerente crea la campaña y el correo, asigna destinatarios y genera el contenido (OFFLINE)', async () => {
    s.token = await tokenOrg('gestor');
    const camp = await llamar('POST', `/v1/operator/organizations/${s.org}/campaigns`, { name: `Campaña E2E ${sufijo}`, authorization_id: s.solicitud, idempotency_key: randomUUID() });
    s.cid = camp.campaign.id;
    await llamar('PUT', `/v1/operator/campaigns/${s.cid}/detail/preferences`, { expected_version: 1, preferred_start: '09:00', preferred_end: '18:00' });
    const roster = await llamar('GET', `/v1/operator/campaigns/${s.cid}/detail/recipients`);
    for (const r of roster.items) await llamar('POST', `/v1/operator/campaigns/${s.cid}/detail/recipients/${r.participant_id}/decision`, {
      expected_version: r.version, action: 'approve' });
    const correo = await llamar('POST', `/v1/operator/campaigns/${s.cid}/emails`, { name: 'Acceso al portal', scenario: 'Aviso de acceso al Google Workspace', idempotency_key: randomUUID() });
    s.eid = correo.email.email_id;
    s.base = `/v1/operator/campaigns/${s.cid}/emails/${s.eid}`;
    const asignados = await llamar('PUT', `${s.base}/recipients`, { basis: 'all_authorized_snapshot', expected_version: 1, idempotency_key: randomUUID() });
    expect(asignados.counts.assigned_recipients).toBe(participantes.length);
    const version = (await llamar('GET', `${s.base}/recipients`)).email.version;
    s.revision = await llamar('POST', `${s.base}/revisions/generate`, { expected_version: version, idempotency_key: randomUUID(), generation_strategy: 'offline' });
    expect(s.revision.revision_id).toBeTruthy();
  });

  test('revisión humana: el contenido generado se ve en el panel y se aprueba', async ({ browser }, testInfo) => {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`${URLS.panel}#/campaigns/${s.cid}`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
    await page.waitForTimeout(1500);
    await testInfo.attach('campana-en-revision.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    await revisarPantalla(page, testInfo, { nombre: 'detalle de campaña en revisión', consola });
    await ctx.close();
    s.token = await tokenOrg('aprobador');
    const revisiones = await llamar('GET', `${s.base}/reviews`);
    await llamar('POST', `${s.base}/revisions/${s.revision.revision_id}/review`, { decision: 'approved', expected_version: revisiones.email.version,
      revision_hash: s.revision.content_hash, idempotency_key: randomUUID() });
  });

  test('agenda, activación y envío real a Mailpit (con encabezado de simulación)', async ({}, testInfo) => {
    s.token = await tokenOrg('gestor');
    const detalle = await llamar('GET', `/v1/operator/campaigns/${s.cid}/detail`);
    await llamar('PUT', `/v1/operator/campaigns/${s.cid}/detail/programming`, { expected_version: detalle.preferences.version,
      preferred_start: '09:00', preferred_end: '18:00', allowed_start_date: sumarDias(hoy, 7),
      allowed_end_date: sumarDias(hoy, 16), email_ids: [s.eid], randomization_seed: `e2e-${sufijo}` });
    const repaso = await llamar('POST', `/v1/operator/campaigns/${s.cid}/detail/programming/preview`, {});
    const previa = repaso.preview;
    expect(previa.schedule.items.length).toBe(participantes.length);
    await llamar('POST', `/v1/operator/campaigns/${s.cid}/detail/programming/approve`, {
      expected_version: repaso.version, preview_hash: repaso.preview_hash, idempotency_key: randomUUID(), confirmation: 'APROBAR PROGRAMACION' });
    s.token = await tokenOrg('aprobador');
    const act = await llamar('POST', `/v1/operator/campaigns/${s.cid}/execution/preview`, {});
    const activar = Object.fromEntries(['schedule_id', 'schedule_version', 'schedule_hash', 'selection_id', 'selection_hash', 'expected_version', 'preview_hash'].map(k => [k, act[k]]));
    await llamar('POST', `/v1/operator/campaigns/${s.cid}/activate`, { ...activar, confirmation: 'ACTIVAR', idempotency_key: randomUUID() });
    const orden = { schedule_id: act.schedule_id, schedule_version: act.schedule_version, schedule_hash: act.schedule_hash, confirmation: 'ENVIAR A MAILPIT', max_units: 10 };
    const temprano = await api(`/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, { metodo: 'POST', token: s.token, cuerpo: orden });
    expect(temprano.status === 409 || (temprano.status === 200 && temprano.datos.results.length === 0),
      'antes de la hora agendada no envía nada').toBe(true);
    // Reloj de ejecución adelantado solo en la base E2E descartable.
    const vence = new Date(Date.parse(previa.last_email_at) + 1000).toISOString();
    consultar(`CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT TIMESTAMPTZ '${vence}' $$`);
    try {
      if ((require('../soporte/entorno').entorno().envio || 'run-mailpit') === 'n8n') {
        // El worker LOCAL despacha por el orquestador de n8n.
        await expect.poll(async () => (await buscar(`to:"@${dominio}"`)).length, { timeout: 120_000, intervals: [3000] }).toBe(participantes.length);
        await new Promise(res => setTimeout(res, 5000));
      } else {
        const enviado = await llamar('POST', `/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, orden);
        expect(enviado.results.filter(r => r.delivery === 'sent').length).toBe(participantes.length);
      }
      expect((await llamar('POST', `/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, orden)).results, 'sin duplicados').toEqual([]);
    } finally {
      consultar('CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT now() $$');
    }
    for (const p of participantes) {
      const correo = await esperarCorreo(p.email);
      expect(correo.Subject.length).toBeGreaterThan(3);
      expect(JSON.stringify(await cabeceras(correo.ID)), 'el mensaje está identificado como simulación').toContain('X-Hooklight-Simulation');
      s.enlace = s.enlace || enlaces(correo).find(l => l.includes('/track/local/') && l.includes('/click'));
      await testInfo.attach(`correo-${p.first_name}.html`, { body: correo.HTML || correo.Text, contentType: 'text/html' });
    }
    expect(s.enlace, 'el correo trae el enlace de seguimiento local').toBeTruthy();
  });

  test('el participante hace clic: ve la página de aprendizaje y el clic queda medido', async ({ page }, testInfo) => {
    await page.goto(s.enlace);
    await expect(page.locator('body')).toContainText(/simulaci[oó]n/i);
    await revisarPantalla(page, testInfo, { nombre: 'página posterior al clic', consola: vigilarConsola(page) });
    await expect.poll(() => Number(valor("SELECT count(*) FROM events WHERE campaign_id=:'p1' AND event_type='click'", [s.cid])), { timeout: 15_000 }).toBeGreaterThanOrEqual(1);
    const monitoreo = await llamar('GET', `/v1/operator/campaigns/${s.cid}/monitoring`);
    expect(JSON.stringify(monitoreo)).toMatch(/click|clic/i);
  });

  test('el embudo de la campaña se ve en Métricas del panel y en Grafana', async ({ browser }, testInfo) => {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`${URLS.panel}#/metrics`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
    await page.waitForTimeout(1500);
    await testInfo.attach('metricas-panel.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    await revisarPantalla(page, testInfo, { nombre: 'Métricas del panel', consola });
    const clave = path.join(estado, 'secretos/grafana-admin.txt');
    if (!fs.existsSync(clave)) {
      await hallazgo(testInfo, { severidad: 'bajo', dimension: 'entorno', titulo: 'Grafana no estaba levantado: la parte visual queda para verificación manual' });
      await ctx.close(); return;
    }
    await page.goto(`${URLS.grafana}/login`);
    await page.locator('input[name="user"]').fill('admin');
    await page.locator('input[name="password"]').fill(fs.readFileSync(clave, 'utf8').trim());
    await page.getByRole('button', { name: /log in|iniciar/i }).click();
    const tableros = await (await page.request.get(`${URLS.grafana}/api/search?type=dash-db`)).json();
    expect(tableros.length, 'Grafana cargó los tableros del producto').toBeGreaterThan(0);
    for (const t of tableros) {
      await page.goto(`${URLS.grafana}${t.url}?from=now-30d&to=now&kiosk`);
      await page.waitForTimeout(4000);
      const texto = await page.locator('body').innerText();
      await testInfo.attach(`grafana-${t.uid}.png`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
      if (/Failed to|error|Templating|Panel plugin not found/i.test(texto))
        await hallazgo(testInfo, { severidad: 'medio', dimension: 'grafana', titulo: `Errores en el tablero «${t.title}»`, detalle: texto.match(/.{0,80}(Failed to|error|Panel plugin not found).{0,80}/i)?.[0], pagina: page });
      await revisarPantalla(page, testInfo, { nombre: `Grafana «${t.title}»`, consola: [], accesibilidad: false, desborde: false, severidadIdioma: 'bajo' });
    }
    await ctx.close();
  });
});
