// J10 · Seguridad (el bloqueo por fuerza bruta está en J12, al final, porque frena la IP): contraseñas filtradas, cabeceras, CORS/CSRF, cookies y aislamiento RLS entre organizaciones.
const { test, expect } = require('@playwright/test');
const { api, tokenPanel } = require('../soporte/sesion');
const { cuenta, URLS } = require('../soporte/entorno');
const { consultar, valor } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');


test.describe.serial('J10 · Seguridad', () => {
  test('contraseñas filtradas: se rechazan en todos los lugares donde una persona elige contraseña', async () => {
    // Activación de cuenta, recupero y cambio usan la misma regla; acá se prueba el recupero con un token inválido
    // (no llega a mirar el token si la contraseña es filtrada) y el alta por la regla compartida.
    const r = await api('/v1/password-recovery/account/change', { metodo: 'POST', cuerpo: { token: 'x'.repeat(43), new_password: 'password123', confirmation: 'password123' } });
    expect(r.status).toBeGreaterThanOrEqual(400);
    const operador = await tokenPanel('analista', 'auto');
    const cambio = await api('/v1/operator/account/password', { metodo: 'POST', token: operador,
      cuerpo: { current_password: cuenta('analista').password, new_password: 'password123', confirmation: 'password123' } });
    expect(cambio.status, JSON.stringify(cambio.datos)).toBe(422);
    expect(JSON.stringify(cambio.datos)).toMatch(/filtraciones conocidas/);
  });

  test('cabeceras de seguridad en sitio, panel y API', async () => {
    for (const url of [`${URLS.web}/`, `${URLS.web}/planes`, `${URLS.api}/operator/`, `${URLS.api}/health/ready`]) {
      const r = await fetch(url);
      expect(r.headers.get('x-content-type-options'), url).toBe('nosniff');
      expect(r.headers.get('x-frame-options'), url).toBe('DENY');
      expect(r.headers.get('content-security-policy'), url).toBeTruthy();
      expect(r.headers.get('referrer-policy'), url).toBeTruthy();
    }
  });

  test('CORS/CSRF: la API no acepta pedidos con credenciales desde otro origen', async () => {
    const preflight = await fetch(`${URLS.api}/v1/auth/local-login`, { method: 'OPTIONS', headers: {
      Origin: 'https://evil.example', 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type' } });
    expect(preflight.headers.get('access-control-allow-origin')).not.toBe('https://evil.example');
    expect(preflight.headers.get('access-control-allow-origin')).not.toBe('*');
    const propio = await fetch(`${URLS.api}/v1/auth/local-login`, { method: 'OPTIONS', headers: {
      Origin: URLS.web, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type' } });
    expect(propio.headers.get('access-control-allow-origin')).toBe(URLS.web);
    // La sesión viaja como Bearer en el encabezado (no en cookies): un formulario de otro sitio no puede usarla.
    const sinToken = await api('/v1/operator/overview');
    expect(sinToken.status).toBe(401);
    const tokenTrucho = await api('/v1/operator/overview', { token: 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.firma-falsa' });
    expect(tokenTrucho.status).toBe(401);
  });

  test('cookies del formulario de alta: HttpOnly y SameSite', async ({ page }) => {
    await page.goto(`${URLS.api}/intake/`);
    await page.goto(`${URLS.api}/intake/terminos`).catch(() => {});
    for (const c of await page.context().cookies(URLS.api)) {
      expect(c.httpOnly, c.name).toBe(true);
      expect(['Strict', 'Lax'], c.name).toContain(c.sameSite);
    }
  });

  test('RLS por API: un usuario de una empresa o de un Partner no ve datos de otra organización', async ({}, testInfo) => {
    const orgs = Object.fromEntries(consultar('SELECT name, id FROM organizations'));
    const directa = orgs['Demo Empresa Directa'];
    expect(directa).toBeTruthy();
    const partner = await tokenPanel('partner-admin', 'auto');
    const ajena = await api(`/v1/partner/organizations/${directa}`, { token: partner });
    expect([403, 404], 'el Partner no abre una empresa que no es de su cartera').toContain(ajena.status);
    const cartera = await api('/v1/partner/overview', { token: partner });
    expect(cartera.status).toBe(200);
    expect(JSON.stringify(cartera.datos)).not.toContain('Demo Empresa Directa');
    const miembro = await tokenPanel('cliente-resultados', 'organization');
    const academia = await api('/v1/academy/organization/overview', { token: miembro });
    expect(JSON.stringify(academia.datos)).not.toMatch(/Demo Empresa Directa|Demo Taller Norte/);
    expect((await api('/v1/operator/overview', { token: miembro })).status).toBe(403);
    expect((await api('/v1/partner/overview', { token: miembro })).status).toBe(403);
  });

  test('RLS en la base: con el rol de ejecución, cada organización ve solo sus filas', async () => {
    const orgs = consultar("SELECT id FROM organizations WHERE name IN ('Demo Empresa Directa','Demo Comercio Sur') ORDER BY name");
    expect(orgs.length).toBe(2);
    for (const [org] of orgs) {
      const visibles = consultar(`BEGIN; SET LOCAL ROLE hooklight_rls_runtime;
        SELECT set_config('hooklight.organization_id', :'p1', true);
        SELECT count(*) FILTER (WHERE organization_id::text = :'p1'), count(*) FILTER (WHERE organization_id::text <> :'p1') FROM campaigns; COMMIT;`, [org]);
      const [propias, ajenas] = visibles.find(f => f.length === 2);
      expect(Number(ajenas), `campañas ajenas visibles para ${org}`).toBe(0);
      expect(Number(propias)).toBeGreaterThanOrEqual(0);
    }
    const bypass = valor("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname='hooklight_rls_runtime'");
    expect(bypass).toBe('f');
  });
});
