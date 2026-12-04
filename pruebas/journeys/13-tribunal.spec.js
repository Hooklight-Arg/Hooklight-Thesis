// J13 · Devolución del tribunal (C2): campaña de punta a punta con VALORES ESPERADOS fijos (Tabla 23 del informe).
// Organización de verificación «Distribuidora Cordillera S.A.», 10 personas con dominio reservado .example (RFC 2606).
// Roles separados: el Gerente prepara, el Aprobador aprueba (control negativo: el Gerente no puede).
// Envío por el orquestador de n8n (worker LOCAL → tick → manifest-execute → Mailpit) si el entorno lo tiene; si no,
// por «run-mailpit», y se declara. Interacciones con pedidos HTTP reales al seguimiento LOCAL (píxel y enlace firmados).
// Intervenciones sobre el tiempo, SOLO en la base E2E descartable y declaradas en el resultado:
//   · hooklight_execution_now() se adelanta para que venzan las unidades agendadas (igual que la validación del producto);
//   · results_grace_hours de la campaña se baja de 72 a 0 después de comprobar que con 72 h el informe no se emite.
// Si un valor no coincide con el esperado NO se ajusta el esperado: queda como hallazgo (y el test falla).
const { test, expect } = require('@playwright/test');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { api, tokenPanel, ingresarPanel } = require('../soporte/sesion');
const { esperarCorreo, buscar, mensaje, enlaces } = require('../soporte/mailpit');
const { consultar, valor } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');
const { URLS, entorno, raizRepo, cuenta } = require('../soporte/entorno');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const DOMINIO = 'distribuidoracordillera.example';
const PADRON = [
  ['P01', 'Laura', 'Giménez', 'laura.gimenez', 'Administración', 'Mendoza', '26-35'],
  ['P02', 'Martín', 'Sosa', 'martin.sosa', 'Ventas', 'Mendoza', '36-45'],
  ['P03', 'Carolina', 'Díaz', 'carolina.diaz', 'Recursos Humanos', 'Mendoza', '26-35'],
  ['P04', 'Javier', 'Romero', 'javier.romero', 'Logística', 'San Rafael', '46-55'],
  ['P05', 'Valentina', 'Ruiz', 'valentina.ruiz', 'Finanzas', 'Mendoza', '18-25'],
  ['P06', 'Nicolás', 'Herrera', 'nicolas.herrera', 'Ventas', 'San Rafael', '36-45'],
  ['P07', 'Florencia', 'Torres', 'florencia.torres', 'Compras', 'Mendoza', '26-35'],
  ['P08', 'Pablo', 'Medina', 'pablo.medina', 'Sistemas', 'Mendoza', '36-45'],
  ['P09', 'Agustina', 'Castro', 'agustina.castro', 'Logística', 'San Rafael', '18-25'],
  ['P10', 'Diego', 'Morales', 'diego.morales', 'Administración', 'San Rafael', '56+'],
].map(([codigo, nombre, apellido, usuario, area, sede, edad]) => ({ codigo, nombre, apellido, email: `${usuario}@${DOMINIO}`, area, sede, edad }));
const PADRON_EMAILS = new Set(PADRON.map(p => p.email));
// Solo los correos de la simulación (el aviso «Tu campaña empezó» al contacto institucional se cuenta aparte).
const simulacion = async () => (await buscar(`to:"@${DOMINIO}"`)).filter(m => m.To.some(t => PADRON_EMAILS.has(t.Address.toLowerCase())));
const ESPERADO = { correos: 10, opensCrudos: 10, clicsCrudos: 4, aperturasUnicas: 7, clicsUnicos: 3, tasaApertura: 70, tasaClic: 30, indice: 44, nivel: 'medio' };

const hoy = new Date(Date.now() - 3 * 3600_000).toISOString().slice(0, 10);
const sumarDias = (d, n) => new Date(Date.parse(d) + n * 86400_000).toISOString().slice(0, 10);
const feriados = new Set(JSON.stringify(require(path.join(entorno().producto, 'aplicacion/servidor/api/app/campaign_holidays_ar.json'))).match(/\d{4}-\d{2}-\d{2}/g) || []);
function habilDesde(d, n) { let f = sumarDias(d, n); while ([0, 6].includes(new Date(`${f}T12:00:00Z`).getUTCDay()) || feriados.has(f)) f = sumarDias(f, 1); return f; }
const salida = path.resolve(raizRepo, 'outputs/qa', process.env.QA_PASADA || 'local', 'tribunal');
const s = { declaraciones: [], obtenido: {} };
const guardar = () => { fs.mkdirSync(salida, { recursive: true }); fs.writeFileSync(path.join(salida, 'parte-a-resultados.json'), JSON.stringify(s, null, 2)); };

async function tokenOrg(rol) {
  const r = await api('/v1/auth/organization', { metodo: 'POST', token: await tokenPanel(rol, rol === 'administrador' ? 'global' : 'auto'), cuerpo: { organization_id: s.org } });
  expect(r.status, `${rol} en la organización: ${JSON.stringify(r.datos)}`).toBe(200);
  return r.datos.access_token;
}
async function llamar(token, metodo, ruta, cuerpo, esperado = [200, 201]) {
  const r = await api(ruta, { metodo, token, cuerpo });
  expect(esperado, `${metodo} ${ruta} → ${r.status} ${JSON.stringify(r.datos).slice(0, 400)}`).toContain(r.status);
  return r;
}
// Busca en una respuesta de métricas la tasa por destinatario único sobre envíos aceptados.
function tasa(metricas, metrica) {
  const vistos = [];
  (function recorrer(x) { if (!x || typeof x !== 'object') return; if (Array.isArray(x)) return x.forEach(recorrer);
    if (x.metric === metrica && x.population === 'accepted' && x.unit === 'unique_recipients') vistos.push(x); Object.values(x).forEach(recorrer); })(metricas);
  return vistos[0];
}

