// Registro de hallazgos de QA con severidad, para el informe y la comparación entre pasadas.
// Un hallazgo no hace fallar el test: queda como anotación y en hallazgos.json.
const SEVERIDADES = ['critico', 'alto', 'medio', 'bajo'];

async function hallazgo(testInfo, { severidad, dimension, titulo, detalle = '', pagina = null }) {
  if (!SEVERIDADES.includes(severidad)) throw new Error(`Severidad inválida: ${severidad}`);
  const dato = { severidad, dimension, titulo, detalle: String(detalle).slice(0, 2000) };
  if (pagina) {
    try {
      dato.url = pagina.url();
      const captura = await pagina.screenshot({ fullPage: false });
      await testInfo.attach(`hallazgo-${testInfo.annotations.length + 1}`, { body: captura, contentType: 'image/png' });
    } catch { /* la página pudo cerrarse */ }
  }
  testInfo.annotations.push({ type: 'hallazgo', description: JSON.stringify(dato) });
}

module.exports = { hallazgo, SEVERIDADES };
