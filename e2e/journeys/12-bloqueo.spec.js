// J12 · Fuerza bruta: bloqueo temporal y escalonado por CUENTA (3 → 5 → 10 → 15 min) además del freno por IP.
// El bloqueo por cuenta se prueba con la lista blanca del runner (no depende de la IP); el freno por IP, sin ella.
// Con la lista blanca ya no hacen falta las esperas de 5 minutos para liberar la IP.
// Para no esperar los minutos reales de cada bloqueo, en la base E2E descartable se adelanta su vencimiento;
// la escala completa 3/5/10/15 y el reinicio a las 24 h los cubre además test_login_lockout_postgres.py.
const { test, expect } = require('@playwright/test');
const { api, listaBlancaNavegador } = require('../soporte/sesion');
const { cuenta } = require('../soporte/entorno');
const { consultar, valor } = require('../soporte/base');
const { createHash } = require('node:crypto');
const claveCuenta = createHash('sha256').update(`panel:${cuenta('analista').email.toLowerCase()}`).digest('hex');

const ingresar = password => api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { email: cuenta('analista').email, password, context: 'auto' } });
const vencerBloqueos = () => consultar("UPDATE login_lockouts SET locked_until = now() - interval '1 second' WHERE locked_until > now()");

test.describe.serial('J12 · Bloqueo por fuerza bruta', () => {
  test.setTimeout(600_000);

  test('5 contraseñas incorrectas bloquean la cuenta 3 minutos, aunque después se use la correcta', async ({ page }) => {
    await listaBlancaNavegador(page);
    for (let i = 0; i < 4; i++) expect((await ingresar(`Incorrecta${i}x9`)).status).toBe(401);
    const quinta = await ingresar('Incorrecta4x9');
    expect(quinta.status).toBe(429);
    const retry = Number(quinta.headers.get('retry-after'));
    expect(retry).toBeGreaterThan(170); expect(retry).toBeLessThanOrEqual(180);
    expect(quinta.datos.detail).toMatch(/^Por seguridad, la cuenta quedó bloqueada unos minutos por varios intentos fallidos\. Volvé a intentar en 3 minutos\.$/);
    const correcta = await ingresar(cuenta('analista').password);
    expect(correcta.status, 'con la cuenta bloqueada tampoco entra la contraseña correcta').toBe(429);
    expect(correcta.datos.detail).toMatch(/bloqueada unos minutos/);
    // La pantalla de ingreso muestra el aviso en español.
    await page.goto('http://127.0.0.1:8010/operator/');
    await page.locator('#local-email').fill(cuenta('analista').email);
    await page.locator('#local-password').fill(cuenta('analista').password);
    await page.getByRole('button', { name: 'Ingresar', exact: true }).click();
    await expect(page.locator('#auth-message')).toContainText(/bloqueada unos minutos|Demasiados intentos/);
    // Otra cuenta no queda afectada por el bloqueo de esta (sí puede quedar frenada la IP).
    expect(Number(valor('SELECT count(*) FROM login_lockouts WHERE locked_until > now()'))).toBe(1);
  });

  test('el bloqueo escala: el siguiente escalón dura 5 minutos', async () => {
    vencerBloqueos();
    for (let i = 0; i < 4; i++) expect((await ingresar(`OtraMala${i}x9`)).status).toBe(401);
    const r = await ingresar('OtraMala4x9');
    expect(r.status).toBe(429);
    const retry = Number(r.headers.get('retry-after'));
    expect(retry).toBeGreaterThan(290); expect(retry).toBeLessThanOrEqual(300);
    expect(r.datos.detail).toMatch(/5 minutos/);
    expect(valor('SELECT max(level) FROM login_lockouts')).toBe('2');
  });

  test('al vencer se libera solo; un ingreso correcto borra el historial (no es permanente)', async () => {
    vencerBloqueos();
    const ok = await ingresar(cuenta('analista').password);
    expect(ok.status).toBe(200);
    expect(Number(valor("SELECT count(*) FROM login_lockouts WHERE key=decode(:'p1','hex')", [claveCuenta]))).toBe(0);
    expect((await ingresar('UnaSolaMala1')).status, 'después del ingreso correcto, un error vuelve a contar desde cero').toBe(401);
    expect(valor("SELECT level FROM login_lockouts WHERE key=decode(:'p1','hex')", [claveCuenta])).toBe('0');
  });

  test('el freno por IP sigue activo: 10 intentos cada 5 minutos con aviso en español', async () => {
    let r;
    for (let i = 0; i < 12; i++) {
      r = await api('/v1/auth/local-login', { metodo: 'POST', cuerpo: { email: `nadie-${i}@example.com`, password: 'NoExiste123x', context: 'auto' }, sinListaBlanca: true });
      if (r.status === 429) break;
    }
    expect(r.status).toBe(429);
    expect(r.datos.detail).toMatch(/^Demasiados intentos de ingreso\. Volvé a intentar en/);
    // La IP queda frenada 5 minutos solo para pedidos sin lista blanca; el resto de la suite la usa.
  });
});