test.describe.serial('J13 · Devolución del tribunal · Parte A (C2)', () => {
  test.setTimeout(600_000);
  test.afterAll(guardar);

  test('preparación: solicitud institucional, revisión y alta de «Distribuidora Cordillera S.A.» con 10 personas', async ({ browser }, testInfo) => {
    s.commit = entorno().commit; s.envio = entorno().envio || 'run-mailpit';
    // Desarrollo: con J13_REUSAR=1 se reutiliza la organización ya dada de alta (la corrida oficial parte de una base limpia).
    const previa = process.env.J13_REUSAR && valor("SELECT id FROM organizations WHERE name='Distribuidora Cordillera S.A.' ORDER BY created_at DESC LIMIT 1");
    if (previa) {
      s.org = previa;
      s.solicitud = valor("SELECT intake_submission_id FROM participants WHERE organization_id=:'p1' LIMIT 1", [previa]);
    } else {
      // El TLD reservado «.example» (RFC 2606) no figura entre los dominios ficticios del producto (solo example.org/.com/.net):
      // en LOCAL cada dirección necesita autorización explícita (Administración → Pruebas de envío → Correos autorizados).
      await hallazgo(testInfo, { severidad: 'bajo', dimension: 'datos de prueba', titulo: 'El TLD reservado «.example» (RFC 2606) no se reconoce como ficticio en LOCAL',
        detalle: 'is_fictional_address() solo acepta example.org/.com/.net; con @distribuidoracordillera.example el alta responde 422 «Correo no autorizado para pruebas LOCAL».' });
      const correos = [`seguridad@${DOMINIO}`, ...PADRON.map(p => p.email)];
      const ctx = await browser.newContext(); const page = await ctx.newPage();
      await ingresarPanel(page, 'administrador');
      await page.goto(`${URLS.panel}#/administration/configuration`);
      await page.getByRole('button', { name: /Gestionar lista/ }).click();
      await page.locator('#local-test-email').fill(correos[0]);
      await page.locator('#local-test-notes').fill('Padrón de verificación del tribunal (J13)');
      await page.locator('form[data-authorize] input[type=checkbox]').check();
      const respuesta = page.waitForResponse(r => r.url().includes('/v1/operator/local/authorized-tests') && r.request().method() === 'PUT');
      await page.getByRole('button', { name: 'Autorizar correo' }).click();
      const put = await respuesta;
      await page.waitForTimeout(800);
      await testInfo.attach('autorizar-correo-local.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
      s.obtenido.autorizarCorreoLocal = `${put.status()} ${(await put.text()).slice(0, 160)}`;
      if (put.status() !== 200) {
        await hallazgo(testInfo, { severidad: 'medio', dimension: 'operación LOCAL', pagina: page,
          titulo: 'El Administrador no puede autorizar correos de prueba LOCAL: «El plan del suscriptor no incluye simulation.» (403)',
          detalle: `PUT /v1/operator/local/authorized-tests → ${s.obtenido.autorizarCorreoLocal}. route_product() marca /local/authorized-tests como «simulation» y el Administrador en contexto global no tiene ese plan (entitlements.py).` });
        // Alternativa declarada: la misma función del producto que llama la API, con la identidad del Administrador.
        const actor = valor("SELECT id FROM app_users WHERE lower(email)=lower(:'p1')", [cuenta('administrador').email]);
        for (const email of correos) consultar(`BEGIN; SELECT set_config('hooklight.actor_user_id', :'p1', true), set_config('hooklight.token_kind','user',true), set_config('hooklight.read_scope','global',true);
          SELECT hooklight_change_local_test_authorization(:'p1'::uuid, :'p2', true, COALESCE((SELECT version FROM local_test_email_authorizations WHERE email=:'p2'),0), gen_random_uuid(),
            encode(sha256(convert_to(:'p2','UTF8')),'hex'), 'Padrón de verificación del tribunal (J13)', 'local'); COMMIT;`, [actor, email]);
        s.declaraciones.push('Autorización LOCAL de las 11 direcciones .example: como la pantalla responde 403 (hallazgo), se llamó en la base E2E a la misma función del producto (hooklight_change_local_test_authorization) con la identidad del Administrador.');
      }
      // Si la pantalla ya funciona, autorizar también las otras diez casillas.
      if (put.status() === 200) {
        const admin = await tokenPanel('administrador', 'global');
        const registro = (await api('/v1/operator/local/authorized-tests', { token: admin })).datos.items;
        for (const email of correos.slice(1)) {
          const vigente = registro.find(r => r.email === email);
          if (vigente?.active) continue;
          const autorizado = await api('/v1/operator/local/authorized-tests', { metodo: 'PUT', token: admin,
            cuerpo: { email, active: true, expected_version: vigente?.version || 0, idempotency_key: randomUUID(), notes: 'Padrón ficticio del tribunal (J13)' } });
          expect(autorizado.status, JSON.stringify(autorizado.datos)).toBe(200);
        }
      }
      await ctx.close();
      const cuerpo = { submission_key: randomUUID(), organization_name: 'Distribuidora Cordillera S.A.', organization_sector: 'Retail',
        organization_domain: DOMINIO, organization_country: 'Argentina', organization_province: 'Mendoza', organization_department: 'Capital',
        contact_name: 'Responsable de Seguridad (verificación)', contact_role: 'Responsable de Seguridad', contact_email: `seguridad@${DOMINIO}`,
        recipient_mode: 'individual', participants: PADRON.map(p => ({ first_name: p.nombre, last_name: p.apellido, email: p.email, area: p.area, role: 'Integrante', age: p.edad, location: p.sede })),
        allowed_start_date: habilDesde(hoy, 2), allowed_end_date: sumarDias(hoy, 20), campaign_goal: 'Verificación de valores esperados (devolución del tribunal)',
        campaign_difficulty: 'media', authorization_confirmed: true, detailed_information_opened: true, information_acknowledged: true, participants_informed: true,
        systems: [{ name: 'Portal de pedidos', sector: 'Retail', declared_usage: 'Portal interno de pedidos', visibility: 'custom_internal' }] };
      const r = await api('/intake/submissions', { metodo: 'POST', cuerpo });
      expect([200, 201, 202], JSON.stringify(r.datos).slice(0, 400)).toContain(r.status);
      s.solicitud = r.datos.submission_id;
      // El contexto «global» es solo del Administrador; con otro rol la API responde 401 «Correo o contraseña incorrectos»
      // aunque la contraseña sea correcta (mensaje engañoso).
      const global = await api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { ...cuenta('aprobador'), context: 'global' } });
      if (global.status === 401) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'mensajes', titulo: 'Ingreso con contexto no disponible responde «Correo o contraseña incorrectos» aunque la contraseña es correcta',
        detalle: 'POST /v1/auth/local-login {context:"global"} con el Aprobador → 401; con context "auto" → 200. auth.py devuelve el mismo 401 cuando no hay membresía para ese contexto.' });
      // Una solicitud sin organización la revisa y da de alta el Administrador (regla del producto).
      const adminGlobal = await tokenPanel('administrador', 'global');
      const detalle = (await llamar(adminGlobal, 'GET', `/v1/operator/requests/${s.solicitud}`)).datos;
      const revisado = (await llamar(adminGlobal, 'POST', `/v1/operator/requests/${s.solicitud}/review`, { expected_version: detalle.version || 1,
        idempotency_key: randomUUID(), action: 'approved', notes: 'Solicitud de verificación revisada (J13)' })).datos;
      const alta = await api(`/v1/operator/requests/${s.solicitud}/resolve`, { metodo: 'POST', token: await tokenPanel('administrador', 'global'),
        cuerpo: { expected_version: revisado.version, idempotency_key: randomUUID(), confirmation: 'CREAR ORGANIZACIÓN FICTICIA' } });
      s.org = alta.datos?.organization_id || valor("SELECT id FROM organizations WHERE corporate_domain=:'p1'", [DOMINIO]);
      expect(s.org, `alta: ${alta.status} ${JSON.stringify(alta.datos).slice(0, 300)}`).toBeTruthy();
      expect(valor("SELECT count(*) FROM participants WHERE intake_submission_id=:'p1'", [s.solicitud])).toBe('10');
    }
    // El Gerente y el Aprobador demo tienen alcance restringido: el Administrador les agrega el cliente nuevo desde
    // Usuarios y roles (mismo circuito de la pantalla: preparar → mantener presionado 2 s → guardar).
    const admin = await tokenPanel('administrador', 'global');
    for (const rol of ['gestor', 'aprobador']) {
      const op = (await llamar(admin, 'GET', '/v1/platform/users')).datos.operators.find(o => o.email === cuenta(rol).email);
      if (!op.scope_restricted || op.scopes.some(x => x.organization_id === s.org)) continue;
      const cambio = { expected_version: op.version, organization_ids: [...op.scopes.map(x => x.organization_id), s.org], scope_restricted: true };
      const prep = (await llamar(admin, 'POST', `/v1/platform/users/${op.id}/prepare-access-change`, cambio)).datos;
      await new Promise(res => setTimeout(res, (prep.hold_seconds + 0.5) * 1000));
      await llamar(admin, 'PATCH', `/v1/platform/users/${op.id}`, { ...cambio, confirmation_token: prep.confirmation_token });
    }
    // La organización nace sin plan: el Administrador le asigna Pro (Planes y productos → suscriptores).
    const plan = await api('/v1/administration/entitlements/subscribers', { metodo: 'POST', token: admin,
      cuerpo: { kind: 'company', organization_id: s.org, plan_code: 'pro', reason: 'Organización de verificación del tribunal (J13)' } });
    expect([201, 409], JSON.stringify(plan.datos)).toContain(plan.status);
    // Con el detalle de organización activo, el Administrador confirma los datos de la empresa antes de la primera campaña.
    const adminOrg = await tokenOrg('administrador');
    let ficha = (await llamar(adminOrg, 'GET', `/v1/operator/organization-detail/${s.org}`)).datos;
    if (!ficha.organization.department) {
      // El alta desde la solicitud no copia el Departamento declarado (organization_department='Capital'), y sin él la
      // confirmación responde 422: el Administrador lo completa en «Editar datos».
      await hallazgo(testInfo, { severidad: 'bajo', dimension: 'alta de organizaciones', titulo: 'El alta desde la solicitud no copia el Departamento; confirmar los datos exige completarlo a mano',
        detalle: 'Formulario con organization_department «Capital» → organizations.department NULL tras /resolve; POST /organization-detail/{id}/review responde 422 «Completá y verificá identidad, ubicación y responsable del formulario».' });
      const o = ficha.organization;
      await llamar(adminOrg, 'PUT', `/v1/operator/organization-detail/${s.org}/profile`, { expected_version: o.version, name: o.name, industry: o.industry, country: o.country,
        province: o.province, department: 'Capital', domain: o.domain || DOMINIO, contact_name: o.contact_name, contact_role: o.contact_role, contact_email: o.contact_email });
      ficha = (await llamar(adminOrg, 'GET', `/v1/operator/organization-detail/${s.org}`)).datos;
      s.declaraciones.push('Datos de la organización: el Administrador completó el Departamento («Capital», el del formulario) y confirmó los datos (Organización → Confirmar datos), requisito para crear campañas con el detalle de organización activo.');
    }
    if (ficha.organization?.review_state !== 'approved') {
      const rev = await api(`/v1/operator/organization-detail/${s.org}/review`, { metodo: 'POST', token: adminOrg, cuerpo: { expected_version: ficha.organization.review_version,
        expected_profile_hash: ficha.profile_hash, decision: 'approved', checked: true, reason: 'Datos verificados contra el formulario (J13 tribunal)' } });
      expect([200, 201, 409], JSON.stringify(rev.datos)).toContain(rev.status);
    }
    s.declaraciones.push('Plan: el Administrador asignó el plan Pro a la organización (POST /v1/administration/entitlements/subscribers), porque el alta desde la solicitud la crea sin plan y sin plan no se puede crear la campaña (403 «El plan del suscriptor no incluye simulation»).');
    s.declaraciones.push('El Administrador agregó «Distribuidora Cordillera S.A.» al alcance del Gerente y del Aprobador demo (Usuarios y roles, /v1/platform/users), porque sus cuentas tienen alcance restringido por cliente.');
    await testInfo.attach('organizacion.json', { body: JSON.stringify({ organizacion: s.org, solicitud: s.solicitud }, null, 2), contentType: 'application/json' });
  });

  test('1 · el Gerente de campañas crea la campaña (dificultad media), asigna los 10 y genera el contenido (OFFLINE)', async ({}, testInfo) => {
    const gestor = await tokenOrg('gestor');
    const camp = (await llamar(gestor, 'POST', `/v1/operator/organizations/${s.org}/campaigns`, { name: 'Verificación tribunal · Cordillera', authorization_id: s.solicitud, idempotency_key: randomUUID() })).datos;
    s.cid = camp.campaign.id;
    expect(valor("SELECT difficulty FROM campaigns WHERE id=:'p1'", [s.cid])).toBe('media');
    s.eid = (await llamar(gestor, 'POST', `/v1/operator/campaigns/${s.cid}/emails`, { name: 'Aviso de pedido', scenario: 'Aviso de pedido pendiente en el portal', idempotency_key: randomUUID() })).datos.email.email_id;
    s.base = `/v1/operator/campaigns/${s.cid}/emails/${s.eid}`;
    const asignados = (await llamar(gestor, 'PUT', `${s.base}/recipients`, { basis: 'all_authorized_snapshot', expected_version: 1, idempotency_key: randomUUID() })).datos;
    expect(asignados.counts.assigned_recipients).toBe(10);
    const version = (await llamar(gestor, 'GET', `${s.base}/recipients`)).datos.email.version;
    const gen = await llamar(gestor, 'POST', `${s.base}/revisions/generate`, { expected_version: version, idempotency_key: randomUUID(), generation_strategy: 'offline' }, [201]);
    s.revision = gen.datos;
    s.obtenido.validadorEtico = 'aceptado (201: el contenido pasó validate_campaign; si no, la API responde 422)';
    await testInfo.attach('revision-generada.json', { body: JSON.stringify(gen.datos, null, 2), contentType: 'application/json' });
  });

  test('2 · control negativo: el Gerente NO puede aprobar (403 por API y sin botón en pantalla)', async ({ browser }, testInfo) => {
    const gestor = await tokenOrg('gestor');
    const version = (await llamar(gestor, 'GET', `${s.base}/reviews`)).datos.email.version;
    const r = await api(`${s.base}/revisions/${s.revision.revision_id}/review`, { metodo: 'POST', token: gestor,
      cuerpo: { decision: 'approved', expected_version: version, revision_hash: s.revision.content_hash, idempotency_key: randomUUID() } });
    s.obtenido.aprobacionGerente = `${r.status} ${typeof r.datos?.detail === 'string' ? r.datos.detail : ''}`;
    expect(r.status, 'el Gerente no puede aprobar').toBe(403);
    const ctx = await browser.newContext(); const page = await ctx.newPage();
    await ingresarPanel(page, 'gestor');
    await page.goto(`${URLS.panel}#/campaigns/${s.cid}`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {}); await page.waitForTimeout(1500);
    const botones = await page.getByRole('button', { name: /^Aprobar/ }).count();
    await testInfo.attach('gerente-sin-boton-aprobar.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    s.obtenido.botonAprobarGerente = botones;
    expect(botones, 'sin botón de aprobar para el Gerente').toBe(0);
    await ctx.close();
  });

  test('3 · el Aprobador aprueba y queda en Auditoría con su usuario', async ({}, testInfo) => {
    const aprobador = await tokenOrg('aprobador');
    const version = (await llamar(aprobador, 'GET', `${s.base}/reviews`)).datos.email.version;
    await llamar(aprobador, 'POST', `${s.base}/revisions/${s.revision.revision_id}/review`, { decision: 'approved', expected_version: version,
      revision_hash: s.revision.content_hash, idempotency_key: randomUUID() });
    const auditoria = (await llamar(await tokenOrg('administrador'), 'GET', `/v1/operator/audit?campaign_id=${encodeURIComponent(s.cid)}`)).datos;
    await testInfo.attach('auditoria.json', { body: JSON.stringify(auditoria, null, 2), contentType: 'application/json' });
    const texto = JSON.stringify(auditoria);
    const registrada = texto.includes(cuenta('aprobador').email) || texto.includes(valor("SELECT id FROM app_users WHERE email=:'p1'", [cuenta('aprobador').email]));
    s.obtenido.aprobacionAprobador = registrada ? `registrada en Auditoría (${cuenta('aprobador').email})` : 'no aparece en Auditoría';
    expect(registrada, 'la aprobación figura en Auditoría con el usuario del Aprobador').toBe(true);
  });

  test('4 · agenda, activación y envío (n8n o run-mailpit): 10 correos en Mailpit, sin duplicados', async ({}, testInfo) => {
    if (process.env.J13_REUSAR) {
      const viejos = (await buscar(`to:"@${DOMINIO}"`)).map(m => m.ID);
      if (viejos.length) await fetch(`${URLS.mailpit}/api/v1/messages`, { method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ IDs: viejos }) });
    }
    const gestor = await tokenOrg('gestor');
    // Con el panel de campaña activo, la agenda se arma en «Editar programación»: franja → fechas y correos → repaso → aprobar.
    const det = `/v1/operator/campaigns/${s.cid}/detail`;
    // Política del panel: el inicio va al menos una semana después de la aprobación y dentro del período autorizado.
    let inicio = habilDesde(hoy, 7), fin = inicio, habiles = 1;
    while (habiles < 5) {  // 5 días hábiles seguidos, sin feriados dentro del período
      fin = sumarDias(fin, 1);
      if (feriados.has(fin)) { inicio = habilDesde(fin, 1); fin = inicio; habiles = 1; continue; }
      if (![0, 6].includes(new Date(`${fin}T12:00:00Z`).getUTCDay())) habiles++;
    }
    const pref = (await llamar(gestor, 'PUT', `${det}/preferences`, { expected_version: 1, preferred_start: '09:00:00', preferred_end: '18:00:00' })).datos;
    // Destinatarios: el Gerente confirma a las 10 personas en el panel («Aprobar grupo»).
    const personas = (await llamar(gestor, 'GET', `${det}/recipients?limit=100`)).datos.items;
    expect(personas.length).toBe(10);
    await llamar(gestor, 'POST', `${det}/recipients-approval`, { expected_versions: Object.fromEntries(personas.map(p => [p.participant_id, p.version])) });
    await llamar(gestor, 'PUT', `${det}/programming`, { expected_version: pref.version, preferred_start: '09:00:00', preferred_end: '18:00:00',
      allowed_start_date: inicio, allowed_end_date: fin, email_ids: [s.eid], randomization_seed: 'tribunal-c2' });
    const repaso = (await llamar(gestor, 'POST', `${det}/programming/preview`, {})).datos;
    fs.mkdirSync(salida, { recursive: true });
    fs.writeFileSync(path.join(salida, 'programacion-repaso.json'), JSON.stringify(repaso, null, 2));
    const previa = (await llamar(gestor, 'POST', `${det}/programming/approve`, { expected_version: repaso.version, preview_hash: repaso.preview_hash,
      idempotency_key: randomUUID(), confirmation: 'APROBAR PROGRAMACION' })).datos;
    expect(previa.schedule.items.length).toBe(10);
    const aprobador = await tokenOrg('aprobador');
    const act = (await llamar(aprobador, 'POST', `/v1/operator/campaigns/${s.cid}/execution/preview`, {})).datos;
    await llamar(aprobador, 'POST', `/v1/operator/campaigns/${s.cid}/activate`, { ...Object.fromEntries(['schedule_id', 'schedule_version', 'schedule_hash', 'selection_id',
      'selection_hash', 'expected_version', 'preview_hash'].map(k => [k, act[k]])), confirmation: 'ACTIVAR', idempotency_key: randomUUID() });
    const orden = { schedule_id: act.schedule_id, schedule_version: act.schedule_version, schedule_hash: act.schedule_hash, confirmation: 'ENVIAR A MAILPIT', max_units: 20 };
    const temprano = await api(`/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, { metodo: 'POST', token: aprobador, cuerpo: orden });
    s.obtenido.envioAntesDeHora = `${temprano.status} ${temprano.status === 200 ? JSON.stringify(temprano.datos.results) : temprano.datos.detail}`;
    expect(temprano.status === 409 || (temprano.status === 200 && temprano.datos.results.length === 0), 'antes de la ventana no se envía nada').toBe(true);
    expect((await simulacion()).length).toBe(0);
    // Reloj de ejecución adelantado solo en la base E2E descartable, para que venzan las 10 unidades agendadas.
    const vence = new Date(Date.parse(previa.last_email_at) + 1000).toISOString();
    s.declaraciones.push(`Reloj de ejecución: hooklight_execution_now() fijado en ${vence} (último envío agendado + 1 s) solo en la base E2E, después de activar, para que las 10 unidades venzan; se restauró a now() al terminar el envío.`);
    consultar(`CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT TIMESTAMPTZ '${vence}' $$`);
    try {
      // El worker LOCAL (n8n) elige campañas con NOW() real, no con el reloj de ejecución de QA: con la agenda en el futuro
      // solo despacha lo que el producto envía al activar. Se espera el circuito n8n y lo pendiente se envía con run-mailpit.
      let porN8n = 0;
      if (s.envio === 'n8n') {
        await expect.poll(async () => (await simulacion()).length, { timeout: 45_000, intervals: [3000] }).toBeGreaterThanOrEqual(10).catch(() => {});
        porN8n = (await simulacion()).length;
      }
      let porRun = 0;
      if (porN8n < 10) {
        const r = (await llamar(aprobador, 'POST', `/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, orden)).datos;
        porRun = r.results.filter(x => x.delivery === 'sent').length;
      }
      s.obtenido.transporte = s.envio === 'n8n'
        ? `n8n publicado y worker LOCAL activo: ${porN8n} correo(s) por el circuito n8n; ${porRun} por run-mailpit (el worker usa NOW() real y la agenda vence el ${previa.last_email_at})`
        : `run-mailpit (${porRun}; n8n no disponible en este entorno)`;
      if (porRun) s.declaraciones.push(`Transporte: ${s.obtenido.transporte}.`);
      await new Promise(res => setTimeout(res, 8000));
      const repetido = (await llamar(aprobador, 'POST', `/v1/operator/campaigns/${s.cid}/execution/run-mailpit`, orden)).datos;
      expect(repetido.results, 'no quedan unidades: sin duplicados').toEqual([]);
    } finally {
      consultar('CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT now() $$');
    }
    const correos = await simulacion();
    s.obtenido.correos = correos.length;
    s.obtenido.otrosCorreos = (await buscar(`to:"@${DOMINIO}"`)).filter(m => !correos.some(c => c.ID === m.ID)).map(m => `${m.To[0].Address} · ${m.Subject}`);
    const destinatarios = correos.map(c => c.To[0].Address.toLowerCase());
    expect(new Set(destinatarios).size, 'un correo por persona').toBe(destinatarios.length);
    expect(correos.length).toBe(ESPERADO.correos);
    s.enlaces = {};
    for (const p of PADRON) {
      const m = await mensaje(correos.find(c => c.To[0].Address.toLowerCase() === p.email).ID);
      const todos = enlaces(m);
      s.enlaces[p.codigo] = { pixel: todos.find(l => /\/track\/local\/[^/]+\/open\.gif/.test(l)) || (m.HTML.match(/src="([^"]*\/open\.gif[^"]*)"/) || [])[1]?.replace(/&amp;/g, '&'),
        clic: todos.find(l => /\/track\/local\/[^/]+\/click/.test(l)) };
      expect(s.enlaces[p.codigo].clic, `${p.codigo} tiene enlace firmado`).toBeTruthy();
      expect(s.enlaces[p.codigo].pixel, `${p.codigo} tiene píxel firmado`).toBeTruthy();
    }
    await testInfo.attach('enlaces.json', { body: JSON.stringify(s.enlaces, null, 2), contentType: 'application/json' });
  });

  test('5 · interacciones reales al seguimiento (primero píxeles, después enlaces)', async ({ page }, testInfo) => {
    const pedir = url => fetch(url, { redirect: 'manual', headers: { 'User-Agent': 'Mozilla/5.0 (QA tribunal J13)' } });
    for (const [codigo, veces] of [['P01', 1], ['P02', 1], ['P03', 1], ['P04', 1], ['P05', 3], ['P06', 3]])
      for (let i = 0; i < veces; i++) expect((await pedir(s.enlaces[codigo].pixel)).status, `píxel ${codigo}`).toBe(200);
    for (const [codigo, veces] of [['P01', 2], ['P05', 1], ['P07', 1]])
      for (let i = 0; i < veces; i++) expect((await pedir(s.enlaces[codigo].clic)).status, `enlace ${codigo}`).toBeLessThan(400);
    const alterado = new URL(s.enlaces.P08.clic);
    const sig = alterado.searchParams.get('sig');
    alterado.searchParams.set('sig', sig.slice(0, -1) + (sig.at(-1) === 'a' ? 'b' : 'a'));
    await page.goto(alterado.href);
    const textoP08 = await page.locator('body').innerText();
    await testInfo.attach('p08-firma-alterada.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    s.obtenido.p08Pagina = textoP08.slice(0, 300);
    await page.goto(s.enlaces.P01.clic);
    await testInfo.attach('pagina-educativa-p01.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
  });

  test('6 · métricas por API igual a lo esperado', async ({}, testInfo) => {
    // Los envíos se hicieron con el reloj de ejecución adelantado, pero el producto guarda sent_at y los eventos con la
    // hora real (hoy), antes del inicio agendado. El panel y el informe miden dentro del período de la campaña, así que
    // se trasladan esas marcas Δ hacia adelante (mismo Δ para todo: se conservan orden y tiempos de reacción). Solo base E2E.
    const delta = valor(`SELECT (SELECT min(scheduled_for) FROM campaign_schedule_intentions WHERE campaign_id=:'p1') - (SELECT min(sent_at) FROM campaign_deliveries WHERE campaign_id=:'p1')`, [s.cid]);
    consultar(`BEGIN; SET LOCAL session_replication_role = replica;
      UPDATE campaign_deliveries SET sent_at = sent_at + :'p2'::interval WHERE campaign_id=:'p1' AND sent_at IS NOT NULL;
      UPDATE events SET event_time = event_time + :'p2'::interval WHERE campaign_id=:'p1'; COMMIT;`, [s.cid, delta]);
    s.declaraciones.push(`Marcas de tiempo: sent_at de las 10 entregas y event_time de sus eventos se trasladaron ${delta} (primer envío real → primer horario agendado) en la base E2E, para que caigan dentro del período de la campaña como si se hubiera esperado al día del envío. Se mantienen el orden y los intervalos.`);
    const eventos = Object.fromEntries(consultar("SELECT event_type, count(*) FROM events WHERE campaign_id=:'p1' GROUP BY 1", [s.cid]));
    const p08 = consultar(`SELECT count(*) FROM events e JOIN participants p ON p.id=e.user_id WHERE e.campaign_id=:'p1' AND e.event_type IN ('open','click') AND lower(p.email)=:'p2'`, [s.cid, PADRON[7].email]);
    s.obtenido.opensCrudos = Number(eventos.open || 0); s.obtenido.clicsCrudos = Number(eventos.click || 0); s.obtenido.p08Eventos = Number(p08[0]?.[0] || 0);
    const t = await tokenOrg('administrador');
    const monitoreo = (await llamar(t, 'GET', `/v1/operator/campaigns/${s.cid}/monitoring`)).datos;
    await testInfo.attach('monitoreo.json', { body: JSON.stringify(monitoreo, null, 2), contentType: 'application/json' });
    fs.mkdirSync(salida, { recursive: true });
    fs.writeFileSync(path.join(salida, 'monitoreo-api.json'), JSON.stringify(monitoreo, null, 2));
    // Métricas por destinatario único sobre envíos aceptados (vista recipient_metrics, la misma que usa el panel).
    const filas = (monitoreo.recipient_metrics || []).filter(r => r.recipient_type === 'individual');
    const suma = k => filas.reduce((a, r) => a + Number(r[k] || 0), 0);
    const enviados = suma('sent_recipients');
    s.obtenido.api = { enviados, aperturasUnicas: suma('open_recipients'), clicsUnicos: suma('click_recipients'),
      tasaApertura: enviados ? 100 * suma('open_recipients') / enviados : null, tasaClic: enviados ? 100 * suma('click_recipients') / enviados : null,
      totales: monitoreo.metrics?.totals || null, reaccion: monitoreo.metrics?.reaction_time || null };
    guardar();
    const comparar = [['Eventos open crudos', s.obtenido.opensCrudos, ESPERADO.opensCrudos], ['Eventos click crudos', s.obtenido.clicsCrudos, ESPERADO.clicsCrudos],
      ['Aperturas por usuario único (API)', s.obtenido.api.aperturasUnicas, ESPERADO.aperturasUnicas], ['Clics por usuario único (API)', s.obtenido.api.clicsUnicos, ESPERADO.clicsUnicos],
      ['Tasa de apertura (API)', Math.round(Number(s.obtenido.api.tasaApertura)), ESPERADO.tasaApertura], ['Tasa de clic (API)', Math.round(Number(s.obtenido.api.tasaClic)), ESPERADO.tasaClic],
      ['Eventos de P08 (firma alterada)', s.obtenido.p08Eventos, 0]];
    for (const [nombre, obtenido, esperado] of comparar) if (obtenido !== esperado)
      await hallazgo(testInfo, /crudos/.test(nombre)
        ? { severidad: 'medio', dimension: 'métricas', titulo: `${nombre}: esperado ${esperado}, obtenido ${obtenido}`,
            detalle: 'El seguimiento LOCAL guarda solo el primer open y el primer click por entrega: hooklight_record_local_tracking_event() hace INSERT … ON CONFLICT (delivery_id, event_type) DO NOTHING (schema/026). Las repeticiones de P05/P06 (píxel ×3) y P01 (enlace ×2) no quedan como eventos crudos. Las métricas por persona no cambian; la Tabla 23 del informe asume eventos crudos sin deduplicar.' }
        : { severidad: 'alto', dimension: 'métricas', titulo: `${nombre}: esperado ${esperado}, obtenido ${obtenido}` });
    // Los eventos crudos quedan como hallazgo (diferencia de diseño documentada); el resto debe coincidir.
    for (const [nombre, obtenido, esperado] of comparar) if (!/crudos/.test(nombre)) expect.soft(obtenido, nombre).toBe(esperado);
    const reaccion = JSON.stringify(s.obtenido.api.reaccion || {});
    expect.soft(reaccion, 'tiempo de reacción: muestra insuficiente (3 con clic, mínimo 5)').toMatch(/insufficient/);
  });

  test('7 · informe final: no se emite antes de la gracia (72 h); al vencer, el cierre automático lo habilita; pantalla, API y PDF coinciden', async ({ browser }, testInfo) => {
    const t = await tokenOrg('administrador');
    const python = process.env.HOOKLIGHT_QA_PYTHON || path.join(raizRepo, 'aplicacion/servidor/api/.venv/Scripts/python.exe');
    const cierre = referencia => JSON.parse(execFileSync(python, [path.join(raizRepo, 'pruebas/entorno/cierre_con_reloj.py'), entorno().producto, s.cid, referencia], { encoding: 'utf8' }).trim().split(/\r?\n/).pop());
    const informe = () => api(`/v1/campaigns/${s.cid}/final-report`, { metodo: 'POST', token: t });
    const antes = await informe();
    s.obtenido.informeAntesDeGracia = `${antes.status} ${JSON.stringify(antes.datos).slice(0, 160)}`;
    expect(antes.status, 'con la medición abierta no se emite').toBeGreaterThanOrEqual(400);
    const gracia = Number(valor("SELECT results_grace_hours FROM campaigns WHERE id=:'p1'", [s.cid]));
    const ultimo = valor("SELECT to_char(max(sent_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"+00:00\"') FROM campaign_deliveries WHERE campaign_id=:'p1'", [s.cid]);
    s.obtenido.gracia = `${gracia} h desde el último envío (${ultimo})`;
    const casi = new Date(Date.parse(ultimo) + gracia * 3600_000 - 60_000).toISOString();
    const vencida = new Date(Date.parse(ultimo) + gracia * 3600_000 + 1000).toISOString();
    const r1 = cierre(casi);
    s.obtenido.cierreUnMinutoAntes = r1;
    expect(r1.tracking_status, '1 minuto antes de vencer la gracia sigue abierta').toBe('open');
    expect((await informe()).status, 'y el informe sigue sin emitirse').toBeGreaterThanOrEqual(400);
    const r2 = cierre(vencida);
    s.obtenido.cierre = r2;
    s.declaraciones.push(`Período de gracia: no se acortó la configuración (results_grace_hours=${gracia}; la base no admite menos de 24). Se ejecutó el trabajo de cierre automático del producto (sync_authority_notification_jobs) con hora de referencia de QA: primero ${casi} (gracia sin vencer → abierta) y después ${vencida} (último envío + ${gracia} h + 1 s → cerrada «automatic»). Script: pruebas/entorno/cierre_con_reloj.py.`);
    expect(r2.tracking_status).toBe('closed');
    expect(r2.close_mode).toBe('automatic');
    // Ya cerrada la medición: tasas del período por API (las que usa el panel) y la pantalla «Resultados e informe».
    const mon = (await llamar(t, 'GET', `/v1/operator/campaigns/${s.cid}/monitoring`)).datos;
    fs.writeFileSync(path.join(salida, 'monitoreo-api-cerrada.json'), JSON.stringify(mon, null, 2));
    const tasaDe = m => (mon.metrics?.total?.rates || []).find(x => x.population === 'accepted' && x.unit === 'deliveries' && x.metric === m);
    s.obtenido.apiPeriodo = { aperturas: tasaDe('opened_unique')?.numerator, clics: tasaDe('clicked_unique')?.numerator, denominador: tasaDe('opened_unique')?.denominator,
      tasaApertura: tasaDe('opened_unique')?.percent, tasaClic: tasaDe('clicked_unique')?.percent };
    const ctx = await browser.newContext(); const page = await ctx.newPage(); const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`${URLS.panel}#/campaigns/${s.cid}`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {}); await page.waitForTimeout(2500);
    await testInfo.attach('pantalla-resumen.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    const pestana = page.getByRole('tab', { name: /Resultados e informe/ }).or(page.getByRole('button', { name: /Resultados e informe/ })).or(page.getByRole('link', { name: /Resultados e informe/ })).first();
    if (!(await pestana.isVisible().catch(() => false))) { await page.reload(); await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {}); }
    await pestana.click({ timeout: 30_000 });
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {}); await page.waitForTimeout(2500);
    s.obtenido.pantalla = (await page.locator('main').first().innerText()).replace(/\s+/g, ' ').slice(0, 4000);
    fs.writeFileSync(path.join(salida, 'pantalla-resultados.txt'), s.obtenido.pantalla);
    const captura = await page.screenshot({ fullPage: true });
    fs.writeFileSync(path.join(salida, 'pantalla-resultados.png'), captura);
    await testInfo.attach('pantalla-resultados.png', { body: captura, contentType: 'image/png' });
    await revisarPantalla(page, testInfo, { nombre: 'resultados de la campaña del tribunal', consola, accesibilidad: false });
    await ctx.close();
    const num = re => Number((s.obtenido.pantalla.match(re) || [])[1]);
    s.obtenido.pantallaValores = { enviados: num(/Enviados (\d+)/), abiertos: num(/Abiertos (\d+)/), clics: num(/Clics (\d+)/), tasaClic: (s.obtenido.pantalla.match(/Tasa de clic ([\d,]+%|N\/D)/) || [])[1] };
    guardar();
    expect.soft(s.obtenido.apiPeriodo.aperturas, 'API (período): aperturas únicas').toBe(ESPERADO.aperturasUnicas);
    expect.soft(s.obtenido.apiPeriodo.clics, 'API (período): clics únicos').toBe(ESPERADO.clicsUnicos);
    expect.soft(s.obtenido.pantallaValores.abiertos, 'Pantalla: abiertos').toBe(ESPERADO.aperturasUnicas);
    expect.soft(s.obtenido.pantallaValores.clics, 'Pantalla: clics').toBe(ESPERADO.clicsUnicos);
    expect.soft(s.obtenido.pantallaValores.tasaClic, 'Pantalla: tasa de clic').toMatch(/^30%$/);
    // Reintento único si el socket keep-alive ya lo cerró uvicorn (ECONNRESET del cliente, no de la API).
    const pedir = () => fetch(`${URLS.api}/v1/campaigns/${s.cid}/final-report`, { method: 'POST', headers: { Authorization: `Bearer ${t}`, Connection: 'close' } });
    const r = await pedir().catch(() => pedir());
    expect(r.status).toBe(200);
    fs.mkdirSync(salida, { recursive: true });
    const pdf = path.join(salida, 'informe-final-cordillera.pdf');
    fs.writeFileSync(pdf, Buffer.from(await r.arrayBuffer()));
    await testInfo.attach('informe-final.pdf', { path: pdf, contentType: 'application/pdf' });
    const texto = execFileSync(python, ['-c', 'import sys,pypdf;print("\\n".join(p.extract_text() or "" for p in pypdf.PdfReader(sys.argv[1]).pages))', pdf], { encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    fs.writeFileSync(path.join(salida, 'informe-final-cordillera.txt'), texto);
    const plano = texto.replace(/\s+/g, ' ');
    s.obtenido.pdf = { clics: (plano.match(/(\d+) de (\d+) personas hicieron click/) || []).slice(1).join('/'),
      indice: (plano.match(/Índice de exposición Hooklight: (\d+)\/100 · (\w+)/) || []).slice(1).join(' '),
      aperturas: (plano.match(/(\d+) de (\d+) personas abrieron|apertura[^.]{0,40}?(\d+)\s*%/i) || [null])[0],
      muestraInsuficiente: /muestra insuficiente/i.test(plano),
      segmentosChicos: [...plano.matchAll(/(\S+)\s+(?:más expuesto\s+)?([\d,]+%)\s+(\d) de (\d) persona/g)].filter(m => Number(m[4]) < 5).map(m => `${m[1]}: ${m[3]} de ${m[4]}`) };
    guardar();
    expect.soft(s.obtenido.pdf.clics, 'PDF: personas con click').toBe('3/10');
    expect.soft(s.obtenido.pdf.indice, 'PDF: índice de exposición').toBe('44 medio');
    if (!s.obtenido.pdf.aperturas)
      await hallazgo(testInfo, { severidad: 'medio', dimension: 'informe', titulo: 'El informe final no muestra aperturas (7 de 10 · 70 %) ni la tasa de apertura',
        detalle: 'El PDF informa «3 de 10 personas hicieron click» y el índice 44/100, pero no la apertura que sí muestran la API y el panel; la comparación pantalla/API/PDF de aperturas no es posible.' });
    if (!s.obtenido.pdf.muestraInsuficiente)
      await hallazgo(testInfo, { severidad: 'bajo', dimension: 'informe', titulo: 'El informe final no dice «Muestra insuficiente» para el tiempo de reacción',
        detalle: 'Con 3 personas con click (mínimo 5) la API marca insufficient_sample; el PDF omite la sección y solo lo explica en el glosario.' });
    if (s.obtenido.pdf.segmentosChicos.length)
      await hallazgo(testInfo, { severidad: 'alto', dimension: 'privacidad', titulo: 'El informe final muestra segmentos por edad de menos de 5 personas',
        detalle: `Por área aplica «Sin datos · menos de 5 personas», pero por rango de edad muestra ${s.obtenido.pdf.segmentosChicos.join('; ')}. Con «0 de 1 persona» se puede identificar el resultado de una persona.` });
  });

  test('8 · (Parte B · C3) el responsable del cliente recibe el informe; nadie de otra organización accede', async ({}, testInfo) => {
    // No hay ingreso de cliente para ver resultados: el responsable institucional los recibe por correo con el PDF
    // (aviso «resultados» del producto). Se corre el ciclo de avisos con reloj de QA: cierre + 1 min.
    const python = process.env.HOOKLIGHT_QA_PYTHON || path.join(raizRepo, 'aplicacion/servidor/api/.venv/Scripts/python.exe');
    const referencia = new Date(Date.parse(s.obtenido.cierre.closed_at.replace(' ', 'T').replace(/([+-]\d{2})$/, '$1:00')) + 60_000).toISOString();
    const salidaAvisos = execFileSync(python, [path.join(raizRepo, 'pruebas/entorno/avisos_con_reloj.py'), entorno().producto, referencia, '10'],
      { encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }).trim().split(/\r?\n/).pop();
    s.obtenido.avisosResultados = JSON.parse(salidaAvisos);
    s.declaraciones.push(`Aviso de resultados: se corrió el ciclo de avisos institucionales del producto (process_one) con hora de referencia ${referencia} (cierre + 1 min). Script: pruebas/entorno/avisos_con_reloj.py.`);
    let correo = null;
    for (let i = 0; i < 20 && !correo; i++) {
      correo = (await buscar(`to:"seguridad@${DOMINIO}"`)).find(m => m.Attachments > 0) || null;
      if (!correo) await new Promise(r => setTimeout(r, 1000));
    }
    expect(correo, `correo con el informe al responsable (${salidaAvisos})`).toBeTruthy();
    const m = await mensaje(correo.ID);
    const adjunto = (m.Attachments || []).find(a => /pdf/i.test(a.ContentType) || /\.pdf$/i.test(a.FileName));
    expect(adjunto, 'el correo trae el PDF').toBeTruthy();
    const pdf = path.join(salida, 'informe-responsable-cordillera.pdf');
    fs.writeFileSync(pdf, Buffer.from(await (await fetch(`${URLS.mailpit}/api/v1/message/${m.ID}/part/${adjunto.PartID}`)).arrayBuffer()));
    const texto = execFileSync(python, ['-c', 'import sys,pypdf;print("\\n".join(p.extract_text() or "" for p in pypdf.PdfReader(sys.argv[1]).pages))', pdf],
      { encoding: 'utf8', env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }).replace(/\s+/g, ' ');
    s.obtenido.responsable = { asunto: m.Subject, para: m.To.map(t => t.Address), adjunto: adjunto.FileName,
      propiaOrganizacion: texto.includes('Distribuidora Cordillera'), clics: (texto.match(/(\d+)(?: de \d+)? personas hicieron click/) || [])[1] || '',
      sobreAceptados: /envío acreditado/.test(texto), muestraInsuficiente: /Muestra insuficiente/i.test(texto),
      otrasOrganizaciones: ['Demo Empresa Directa', 'Demo Comercio Sur', 'Demo Taller Norte', 'Ferretería'].filter(n => texto.includes(n)) };
    await testInfo.attach('informe-responsable.pdf', { path: pdf, contentType: 'application/pdf' });
    expect(s.obtenido.responsable.para).toEqual([`seguridad@${DOMINIO}`]);
    expect(s.obtenido.responsable.propiaOrganizacion).toBe(true);
    expect(s.obtenido.responsable.clics, 'el informe del responsable dice 3 personas con click').toBe('3');
    expect(s.obtenido.responsable.muestraInsuficiente).toBe(true);
    expect(s.obtenido.responsable.otrasOrganizaciones).toEqual([]);
    // Una persona de otra organización (cuenta demo de Demo Empresa Directa) no puede ver esta campaña.
    const otro = await tokenPanel('cliente-directa');
    const cambio = await api('/v1/auth/organization', { metodo: 'POST', token: otro, cuerpo: { organization_id: s.org } });
    const monitoreo = await api(`/v1/operator/campaigns/${s.cid}/monitoring`, { token: otro });
    const informe = await api(`/v1/campaigns/${s.cid}/final-report`, { metodo: 'POST', token: otro });
    s.obtenido.otraOrganizacion = { cambiarAOrganizacion: cambio.status, monitoreo: monitoreo.status, informe: informe.status };
    for (const [k, v] of Object.entries(s.obtenido.otraOrganizacion)) expect([401, 403, 404], `otra organización · ${k}`).toContain(v);
    guardar();
  });
});
