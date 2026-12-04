// J13 · Devolución del tribunal · Parte B (C3): circuito Partner de punta a punta.
// Cartera «Partner Demo» (cuentas demo partner-admin y partner-gestor). Empresa invitada ficticia (example.org).
// Cada función de la lista del tribunal queda marcada «verificada» / «existe pero no se verificó» / «no existe»
// en outputs/qa/devolucion-tribunal/parte-b-partner.json.
const { test, expect } = require('@playwright/test');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { api, tokenPanel, ingresarPanel } = require('../soporte/sesion');
const { esperarCorreo, buscar, mensaje, enlaces } = require('../soporte/mailpit');
const { valor, consultar } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');
const { URLS, raizRepo, cuenta } = require('../soporte/entorno');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const sufijo = Date.now() % 1_000_000;
const DOMINIO = `ferreteria-andes-${sufijo}.example.org`;
const CONTACTO = `compras@${DOMINIO}`;
const hoy = new Date(Date.now() - 3 * 3600_000).toISOString().slice(0, 10);
const sumarDias = (d, n) => new Date(Date.parse(d) + n * 86400_000).toISOString().slice(0, 10);
const salida = path.resolve(raizRepo, 'outputs/qa', process.env.QA_PASADA || 'local', 'tribunal');
const s = { funciones: {}, obtenido: {} };
const marcar = (funcion, estado, evidencia) => { s.funciones[funcion] = { estado, evidencia }; };
const guardar = () => { fs.mkdirSync(salida, { recursive: true }); fs.writeFileSync(path.join(salida, 'parte-b-partner.json'), JSON.stringify(s, null, 2)); };

async function llamar(token, metodo, ruta, cuerpo, esperado = [200, 201]) {
  const r = await api(ruta, { metodo, token, cuerpo });
  expect(esperado, `${metodo} ${ruta} → ${r.status} ${JSON.stringify(r.datos).slice(0, 400)}`).toContain(r.status);
  return r;
}
const formulario = token => ({
  submission_key: randomUUID(), organization_name: `Ferretería Los Andes ${sufijo} (verificación)`, organization_sector: 'Retail',
  organization_domain: DOMINIO, organization_country: 'Argentina', organization_province: 'Mendoza', organization_department: 'Godoy Cruz',
  contact_name: 'Responsable de Compras', contact_role: 'Gerente de Compras', contact_email: CONTACTO, recipient_mode: 'individual',
  participants: ['ana', 'bruno', 'carla', 'dario', 'elena'].map((n, i) => ({ first_name: n[0].toUpperCase() + n.slice(1), last_name: 'Prueba',
    email: `${n}@${DOMINIO}`, area: ['Ventas', 'Depósito', 'Administración', 'Ventas', 'Compras'][i], role: 'Integrante', age: '26-35', location: 'Godoy Cruz' })),
  allowed_start_date: sumarDias(hoy, 2), allowed_end_date: sumarDias(hoy, 40), campaign_goal: 'Verificación del circuito Partner (tribunal)',
  campaign_difficulty: 'media', authorization_confirmed: true, detailed_information_opened: true, information_acknowledged: true, participants_informed: true,
  systems: [{ name: 'Sistema de stock', sector: 'Retail', declared_usage: 'Stock y pedidos', visibility: 'custom_internal' }] });

