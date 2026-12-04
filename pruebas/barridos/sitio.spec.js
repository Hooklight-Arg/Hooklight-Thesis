// Barrido del sitio público: idioma, consola, desborde, accesibilidad, enlaces, tiempos y referencia visual,
// en escritorio y celular, modo claro y oscuro.
const { test, expect } = require('@playwright/test');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla } = require('../soporte/barridos');
const { URLS } = require('../soporte/entorno');

const PAGINAS = ['/', '/planes', '/planes?aud=empresa&tramo=50', '/planes?aud=partner&plan=reseller', '/soluciones/verify.html',
  '/soluciones/guard.html', '/soluciones/academy.html', '/soluciones/simulator.html', '/soluciones/partner.html',
  '/guias/correo-falso-banco.html', '/guias/hice-clic.html', '/guias/whatsapp-urgente.html', '/terminos.html', '/privacidad.html',
  '/no-existe-e2e'];
const VISTAS = [['escritorio', 1440, 900], ['celular', 390, 844]];
const enlacesRevisados = new Map();

for (const [vista, ancho, alto] of VISTAS) {
  for (const tema of ['light', 'dark']) {
    test.describe(`${vista} · ${tema === 'light' ? 'claro' : 'oscuro'}`, () => {
      test.use({ viewport: { width: ancho, height: alto }, colorScheme: tema });
      for (const ruta of PAGINAS) {
        test(`sitio ${ruta}`, async ({ page }, testInfo) => {
          const consola = vigilarConsola(page);
          const inicio = Date.now();
          const r = await page.goto(ruta, { waitUntil: 'load' });
          const carga = Date.now() - inicio;
          if (ruta === '/no-existe-e2e') {
            expect(r.status()).toBe(404);
            await expect(page.locator('body')).toContainText(/no (existe|encontramos)|404/i);
          } else expect(r.status(), ruta).toBe(200);
          await page.waitForLoadState('networkidle', { timeout: 3000 }).catch(() => {});
          if (carga > 2000) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'rendimiento', titulo: `Carga lenta de ${ruta}`, detalle: `${carga} ms en local` });
          await revisarPantalla(page, testInfo, { nombre: `${ruta} (${vista}, ${tema})`, consola, accesibilidad: tema === 'light' });
          // Navegación por teclado: el primer Tab llega a un elemento con foco visible.
          await page.keyboard.press('Tab');
          const foco = await page.evaluate(() => { const e = document.activeElement; if (!e || e === document.body) return null;
            const s = getComputedStyle(e); return { tag: e.tagName, texto: (e.innerText || e.getAttribute('aria-label') || '').slice(0, 40), contorno: s.outlineStyle !== 'none' || s.boxShadow !== 'none' }; });
          if (!foco) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'accesibilidad', titulo: `Tab no enfoca nada en ${ruta}`, pagina: page });
          // Enlaces internos (una vez por destino).
          if (vista === 'escritorio' && tema === 'light') {
            const hrefs = await page.$$eval('a[href]', as => as.map(a => a.href));
            const rotos = [];
            for (const href of [...new Set(hrefs)]) {
              const u = new URL(href);
              if (!['127.0.0.1', 'localhost'].includes(u.hostname)) continue;
              const destino = u.origin + u.pathname + u.search;
              if (!enlacesRevisados.has(destino)) enlacesRevisados.set(destino, (await page.request.get(destino).catch(() => null))?.status() ?? 0);
              const estado = enlacesRevisados.get(destino);
              if (estado >= 400 || estado === 0) rotos.push(`${href} → ${estado}`);
              if (u.hash && u.pathname === new URL(page.url()).pathname && u.hash.length > 1 && !/^#(account|plan-|contact)/.test(u.hash.slice(1))) {
                const existe = await page.locator(`[id="${decodeURIComponent(u.hash.slice(1))}"], [name="${decodeURIComponent(u.hash.slice(1))}"]`).count();
                if (!existe) rotos.push(`${href} → ancla inexistente`);
              }
            }
            if (rotos.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'enlaces', titulo: `Enlaces rotos en ${ruta}`, detalle: rotos.join('\n') });
          }
          if ((vista === 'escritorio' && tema === 'light') || (vista === 'celular' && tema === 'dark')) {
            await page.evaluate(() => window.scrollTo(0, 0));
            await expect.soft(page).toHaveScreenshot(`sitio${ruta.replace(/[^a-z0-9]+/gi, '-')}-${vista}-${tema}.png`, { mask: [page.locator('video, [data-plan-price]')] });
          }
        });
      }
    });
  }
}
