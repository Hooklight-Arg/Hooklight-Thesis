// Pruebas E2E reales de Hooklight: navegador + API + PostgreSQL + Mailpit del entorno nativo.
// Antes de correr: npm run entorno (o entorno/arrancar-qa-nativo.ps1 -Producto <raíz a probar>).
const path = require('node:path');
const { defineConfig } = require('@playwright/test');

const pasada = process.env.QA_PASADA || 'local';
const salida = path.resolve(__dirname, '../outputs/qa', pasada);

module.exports = defineConfig({
  globalSetup: require.resolve('./soporte/preparacion-global.js'),
  outputDir: path.join(salida, 'resultados'),
  // Referencias visuales compartidas: la primera pasada las crea y las siguientes comparan contra ellas.
  snapshotPathTemplate: path.resolve(__dirname, '../outputs/qa/referencias-visuales/{testFileName}/{arg}{ext}'),
  updateSnapshots: 'missing',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000, toHaveScreenshot: { maxDiffPixelRatio: 0.01, animations: 'disabled' } },
  reporter: [
    ['list'],
    ['html', { outputFolder: path.join(salida, 'reporte-html'), open: 'never' }],
    ['json', { outputFile: path.join(salida, 'resultados.json') }],
    ['./soporte/reporte-hallazgos.js', { salida }],
  ],
  use: {
    channel: process.env.HOOKLIGHT_QA_CANAL || 'msedge',
    headless: true,
    baseURL: 'http://127.0.0.1:8765',
    locale: 'es-AR',
    timezoneId: 'America/Argentina/Buenos_Aires',
    viewport: { width: 1440, height: 900 },
    trace: 'on',
    screenshot: 'on',
    video: 'off', // la traza ya guarda la película de cada paso (sin ffmpeg)
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [
    { name: 'journeys', testDir: './journeys' },
    // Los barridos corren después de los recorridos (revisan también los correos que estos generaron).
    { name: 'barridos', testDir: './barridos', dependencies: ['journeys'] },
  ],
});