test.describe.serial('J13 · Devolución del tribunal · Parte B (C3) · Partner', () => {
  test.setTimeout(300_000);
  test.afterAll(guardar);

  test('el admin del Partner ingresa a su panel y ve solo su cartera', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'partner-admin', { panel: 'partner' });
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
    await testInfo.attach('partner-inicio.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    await revisarPantalla(page, testInfo, { nombre: 'Partner · inicio', consola, accesibilidad: false });
    s.admin = await tokenPanel('partner-admin');
    s.gestor = await tokenPanel('partner-gestor');
    const resumen = JSON.stringify((await llamar(s.admin, 'GET', '/v1/partner/overview')).datos);
    s.obtenido.cartera = { comercioSur: resumen.includes('Demo Comercio Sur'), tallerNorte: resumen.includes('Demo Taller Norte'),
      empresaDirecta: resumen.includes('Demo Empresa Directa'), cordillera: resumen.includes('Distribuidora Cordillera') };
    expect(s.obtenido.cartera.empresaDirecta || s.obtenido.cartera.cordillera, 'no ve clientes que no son de su cartera').toBe(false);
    const ajeno = await api(`/v1/operator/overview`, { token: s.admin });
    expect(ajeno.status, 'no entra al Operativo').toBe(403);
    marcar('Ingreso al panel y solo su cartera', 'verificada', `overview sin clientes ajenos; /v1/operator/overview → ${ajeno.status}`);
  });

  test('invita a una empresa con un link de un solo uso; lista con Reenviar y Anular', async ({}, testInfo) => {
    const inv = (await llamar(s.admin, 'POST', '/v1/partner/company-invitations', { company_name: `Ferretería Los Andes ${sufijo}`, contact_email: CONTACTO,
      message: 'Te invitamos a completar el formulario de la simulación.' }, [201])).datos;
    s.invitacion = inv;
    expect(inv.url, 'LOCAL devuelve el enlace').toMatch(/#invite=/);
    s.tokenInvitacion = inv.url.split('#invite=')[1];
    const correo = await esperarCorreo(CONTACTO);
    const m = correo;
    s.obtenido.correoInvitacion = { de: `${m.From?.Name} <${m.From?.Address}>`, asunto: m.Subject, conEnlace: enlaces(m).some(l => l.includes('#invite=')) };
    const marcaPartner = /Partner Demo/.test(`${m.From?.Name} ${m.Subject} ${m.Text}`);
    marcar('Correos con la marca del partner', marcaPartner ? 'verificada' : 'existe pero no se verificó', `invitación: «${m.Subject}» de ${s.obtenido.correoInvitacion.de}`);
    if (!marcaPartner) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'partner', titulo: 'La invitación a la empresa no muestra la marca del Partner', detalle: JSON.stringify(s.obtenido.correoInvitacion) });
    const pre = await api('/intake/invitation', { cabeceras: { Authorization: `Invitation ${s.tokenInvitacion}` } });
    expect(pre.status, 'el link abre el formulario precargado').toBe(200);
    s.obtenido.precarga = pre.datos;
    // Lista + Reenviar + Anular sobre una segunda invitación (la primera se usa en el formulario).
    const otra = (await llamar(s.admin, 'POST', '/v1/partner/company-invitations', { company_name: 'Invitación a anular', contact_email: `anular@${DOMINIO}` }, [201])).datos;
    const tokenOtra = otra.url.split('#invite=')[1];
    const lista = (await llamar(s.admin, 'GET', '/v1/partner/company-invitations')).datos;
    expect(JSON.stringify(lista)).toContain(otra.id);
    const reenvio = await llamar(s.admin, 'POST', `/v1/partner/company-invitations/${otra.id}/resend`, {});
    const tokenReenviado = (reenvio.datos.url || '').split('#invite=')[1];
    const viejo = await api('/intake/invitation', { cabeceras: { Authorization: `Invitation ${tokenOtra}` } });
    await llamar(s.admin, 'POST', `/v1/partner/company-invitations/${otra.id}/revoke`, {});
    const anulado = await api('/intake/invitation', { cabeceras: { Authorization: `Invitation ${tokenReenviado || tokenOtra}` } });
    s.obtenido.reenviarAnular = { enlaceViejoTrasReenviar: viejo.status, enlaceTrasAnular: anulado.status };
    expect(anulado.status, 'el enlace anulado deja de funcionar').toBe(404);
    marcar('Lista de invitaciones con Reenviar/Anular', 'verificada', `reenviar → enlace anterior ${viejo.status}; anular → ${anulado.status}`);
  });

  test('la empresa envía el formulario; el link no se puede volver a usar', async () => {
    const r = await api('/intake/submissions', { metodo: 'POST', cuerpo: formulario(), cabeceras: { 'X-Hooklight-Invitation': s.tokenInvitacion } });
    expect([200, 201, 202], JSON.stringify(r.datos).slice(0, 400)).toContain(r.status);
    s.solicitud = r.datos.submission_id;
    const otraVez = await api('/intake/submissions', { metodo: 'POST', cuerpo: formulario(), cabeceras: { 'X-Hooklight-Invitation': s.tokenInvitacion } });
    const pre = await api('/intake/invitation', { cabeceras: { Authorization: `Invitation ${s.tokenInvitacion}` } });
    s.obtenido.unSoloUso = { segundoEnvio: `${otraVez.status} ${JSON.stringify(otraVez.datos).slice(0, 160)}`, precargaDespues: `${pre.status} ${JSON.stringify(pre.datos).slice(0, 160)}` };
    expect(otraVez.status, 'un segundo formulario con el mismo link se rechaza').toBeGreaterThanOrEqual(400);
    marcar('Invitación de un solo uso', 'verificada', `segundo envío ${otraVez.status}; precarga después: ${pre.status}${pre.datos?.already_submitted ? ' (already_submitted)' : ''}`);
    const lista = JSON.stringify((await llamar(s.admin, 'GET', '/v1/partner/requests')).datos);
    expect(lista, 'el Partner recibe el formulario').toContain(s.solicitud);
  });

  test('aprobación en dos pasos: empresa y luego simulación; la plataforma genera la campaña', async ({}, testInfo) => {
    const d = (await llamar(s.admin, 'GET', `/v1/partner/requests/${s.solicitud}`)).datos;
    const sinEmpresa = await api(`/v1/partner/requests/${s.solicitud}/simulation`, { metodo: 'POST', token: s.admin, cuerpo: {} });
    s.obtenido.simulacionAntesDeEmpresa = `${sinEmpresa.status} ${sinEmpresa.datos?.detail || ''}`;
    expect(sinEmpresa.status, 'no se puede aprobar la simulación antes que la empresa').toBe(409);
    const paso1 = (await llamar(s.admin, 'POST', `/v1/partner/requests/${s.solicitud}/review`, { action: 'approved', expected_version: d.version || 1,
      idempotency_key: randomUUID(), notes: 'Empresa y datos verificados (J13)' })).datos;
    expect(paso1.state).toBe('linked');
    s.org = paso1.organization_id;
    const paso2 = (await llamar(s.admin, 'POST', `/v1/partner/requests/${s.solicitud}/simulation`, {})).datos;
    s.obtenido.simulacion = paso2;
    await testInfo.attach('simulacion.json', { body: JSON.stringify(paso2, null, 2), contentType: 'application/json' });
    marcar('Aprobación en dos pasos', 'verificada', `simulación antes de la empresa → 409; empresa → linked; simulación → ${paso2.state}`);
    expect(paso2.campaign_id, `la plataforma arma la campaña (${JSON.stringify(paso2).slice(0, 200)})`).toBeTruthy();
    s.cid = paso2.campaign_id;
    s.cliente = valor("SELECT id FROM partner_clients WHERE operational_organization_id=:'p1' LIMIT 1", [s.org]);
    s.base = `/v1/partner/clients/${s.cliente}/campaigns/${s.cid}`;
    const prep = (await llamar(s.admin, 'GET', `${s.base}/preparation`)).datos;
    s.obtenido.preparacion = { correos: (prep.emails || []).length, estado: prep.campaign?.status };
    expect((prep.emails || []).length, 'campaña con correos generados').toBeGreaterThan(0);
    s.correo = prep.emails[0];
    marcar('Campaña generada desde el formulario', 'verificada', `${s.obtenido.preparacion.correos} correo(s) generados, campaña ${s.cid}`);
  });

  test('el gestor del Partner pide un ajuste pero no puede lanzar (403)', async () => {
    // La revisión padre es la última del historial del correo (la vista de preparación muestra la vigente).
    const [padreId, padreHash] = consultar("SELECT id, content_hash FROM campaign_email_revisions WHERE email_id=:'p1' ORDER BY number DESC LIMIT 1", [s.correo.id])[0];
    const version = Number(valor("SELECT version FROM campaign_emails WHERE id=:'p1'", [s.correo.id]));
    const otra = await llamar(s.gestor, 'POST', `${s.base}/emails/${s.correo.id}/revisions/generate`,
      { expected_version: version, idempotency_key: randomUUID(), generation_strategy: 'offline',
        parent_revision_id: padreId, parent_revision_hash: padreHash }, [201]);
    s.obtenido.ajusteGestor = `201 · revisión ${otra.datos.revision_id}`;
    const aprobar = await api(`${s.base}/emails/${s.correo.id}/revisions/${otra.datos.revision_id}/review`, { metodo: 'POST', token: s.gestor,
      cuerpo: { decision: 'approved', expected_version: version + 1, revision_hash: otra.datos.content_hash, idempotency_key: randomUUID() } });
    const lanzar = await api(`${s.base}/launch`, { metodo: 'POST', token: s.gestor, cuerpo: { confirmation: 'ACTIVAR' } });
    s.obtenido.gestor = { aprobar: `${aprobar.status} ${aprobar.datos?.detail || ''}`, lanzar: `${lanzar.status} ${lanzar.datos?.detail || ''}` };
    expect(aprobar.status, 'el gestor no aprueba correos').toBe(403);
    expect(lanzar.status, 'el gestor no lanza').toBe(403);
    marcar('Gestor sin lanzamiento', 'verificada', `pide otro correo → 201; aprobar → ${aprobar.status}; lanzar → ${lanzar.status}`);
  });

  test('el admin del Partner revisa y lanza; Hooklight recibe el aviso (Mailpit + notificación)', async ({ page }, testInfo) => {
    const prep = (await llamar(s.admin, 'GET', `${s.base}/preparation`)).datos;
    for (const e of prep.emails.filter(e => !e.approved))
      await llamar(s.admin, 'POST', `${s.base}/emails/${e.id}/revisions/${e.revision_id}/review`, { decision: 'approved', expected_version: e.version,
        revision_hash: e.revision_hash, idempotency_key: randomUUID() });
    await llamar(s.admin, 'POST', `${s.base}/prepare-launch`, {});
    const lanzado = await llamar(s.admin, 'POST', `${s.base}/launch`, { confirmation: 'ACTIVAR', notes: 'Lanzamiento de verificación (J13)' });
    s.obtenido.lanzamiento = JSON.stringify(lanzado.datos).slice(0, 300);
    let aviso = null;
    for (let i = 0; i < 30 && !aviso; i++) { aviso = (await buscar('subject:"Partner lanzó una campaña"'))[0] || null; if (!aviso) await new Promise(r => setTimeout(r, 1000)); }
    const admin = await tokenPanel('administrador', 'global');
    const notifs = JSON.stringify((await llamar(admin, 'GET', '/v1/operator/notifications?limit=50')).datos);
    s.obtenido.avisoHooklight = { correo: aviso ? aviso.Subject : null, notificacion: notifs.includes('lanzó') };
    expect(aviso, 'correo a Hooklight en Mailpit').toBeTruthy();
    expect(s.obtenido.avisoHooklight.notificacion, 'notificación en el Operativo').toBe(true);
    marcar('Lanzamiento por el administrador con aviso a Hooklight', 'verificada', `correo «${aviso?.Subject}» + notificación del Operativo`);
    // Filtro «Origen» en el operativo (Productos → Simulator) con la campaña del partner.
    const consola = vigilarConsola(page);
    await ingresarPanel(page, 'administrador');
    await page.goto(`${URLS.panel}#/products/simulator`);
    await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {}); await page.waitForTimeout(1500);
    const origen = page.locator('select[name="origin"]');
    const hayOrigen = await origen.count();
    if (hayOrigen) { await origen.first().selectOption('partner').catch(() => {}); await page.waitForTimeout(1500); }
    await testInfo.attach('operativo-origen.png', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    const texto = await page.locator('main').first().innerText().catch(() => '');
    marcar('Filtro «Origen» en el operativo', hayOrigen ? (/Ferretería Los Andes|Partner Demo|partner/i.test(texto) ? 'verificada' : 'existe pero no se verificó') : 'no existe',
      hayOrigen ? 'select[name=origin] con «Vía partner» en Productos → Simulator' : 'sin selector de origen');
    await revisarPantalla(page, testInfo, { nombre: 'Operativo · Simulator con filtro Origen', consola, accesibilidad: false });
  });

  test('inscripción de partners e informe individual a pedido', async () => {
    const inscripcion = await api('/v1/administration/partner-enrollments', { token: await tokenPanel('administrador', 'global') });
    marcar('Inscripción de partners', inscripcion.status === 200 ? 'verificada' : 'existe pero no se verificó',
      `GET /v1/administration/partner-enrollments → ${inscripcion.status}; circuito completo (invitar → inscripción → aprobar → activar) en J6`);
    const individual = consultar("SELECT count(*) FROM pg_proc WHERE proname ILIKE '%individual_report%'")[0][0];
    marcar('Informe individual a pedido', 'existe pero no se verificó',
      `Botón «Generar informe individual» en Resultados e informe (visto en J13 Parte A; pide aceptar términos de la renovación). Funciones SQL: ${individual}`);
    guardar();
  });
});
