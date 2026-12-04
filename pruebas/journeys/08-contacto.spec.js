// J8 · Contacto público: envío real → llega a Mailpit; sanitización (XSS y encabezados); rate-limit 5 por hora.
const { test, expect } = require('@playwright/test');
const { api } = require('../soporte/sesion');
const { esperarCorreo, buscar, cabeceras } = require('../soporte/mailpit');
const { valor } = require('../soporte/base');
const { hallazgo } = require('../soporte/hallazgos');
const { vigilarConsola, revisarPantalla, palabrasInglesas } = require('../soporte/barridos');

const base = () => ({ name: 'Contacto E2E', email: `contacto-${Date.now()}@example.com`, need: 'guard',
  message: 'Quiero saber cómo instalar Guard en el equipo de mi oficina.', privacy_accepted: true });

test.describe.serial('J8 · Contacto público', () => {
  test('el formulario del sitio envía la consulta y llega a Hooklight con Reply-To', async ({ page }, testInfo) => {
    const consola = vigilarConsola(page);
    await page.goto('/#contacto');
    const form = page.locator('#contact-form');
    const datos = base();
    await form.locator('[name="name"]').fill(datos.name);
    await form.locator('[name="email"]').fill(datos.email);
    await form.locator('[name="need"]').selectOption('guard');
    await form.locator('[name="message"]').fill(datos.message);
    await form.locator('[name="privacy_accepted"]').check();
    await revisarPantalla(page, testInfo, { nombre: 'formulario de contacto', consola });
    const previos = (await buscar('to:"hooklightar@gmail.com"')).length;
    const envio = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/public/contact' && r.request().method() === 'POST');
    await form.getByRole('button', { name: 'Enviar consulta' }).click();
    expect((await envio).status()).toBe(202);
    const correo = await esperarCorreo('hooklightar@gmail.com', { cantidad: previos + 1 });
    expect(correo.Subject).toBe('Consulta recibida desde el sitio de Hooklight');
    expect(correo.Text).toContain(datos.email);
    const h = await cabeceras(correo.ID);
    expect((h['Reply-To'] || [])[0]).toContain(datos.email);
  });

  test('los campos se guardan como texto plano: sin HTML ejecutable ni inyección de encabezados', async ({}, testInfo) => {
    const xss = { ...base(), name: '<img src=x onerror=alert(1)>Ana <script>alert(2)</script>',
      message: 'Hola <b>equipo</b> <script>document.location="https://evil.example"</script> quiero info de Guard.' };
    const previos = (await buscar('to:"hooklightar@gmail.com"')).length;
    const r = await api('/v1/public/contact', { metodo: 'POST', cuerpo: xss, sinListaBlanca: true });
    expect(r.status).toBe(202);
    const correo = await esperarCorreo('hooklightar@gmail.com', { cantidad: previos + 1 });
    expect(correo.Text).not.toMatch(/<script|onerror=|<img/i);
    expect(String(correo.HTML || '')).not.toMatch(/<script|onerror=/i);
    const guardado = valor(`SELECT name || ' ' || message FROM public_contact_leads WHERE lower(email)=lower(:'p1')`, [xss.email]);
    expect(guardado).not.toMatch(/<script|onerror=|<img/i);
    // El freno de 5 por hora cuenta todos los envíos (también los rechazados): si ya frenó, la validación
    // queda cubierta por tests/planes/test_public_contact.py y acá se acepta el 429.
    const rechazos = [
      ['encabezado inyectado en el nombre', { ...base(), name: 'Ana\r\nBcc: victima@example.com' }, 422],
      ['encabezado inyectado en el correo', { ...base(), email: 'a@example.com\r\nBcc: v@example.com' }, 422],
      ['campo trampa anti-bots', { ...base(), website: 'https://spam.example' }, 400],
    ];
    for (const [nombre, cuerpo, esperado] of rechazos) {
      const r = await api('/v1/public/contact', { metodo: 'POST', cuerpo, sinListaBlanca: true });
      expect([esperado, 429], `${nombre}: ${r.status}`).toContain(r.status);
      if (r.status === 422) expect(JSON.stringify(r.datos)).toMatch(/Revisá los datos/);
      testInfo.annotations.push({ type: 'contacto', description: `${nombre}: ${r.status}` });
    }
    expect(valor(`SELECT count(*) FROM public_contact_leads WHERE email ILIKE '%bcc%' OR name ILIKE '%bcc:%'`), 'ningún encabezado inyectado se guardó').toBe('0');
  });

  test('rate-limit: 5 consultas aceptadas por hora; la siguiente da 429 con Retry-After en español', async ({}, testInfo) => {
    let ultima;
    for (let i = 0; i < 8; i++) {
      ultima = await api('/v1/public/contact', { metodo: 'POST', cuerpo: base(), sinListaBlanca: true });
      if (ultima.status === 429) break;
      expect(ultima.status).toBe(202);
    }
    expect(ultima.status).toBe(429);
    expect(Number(ultima.headers.get('retry-after'))).toBeGreaterThan(0);
    const detalle = JSON.stringify(ultima.datos);
    if (palabrasInglesas([detalle]).length) await hallazgo(testInfo, { severidad: 'medio', dimension: 'idioma', titulo: 'El 429 del contacto está en inglés', detalle });
    // Todas las pruebas salen de 127.0.0.1: en la última hora no puede haber más de 5 consultas guardadas.
    const aceptadas = Number(valor("SELECT count(*) FROM public_contact_leads WHERE created_at > now() - interval '1 hour'"));
    testInfo.annotations.push({ type: 'contacto', description: `${aceptadas} consultas guardadas en la hora antes del 429` });
    if (aceptadas > 5) await hallazgo(testInfo, { severidad: 'alto', dimension: 'seguridad',
      titulo: 'El rate-limit del contacto deja pasar más de 5 por hora', detalle: `Se guardaron ${aceptadas} consultas en la última hora.` });
    expect(aceptadas).toBeLessThanOrEqual(5);
  });
});
