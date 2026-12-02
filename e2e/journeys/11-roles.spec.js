// J11 · Roles y permisos: cada puesto ve y puede solo lo suyo (API y pantallas), y las rutas #/ del panel
//       llevan al login sin sesión y vuelven a la ruta pedida después de ingresar.
const { test, expect } = require('@playwright/test');
const { api, tokenPanel, ingresarPanel } = require('../soporte/sesion');
const { cuenta, URLS } = require('../soporte/entorno');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');

const OPERATIVO = ['#/global', '#/search', '#/review', '#/intakes', '#/organizations', '#/campaigns', '#/live', '#/recipients',
  '#/metrics', '#/activity', '#/account', '#/products/verify', '#/products/guard', '#/products/academy', '#/products/partner',
  '#/administration/', '#/administration/configuration', '#/administration/audit', '#/administration/partners',
  '#/administration/plans/subscribers'];
const PARTNER = ['#/overview', '#/clients', '#/campaigns', '#/requests', '#/authorizations', '#/metrics', '#/referrals', '#/account/password'];

// Lo que cada puesto puede leer por API (200) o no (403).
const MATRIZ = {
  administrador: { '/v1/operator/overview': 200, '/v1/platform/users': 200, '/v1/administration/entitlements': 200, '/v1/operator/audit': 200, '/v1/partner/overview': 200 }, // Hooklight audita a los Partners
  gestor: { '/v1/operator/overview': 200, '/v1/platform/users': 403, '/v1/administration/entitlements': 403, '/v1/partner/overview': 403 },
  aprobador: { '/v1/operator/overview': 200, '/v1/platform/users': 403, '/v1/administration/entitlements': 403, '/v1/partner/overview': 403 },
  analista: { '/v1/operator/overview': 200, '/v1/platform/users': 403, '/v1/administration/entitlements': 403, '/v1/partner/overview': 403 },
  'partner-admin': { '/v1/partner/overview': 200, '/v1/partner/commercial': 200, '/v1/operator/overview': 403, '/v1/platform/users': 403 },
  'partner-gestor': { '/v1/partner/overview': 200, '/v1/operator/overview': 403, '/v1/platform/users': 403 },
  'partner-analista': { '/v1/partner/overview': 200, '/v1/operator/overview': 403, '/v1/platform/users': 403 },
};

test.describe('J11 · Roles y permisos', () => {
  for (const [rol, esperado] of Object.entries(MATRIZ)) {
    test(`API: ${rol} accede solo a lo suyo`, async ({}, testInfo) => {
      const token = await tokenPanel(rol, 'auto');
      const real = {};
      for (const ruta of Object.keys(esperado)) real[ruta] = (await api(ruta, { token })).status;
      const distintos = Object.entries(esperado).filter(([ruta, codigo]) => (codigo === 200 ? real[ruta] !== 200 : real[ruta] < 400));
      if (distintos.length) await hallazgo(testInfo, { severidad: distintos.some(([, c]) => c !== 200) ? 'critico' : 'medio', dimension: 'permisos',
        titulo: `Permisos de ${rol} distintos a lo esperado`, detalle: distintos.map(([r, c]) => `${r}: esperado ${c}, real ${real[r]}`).join('\n') });
      expect(distintos.filter(([, c]) => c !== 200), 'ningún acceso indebido').toEqual([]);
    });
  }

  for (const rol of ['administrador', 'gestor', 'aprobador', 'analista']) {
    test(`pantallas del Operativo como ${rol}`, async ({ page }, testInfo) => {
      test.setTimeout(300_000);
      const consola = vigilarConsola(page);
      await ingresarPanel(page, rol);
      for (const ruta of OPERATIVO) {
        consola.length = 0;
        await page.goto(`${URLS.panel}${ruta}`);
        await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(800);
        const administrativa = ruta.startsWith('#/administration');
        if (administrativa && rol !== 'administrador') {
          const edita = await page.getByRole('button', { name: /Guardar configuración|\+ Crear operador|Cambiar plan|Habilitar add-on/ }).count();
          if (edita) await hallazgo(testInfo, { severidad: 'critico', dimension: 'permisos', titulo: `${rol} ve controles de administración en ${ruta}`, pagina: page });
          expect(edita).toBe(0);
        }
        await testInfo.attach(`${rol}${ruta.replace(/[#/]+/g, '-')}.png`, { body: await page.screenshot(), contentType: 'image/png' });
        await revisarPantalla(page, testInfo, { nombre: `Operativo ${ruta} (${rol})`, consola, accesibilidad: rol === 'administrador' });
      }
    });
  }

  for (const rol of ['partner-admin', 'partner-gestor', 'partner-analista']) {
    test(`pantallas del Partner como ${rol}`, async ({ page }, testInfo) => {
      test.setTimeout(240_000);
      const consola = vigilarConsola(page);
      await ingresarPanel(page, rol, { panel: 'partner' });
      for (const ruta of PARTNER) {
        consola.length = 0;
        await page.goto(`${URLS.api}/partner/${ruta}`);
        await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(800);
        if (rol === 'partner-analista') {
          const acciones = await page.getByRole('button', { name: /^(Lanzar|Aprobar|Invitar empresa|Guardar equipo)/ }).count();
          if (acciones) await hallazgo(testInfo, { severidad: 'alto', dimension: 'permisos', titulo: `El analista de Partner ve acciones en ${ruta}`, pagina: page });
        }
        await testInfo.attach(`${rol}${ruta.replace(/[#/]+/g, '-')}.png`, { body: await page.screenshot(), contentType: 'image/png' });
        await revisarPantalla(page, testInfo, { nombre: `Partner ${ruta} (${rol})`, consola, accesibilidad: rol === 'partner-admin' });
      }
    });
  }

  test('sin sesión, una ruta del panel pide login y después vuelve a esa ruta', async ({ page }, testInfo) => {
    test.setTimeout(600_000);
    for (const ruta of ['#/campaigns', '#/organizations', '#/metrics']) {
      await page.context().clearCookies();
      await page.goto('about:blank');
      await page.goto(`${URLS.panel}${ruta}`);
      await expect(page.locator('#local-login-form')).toBeVisible();
      const { email, password } = cuenta('administrador');
      for (let intento = 0; intento < 6; intento++) {
        await page.locator('#local-email').fill(email);
        await page.locator('#local-password').fill(password);
        const respuesta = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/auth/local-login');
        await page.getByRole('button', { name: 'Ingresar', exact: true }).click();
        const r = await respuesta;
        if (r.status() !== 429) break;
        await page.waitForTimeout((Number(r.headers()['retry-after']) || 30) * 1000 + 500); // freno por IP de los ingresos
      }
      await expect(page.locator('#local-login-form')).toBeHidden();
      await page.waitForTimeout(1000);
      const hash = new URL(page.url()).hash;
      if (hash !== ruta) await hallazgo(testInfo, { severidad: 'medio', dimension: 'enlaces',
        titulo: `Después de ingresar no vuelve a la ruta pedida (${ruta})`, detalle: `Quedó en ${hash || '(sin ruta)'}`, pagina: page });
      await page.evaluate(() => sessionStorage.clear());
    }
  });
});
