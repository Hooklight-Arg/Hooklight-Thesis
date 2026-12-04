// Barrido de lo que no es pantalla: todos los correos capturados en la corrida, el PDF de informe,
// README/presentación del repo, tableros de Grafana y nombres de los workflows de n8n.
const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { buscar, mensaje, enlaces } = require('../soporte/mailpit');
const { tokenPanel } = require('../soporte/sesion');
const { hallazgo } = require('../soporte/hallazgos');
const { palabrasInglesas } = require('../soporte/barridos');
const { entorno, URLS, raizRepo } = require('../soporte/entorno');

const producto = () => entorno().producto;

test('correos: español, enlaces vivos y sin marcadores pendientes', async ({ request }, testInfo) => {
  const lista = await buscar('');
  expect(lista.length, 'la corrida generó correos').toBeGreaterThan(0);
  const vistos = new Set();
  for (const item of lista) {
    const m = await mensaje(item.ID);
    const clave = m.Subject.replace(/\d+/g, '#');
    const texto = `${m.Subject}\n${m.Text || ''}`;
    if (!vistos.has(clave)) {
      vistos.add(clave);
      const ingles = palabrasInglesas(texto.split(/\n+/).map(l => l.trim()).filter(Boolean));
      if (ingles.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'idioma', titulo: `Correo «${m.Subject}» con inglés`, detalle: ingles.slice(0, 8).join('\n') });
      if (/\[COMPLETAR\]|undefined|null|\{\{/i.test(texto + (m.HTML || ''))) await hallazgo(testInfo, { severidad: 'medio', dimension: 'contenido', titulo: `Correo «${m.Subject}» con marcadores sin completar` });
    }
    for (const enlace of enlaces(m)) {
      const u = new URL(enlace);
      if (!['127.0.0.1', 'localhost'].includes(u.hostname) || u.pathname.includes('/track/')) continue;
      const r = await request.get(u.origin + u.pathname).catch(() => null);
      if (!r || r.status() >= 400) await hallazgo(testInfo, { severidad: 'medio', dimension: 'enlaces', titulo: `Enlace roto en el correo «${m.Subject}»`, detalle: `${enlace} → ${r?.status()}` });
    }
  }
  testInfo.annotations.push({ type: 'correos', description: `${lista.length} correos, ${vistos.size} tipos distintos` });
});

test('PDF del informe al cliente: se genera y está en español', async ({}, testInfo) => {
  const token = await tokenPanel('administrador', 'global');
  const r = await fetch(`${URLS.api}/v1/operator/resources/campaigns/tesis-demo-resultados/report.pdf`, { headers: { Authorization: `Bearer ${token}` } });
  if (r.status !== 200) {
    await hallazgo(testInfo, { severidad: 'medio', dimension: 'pdf', titulo: 'No se pudo descargar el PDF del informe de la campaña demo', detalle: `HTTP ${r.status}` });
    return;
  }
  const pdf = Buffer.from(await r.arrayBuffer());
  expect(pdf.subarray(0, 4).toString()).toBe('%PDF');
  const archivo = path.join(testInfo.outputDir, 'informe.pdf'); fs.mkdirSync(testInfo.outputDir, { recursive: true }); fs.writeFileSync(archivo, pdf);
  await testInfo.attach('informe.pdf', { path: archivo, contentType: 'application/pdf' });
  const python = process.env.HOOKLIGHT_QA_PYTHON || path.join(raizRepo, 'aplicacion/servidor/api/.venv/Scripts/python.exe');
  const texto = execFileSync(python, ['-c', 'import sys,pypdf;print("\\n".join(p.extract_text() or "" for p in pypdf.PdfReader(sys.argv[1]).pages))', archivo], { encoding: 'utf8' });
  const ingles = palabrasInglesas(texto.split(/\n+/).map(l => l.trim()).filter(l => l.length > 3));
  if (ingles.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'idioma', titulo: 'PDF del informe con inglés', detalle: ingles.slice(0, 10).join('\n') });
  if (/\[COMPLETAR\]|undefined|NaN/.test(texto)) await hallazgo(testInfo, { severidad: 'medio', dimension: 'contenido', titulo: 'PDF del informe con valores rotos' });
});

test('README y documentación: sin [COMPLETAR] y con enlaces internos que existen', async ({}, testInfo) => {
  const raiz = producto();
  // docs/presentacion se archivó el 3/12/2026 (38aa178): se revisan los documentos que existen hoy en docs/.
  const documentos = carpeta => fs.readdirSync(path.join(raiz, carpeta), { withFileTypes: true }).flatMap(e =>
    e.isDirectory() ? documentos(`${carpeta}/${e.name}`) : e.name.endsWith('.md') ? [`${carpeta}/${e.name}`] : []);
  const archivos = ['README.md', ...documentos('docs')];
  expect(archivos.length).toBeGreaterThan(1);
  for (const rel of archivos) {
    const texto = fs.readFileSync(path.join(raiz, rel), 'utf8');
    if (/\[COMPLETAR/i.test(texto)) await hallazgo(testInfo, { severidad: 'medio', dimension: 'documentación', titulo: `${rel} tiene [COMPLETAR]`,
      detalle: texto.split('\n').filter(l => /\[COMPLETAR/i.test(l)).slice(0, 5).join('\n') });
    const rotos = [];
    for (const [, destino] of texto.matchAll(/\]\(([^)\s#]+)(#[^)]*)?\)/g)) {
      if (/^(https?:|mailto:)/.test(destino)) continue;
      if (!fs.existsSync(path.resolve(path.dirname(path.join(raiz, rel)), decodeURIComponent(destino)))) rotos.push(destino);
    }
    if (rotos.length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'enlaces', titulo: `Enlaces internos rotos en ${rel}`, detalle: rotos.join('\n') });
  }
});

test('Grafana y n8n: títulos de tableros, paneles y workflows en español', async ({}, testInfo) => {
  const raiz = producto();
  const tableros = path.join(raiz, 'aplicacion/grafana/dashboards');
  for (const f of fs.readdirSync(tableros).filter(x => x.endsWith('.json'))) {
    const d = JSON.parse(fs.readFileSync(path.join(tableros, f), 'utf8'));
    const textos = [d.title, ...(d.panels || []).flatMap(p => [p.title, p.description, ...(p.panels || []).map(q => q.title)])].filter(Boolean);
    const ingles = palabrasInglesas(textos);
    if (ingles.length) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'idioma', titulo: `Tablero de Grafana ${f} con títulos en inglés`, detalle: ingles.join('\n') });
  }
  const flujos = path.join(raiz, 'aplicacion/n8n/flujos');
  const nombres = fs.readdirSync(flujos).filter(x => x.endsWith('.json')).map(f => JSON.parse(fs.readFileSync(path.join(flujos, f), 'utf8')).name || f);
  const ingles = nombres.filter(n => palabrasInglesas([n.replace(/Hooklight|LOCAL|Mailpit|Mailgun|n8n|TEMPLATE|B10|IA/g, '')]).length || /Sending|Tracking|Orchestrator|Notification|Generation|Approval|Intake|Maintenance|Capture|Execution/.test(n));
  if (ingles.length) await hallazgo(testInfo, { severidad: 'bajo', dimension: 'idioma', titulo: 'Workflows de n8n con nombres en inglés (visibles en n8n)', detalle: ingles.join('\n') });
});
