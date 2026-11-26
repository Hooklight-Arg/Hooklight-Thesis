# Adquisición · contacto · 26 de noviembre de 2026

Los CTA de pago preparan «Contanos tu caso» con la oferta y un borrador editable. El servidor guarda el lead y envía a **hooklightar@gmail.com**. El formulario se limpia al recibir la confirmación. No abre una aplicación de correo.

## Comportamiento

- Plus; Verify, Guard, Academy y Simulator sueltos; Partner Referido y Partner Revendedor tienen elecciones y borradores propios. Las fichas de Guard, Simulator y Partner también conservan su contexto al llegar a la portada.
- Pro conserva los tramos hasta 10, 11–50 y 51–100, o la cantidad exacta de 101 personas en adelante. La elección viaja en el enlace y sobrevive a una recarga. Se verificó el caso de 135 personas.
- Una sesión válida autocompleta nombre y correo desde un endpoint autenticado con `Cache-Control: no-store`. Los campos siguen siendo editables.
- La migración **107** agrega `public_contact_leads`: contacto, elección, tamaño opcional, mensaje, consentimiento, fecha y estado de entrega. Primero se confirma el guardado; después se intenta el envío. Un fallo del transporte deja el lead registrado como fallido y conserva el formulario para reintentar.
- Producción usa Mailgun por HTTPS, con destinatario fijo, asunto fijo, `Reply-To` validado y cuerpo de texto. LOCAL captura por SMTP. «Enviado» confirma aceptación por el transporte, no llegada a la bandeja de entrada.
- Honeypot, límite de **5 intentos por IP por hora**, cuerpo máximo de 20 KB, campos acotados, sanitización de HTML y controles, rechazo de CR/LF en nombre/correo y SQL parametrizado. Las IP no se guardan en los leads; el limitador conserva una huella temporal en memoria del proceso.
- Uvicorn arranca con `--no-proxy-headers`: la aplicación resuelve la IP según `HOOKLIGHT_TRUSTED_PROXY_HOPS`. El Compose de producción usa un salto para el Caddy incluido. El contador es por proceso; varias réplicas necesitarían un contador compartido.
- Se actualizó la política de privacidad para describir el guardado del contacto.

## Capturas del recorrido

Las personas y mensajes son sintéticos. Cada fila muestra un envío real a la API candidata con PostgreSQL propio y un capturador SMTP de QA.

| Caso | Quiero X | Formulario preparado y editado | Enviado y formulario limpio |
| --- | --- | --- | --- |
| Plus · escritorio claro | [CTA](capturas/1440-light-plus-01-quiero.png) | [Formulario](capturas/1440-light-plus-02-formulario.png) | [Confirmación](capturas/1440-light-plus-03-enviado.png) |
| Pro, 135 personas · escritorio oscuro | [CTA](capturas/1440-dark-pro-01-quiero.png) | [Formulario con sesión válida](capturas/1440-dark-pro-02-formulario.png) | [Confirmación](capturas/1440-dark-pro-03-enviado.png) |
| Partner Revendedor · móvil claro | [CTA](capturas/390-light-partner_reseller-01-quiero.png) | [Formulario](capturas/390-light-partner_reseller-02-formulario.png) | [Confirmación](capturas/390-light-partner_reseller-03-enviado.png) |
| Guard · móvil oscuro | [CTA](capturas/390-dark-guard-01-quiero.png) | [Formulario](capturas/390-dark-guard-02-formulario.png) | [Confirmación](capturas/390-dark-guard-03-enviado.png) |

## Validación

- **2.010 pruebas Python aprobadas**, 43 omitidas y un fallo esperado histórico del Workflow 10; cero fallos nuevos y cero errores. Incluye nueve casos contra PostgreSQL real de QA. [Resumen](resumen-pruebas.json), [salida](pytest-verificada.log) y [JUnit](pytest-verificada.xml).
- **48 pruebas Node aprobadas**. [Salida](node.log).
- **52 pruebas de cierre aprobadas**: contacto, PostgreSQL, límites y configuración. [Salida](pytest-cierre.log).
- Edge recorrió los ocho CTA en 1440 y 390 px, con temas claro y oscuro; comprobó edición del borrador, autocompletado autenticado, un POST por envío y limpieza de todos los campos, incluido el tamaño oculto. También verificó tramos de Pro, recarga, enlaces desde fichas y conservación del formulario ante un 503 controlado. [Salida](contacto-browser.log).
- La regresión de planes pasó en cinco combinaciones, incluida una vista de 320 px y recuperación de cotización. [Salida](planes-browser.log).
- Se cotejaron **cuatro leads enviados** con **cuatro mensajes SMTP**: destinatario fijo, remitente de respuesta y texto coinciden. [Leads](leads-postgres-qa.json) y [correos capturados](correos-smtp-qa.json).
- Con HTTP real, el honeypot devolvió 400 y el sexto intento devolvió 429 con `Retry-After`, aun enviando una IP falsificada en `X-Forwarded-For`. La base y el capturador conservaron exactamente los cuatro envíos válidos. [Resultado](antispam.json).
- La migración 107 se aplicó, revirtió y reaplicó en una base vacía con el esquema del repositorio. Las pruebas SQL verifican tamaños opcionales y restricciones. El Compose de producción pasó `config --quiet` con el archivo de ejemplo.

La suite completa se ejecutó en una copia de los commits y archivos de esta tarea, excluyendo cambios pendientes ajenos. En Windows fue necesario precargar WeasyPrint con sus DLL disponibles y usar temporales dentro del proyecto; la salida verificada corresponde a esa configuración. La advertencia restante es una deprecación de ReportLab.

## Alcance y configuración pendiente de instalación

**Sin push, sin instalación en LOCAL y sin cambios al auxilio ni a la base principal.** La imagen instalada observada fue `hooklight-local-conjunta-b3:bcd433f`.

El envío externo de Mailgun se validó con dobles de transporte; **no se enviaron correos reales a Gmail ni se comprobó entrega externa**. Para una futura instalación se necesita aplicar la migración 107 y configurar `HOOKLIGHT_CONTACT_FROM`, `HOOKLIGHT_CONTACT_MAILGUN_DOMAIN`, `HOOKLIGHT_CONTACT_MAILGUN_REGION` y `HOOKLIGHT_CONTACT_MAILGUN_API_KEY`. El Compose y `.env.production.example` ya incluyen esas variables vacías, sin credenciales.

Docker no respondió al intento inicial de crear el entorno de pruebas. Se continuó con PostgreSQL nativo en `127.0.0.1:55485`, base `hooklight_contacto_qa`, y un capturador SMTP propio. La consulta posterior confirmó que no quedaron contenedores, red ni volumen de contacto de ese intento. Se apagaron los procesos nativos de QA al terminar y se conservaron sus datos y evidencias. [Estado de Docker](docker-estado.txt) y [cierre](cierre-qa.txt).

## Commits locales de implementación

- `966832f`: persistencia, envío y validación del servidor.
- `d6c84d4`: CTA, borradores, formulario y privacidad.
- `300dfaa`: corrección de restricciones y limpieza, configuración de producción y pruebas SQL/navegador.
- `3f777ac`: resolución de IP consistente en el arranque de Uvicorn.

Las evidencias se guardan en un commit local adicional. Los cambios previos de campañas, extensión y workflows permanecen fuera de estos commits.
