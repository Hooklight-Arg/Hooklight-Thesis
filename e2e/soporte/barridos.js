// Chequeos transversales sobre una pantalla ya cargada: idioma, consola, desborde, accesibilidad, [COMPLETAR].
const AxeBuilder = require('@axe-core/playwright').default;
const { hallazgo } = require('./hallazgos');

// Palabras en inglés que no deberían verse en la interfaz (palabras completas).
const INGLES = [
  'the', 'and', 'or', 'of', 'to', 'your', 'you', 'is', 'are', 'not', 'with', 'for', 'this', 'that', 'from',
  'loading', 'submit', 'cancel', 'save', 'delete', 'edit', 'settings', 'dashboard', 'login', 'logout',
  'sign in', 'sign up', 'sign out', 'password', 'username', 'search', 'next', 'previous', 'back', 'close',
  'not found', 'failed', 'success', 'successful', 'warning', 'required', 'invalid', 'unauthorized', 'forbidden',
  'please', 'click', 'here', 'select', 'upload', 'download', 'no data', 'unknown', 'request', 'response',
  'retry', 'try again', 'learn more', 'read more', 'more', 'less', 'show', 'hide', 'continue', 'confirm',
  'enabled', 'disabled', 'active', 'inactive', 'pending', 'approved', 'rejected', 'draft', 'sent', 'opened',
  'clicked', 'reported', 'campaign', 'campaigns', 'organization', 'organizations', 'user', 'users', 'report',
  'reports', 'overview', 'details', 'activity', 'metrics', 'home', 'welcome', 'today', 'yesterday', 'week',
  'month', 'year', 'none', 'empty', 'yes', 'true', 'false', 'name', 'date', 'status', 'type',
];
const ROTOS = ['undefined', 'null', 'NaN', '[object Object]', 'Infinity', '[COMPLETAR]', 'Traceback', 'Internal Server Error'];
// Nombres propios y términos técnicos aceptados.
const PERMITIDOS = new Set(['hooklight', 'verify', 'guard', 'academy', 'simulator', 'partner', 'partners', 'plus', 'pro',
  'gmail', 'outlook', 'google', 'microsoft', 'apple', 'grafana', 'mailpit', 'n8n', 'mssp', 'email', 'e-mail', 'online',
  'phishing', 'spam', 'link', 'links', 'login', 'web', 'mail', 'chrome', 'edge', 'pdf', 'csv', 'excel', 'api', 'sso', 'url']);
const PATRON = new RegExp(`(^|[^\\p{L}])(${INGLES.filter(p => !PERMITIDOS.has(p)).map(p => p.replace(/ /g, '\\s+')).join('|')})(?=$|[^\\p{L}])`, 'iu');

function vigilarConsola(page) {
  const errores = [];
  page.on('pageerror', e => errores.push(`pageerror: ${e.message}`));
  page.on('console', m => { if (m.type() === 'error') errores.push(`console.error: ${m.text()}`); });
  // Qué pedido falló (la consola solo dice el código).
  page.on('response', r => { if (r.status() >= 400 && !r.url().includes('favicon')) {
    const u = new URL(r.url()); errores.push(`HTTP ${r.status()} ${r.request().method()} ${u.pathname}`); } });
  return errores;
}

async function textosVisibles(page) {
  return page.evaluate(() => {
    const salida = [];
    const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const nodo = walker.currentNode; const padre = nodo.parentElement;
      if (!padre || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'CODE', 'PRE'].includes(padre.tagName) || padre.closest('[translate="no"],code,pre')) continue;
      const t = nodo.textContent.replace(/\s+/g, ' ').trim();
      if (t && visible(padre)) salida.push(t);
    }
    for (const el of document.querySelectorAll('[title],[aria-label],[placeholder],img[alt]')) {
      if (!visible(el) && !el.matches('button,a,input,select,textarea')) continue;
      for (const a of ['title', 'aria-label', 'placeholder', 'alt']) { const v = el.getAttribute(a); if (v && v.trim()) salida.push(v.trim()); }
    }
    salida.push(document.title);
    return [...new Set(salida)];
  });
}

function palabrasInglesas(textos) {
  const encontrados = [];
  for (const t of textos) {
    if (/^[\w.+-]+@[\w.-]+$/.test(t) || /^https?:\/\//.test(t)) continue;
    const m = t.match(PATRON);
    if (m) encontrados.push(`«${t.slice(0, 120)}» (palabra: ${m[2]})`);
  }
  return encontrados;
}

// opciones: { nombre, idioma=true, consola=errores[], desborde=true, accesibilidad=true, severidadIdioma='medio' }
async function revisarPantalla(page, testInfo, opciones) {
  const { nombre, consola, idioma = true, desborde = true, accesibilidad = true, severidadIdioma = 'medio' } = opciones;
  const textos = await textosVisibles(page);
  if (idioma) {
    const ingles = palabrasInglesas(textos);
    if (ingles.length) await hallazgo(testInfo, { severidad: severidadIdioma, dimension: 'idioma',
      titulo: `Texto en inglés visible en ${nombre}`, detalle: ingles.slice(0, 15).join('\n'), pagina: page });
  }
  const rotos = textos.filter(t => ROTOS.some(r => t.includes(r)));
  if (rotos.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'contenido',
    titulo: `Valores rotos o pendientes visibles en ${nombre}`, detalle: rotos.slice(0, 10).join('\n'), pagina: page });
  if (consola && consola.some(l => !l.startsWith('HTTP '))) await hallazgo(testInfo, { severidad: 'medio', dimension: 'consola',
    titulo: `Errores de consola en ${nombre}`, detalle: [...new Set(consola)].slice(0, 10).join('\n'), pagina: page });
  if (desborde) {
    const ancho = await page.evaluate(() => ({ doc: document.documentElement.scrollWidth, vista: innerWidth }));
    if (ancho.doc > ancho.vista + 1) await hallazgo(testInfo, { severidad: 'medio', dimension: 'responsive',
      titulo: `Desborde horizontal en ${nombre}`, detalle: `ancho del documento ${ancho.doc}px > ventana ${ancho.vista}px`, pagina: page });
  }
  if (accesibilidad) {
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    const graves = axe.violations.filter(v => ['critical', 'serious'].includes(v.impact));
    if (graves.length) await hallazgo(testInfo, { severidad: graves.some(v => v.impact === 'critical') ? 'medio' : 'bajo',
      dimension: 'accesibilidad', titulo: `Accesibilidad (axe) en ${nombre}`,
      detalle: graves.map(v => `${v.impact} · ${v.id}: ${v.help} (${v.nodes.length} elementos)`).join('\n'), pagina: page });
  }
  return textos;
}

module.exports = { vigilarConsola, revisarPantalla, textosVisibles, palabrasInglesas };
