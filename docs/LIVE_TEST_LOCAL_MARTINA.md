# Live test LOCAL de Martina — preparación del 29/09/2026

**Estado actualizado 29/09/2026: túnel restringido autorizado, abierto y auditado desde Internet; todavía NO listo para enviar.** Falta configurar/confirmar sus callbacks en Mailgun y habilitar esta sesión live. No se modificó Mailgun, aprobó/activó campaña ni envió correo. Hooklight permanece en `local_safe`.

**URL pública de esta sesión:** https://misc-assessment-petroleum-therapy.trycloudflare.com. La raíz devuelve404 intencionalmente; Operator permanece en localhost. Esta URL solo sirve mientras siga abierto el túnel; verificarla nuevamente antes del futuro envío.

**Callback exacto pendiente:** `https://misc-assessment-petroleum-therapy.trycloudflare.com/webhooks/mailgun`, dominio `mg.hooklight.org`, eventos `delivered` y `permanent_fail`. Agregar preservando callbacks existentes. En el panel Mailgun: Send → Sending → Webhooks → Add webhook → Domain-level; descripción `Hooklight LOCAL Martina 2026-09-29`, URL anterior, esos dos eventos y ese dominio. Crear/guardar manualmente. [Guía oficial del panel](https://help.mailgun.com/hc/en-us/articles/202236504-Webhooks). En `local_safe` el callback responde404: todavía no corresponde usar el test de Mailgun para afirmar entrega funcional. No hace falta cambiar DNS, credenciales ni activar tracking nativo.

## Prueba preparada

| Campo | Valor comprobado |
|---|---|
| Campaña | **HOOKLIGHT LIVE TEST LOCAL · c7b9425f** |
| ID | `live-904b4849-4fbe-419d-bb5a-0aa7c7b9425f` |
| Organización | `79eaebd8-a01c-48e8-aa18-70752eca1b70`; ficticia, nueva e independiente |
| Destinatario único | **hooklightar@gmail.com** |
| Remitente efectivo | **Equipo de Seguridad IT <no-reply@mg.hooklight.org>** |
| Asunto | **Revisión pendiente de acceso a portal interno** |
| Origen persistido | **Groq · openai/gpt-oss-120b · ai_provider**, sin fallback |
| Generación | Ejecutada realmente mediante n8n; una variante persistida |
| Estado actual | `draft`, sin aprobar, sin entrega planificada, sin eventos |
| Transporte previsto | MAILGUN REAL; actualmente **bloqueado**, runtime `local_safe` / Mailpit |

El contenido generado dice:

> Estimado/a colaborador/a,
>
> Se ha detectado una solicitud de revisión de permisos para acceder al portal interno de la organización. Para completar el proceso y garantizar la continuidad de sus actividades, es necesario que confirme la solicitud antes de que expire.
>
> **Revisar solicitud**
>
> Si no reconoce esta actividad, por favor comuníquese inmediatamente con el equipo de Seguridad IT.
>
> Saludos, Equipo de Seguridad IT

El HTML persistido se revisa en Operator. El enlace aún es un marcador: el enlace firmado definitivo solo se presenta después de aprobar y configurar la URL pública. La previsualización bloquea recursos externos y no registra tracking. No usarla para probar la apertura/clic real. El hash de revisión incluye contenido, destinatario, entrega y URL pública; cambiar la URL invalida esa revisión.

## Intervención pendiente antes de habilitar

1. **COMPLETADO: túnel restringido autorizado y abierto el 29/09.** Cloudflare Quick Tunnel conecta la URL indicada arriba con `hooklight-tracking-gateway:8080`, dentro de Docker, sin publicar ese puerto en el host. No expone Operator, login, documentación ni rutas internas. Solo permite GET de píxel/clic firmado, una comprobación firmada del origen y POST de webhook con firma Mailgun. Tiene límite de cuerpo de 64 KiB y de 120 solicitudes/minuto. La landing se devuelve por la ruta de clic. Cloudflare transporta esas peticiones públicas; la URL funciona mientras dure esa sesión. [Documentación oficial](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/).

   Acción exacta **ejecutada con autorización**, desde la raíz del repositorio:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.hooklight-ai.yml --profile live-test up -d --no-deps hooklight-tracking-gateway cloudflare
   ```

   Se verificaron `/operator/`, `/v1/auth/local-login`, rutas `/internal/...` y otros endpoints sensibles con404 desde Internet. Píxel/enlace probados con UUID inexistente, sin registrar eventos. Preflight firmado y webhook continúan deshabilitados con404 en modo safe; aún no se acredita su respuesta funcional en live. La comprobación firmada del origen se verifica al intentar enviar, antes de armar la entrega; un túnel vencido bloquea el envío.

2. **Mailgun: requiere intervención separada.** La consulta de solo lectura devolvió HTTP 200 para el dominio **mg.hooklight.org**, tipo custom, estado active, en **api.mailgun.net**. Hay un callback temporal anterior por evento `accepted`, `delivered`, `opened`, `clicked` y `permanent_fail`; no se sustituyeron ni borraron. Cuando exista la URL nueva, mostrar la acción concreta y añadir exclusivamente `https://<asignado>.trycloudflare.com/webhooks/mailgun` en **delivered** y **permanent_fail** de ese dominio. No es necesario activar tracking nativo para el píxel/clic propio de Hooklight. Preservar los callbacks anteriores. Mailgun admite hasta tres URLs por evento de dominio: verificar disponibilidad en ese momento. [API oficial](https://documentation.mailgun.com/docs/mailgun/api-reference/send/mailgun/domain-webhooks/post-v3-domains--domain--webhooks).

3. **Habilitar el modo live solo después de confirmar esa configuración.** El script no abre túneles ni manda correo. Acción preparada, **NO ejecutada**, reemplazando el marcador por la URL real:

   ```powershell
   .\project\hooklight-ai\start-live-test.ps1 -CampaignId 'live-904b4849-4fbe-419d-bb5a-0aa7c7b9425f' -Recipient 'hooklightar@gmail.com' -PublicBaseUrl 'https://<asignado>.trycloudflare.com' -Confirmation 'HABILITAR LIVE TEST live-904b4849-4fbe-419d-bb5a-0aa7c7b9425f' -WebhooksConfirmed
   ```

   Verificar readiness, nuevo preview, ausencia de bloqueos y disponibilidad pública inmediatamente antes de entregar el control. La marca `WebhooksConfirmed` expresa una confirmación humana; no certifica por sí sola que Mailgun haya entregado un evento. Solo entonces corresponde declarar **LISTO PARA LIVE TEST — ESPERANDO A MARTINA**. La ventana de esta campaña dura siete días desde su creación; si venció, preparar otra campaña, nunca reutilizar una reserva.

## Recorrido manual PASO 1–9

Los pasos 1–7 pueden revisarse ahora. Los pasos 8–9 requieren completar la intervención anterior.

**PASO 1.** Abrir Docker Desktop y el navegador. La API LOCAL ya quedó levantada. Si fue detenida, iniciar Hooklight LOCAL con el lanzador habitual; ese arranque vuelve a `local_safe` y detiene el túnel.

**PASO 2.** Entrar a **http://127.0.0.1:8010/operator/**.

**PASO 3.** Ingresar con la cuenta LOCAL existente de **Administrador de plataforma**. No se creó ni cambió una contraseña. La cuenta ficticia de cliente no tiene login con contraseña; se abre desde la sesión Admin, con una sesión limitada de 15 minutos.

**PASO 4.** Entrar en **Live test**; en móvil, abrir **Menú**. No usar la activación genérica de Agenda para esta prueba.

**PASO 5.** Seleccionar **HOOKLIGHT LIVE TEST LOCAL · c7b9425f**. El selector cambia al contexto de su organización. No seleccionar la campaña histórica ni crear otra para sustituir un resultado incierto.

**PASO 6.** Pulsar **Revisar correo**. Ver asunto, remitente, origen `ai_provider · groq · openai/gpt-oss-120b`, cuerpo y **Ver HTML y CTA del mensaje**. El borrador ya existe: no hace falta regenerar. Si el contenido es correcto, pulsar **Aprobar este contenido sin enviar**. Esa acción prepara una sola entrega, no la arma ni envía. La agenda respeta la franja 07:00–23:00 de Argentina; si se aprueba fuera de ella, esperar la hora indicada por los bloqueos y recargar la revisión.

**PASO 7.** Comprobar que **Destinatario único** es exactamente **hooklightar@gmail.com**. No hay CC/BCC. Si cambió contenido, destinatario o enlace desde la revisión, detenerse y revisar de nuevo.

**PASO 8.** Tras habilitar la sesión, volver a **Revisar correo**. Debe mostrar **MAILGUN REAL**, **modo actual local_live_test**, estado **approved**, URL HTTPS temporal vigente y ningún bloqueo. Ver únicamente «Transporte previsto» mientras sigue `local_safe` no significa que Mailgun esté habilitado. Leer también el HTML/CTA definitivo, sin navegar al enlace de tracking antes del correo.

**PASO 9.** La única acción emisora es escribir exactamente **ENVIAR 1 CORREO REAL A hooklightar@gmail.com** y pulsar **ENVIAR 1 CORREO REAL**. Se envía `POST /v1/operator/live-tests/live-904b4849-4fbe-419d-bb5a-0aa7c7b9425f/send`, ligado al hash del preview. **STOP: este paso NO fue ejecutado por Codex.** Si la respuesta es incierta, no repetir, no resetear y no crear otra prueba: conciliar primero la evidencia.

## Después del envío, a cargo de Martina

- **Recibo el email:** revisar destinatario, asunto y remitente; mirar también spam. La aceptación de Mailgun no garantiza bandeja de entrada. No se validaron cuotas ni reputación.
- **Lo abro:** si Gmail permite cargar imágenes, puede aparecer `open`. Bloqueo de imágenes, cachés y proxies afectan el registro; no prueba lectura humana.
- **Hago clic:** usar **Revisar solicitud** del correo recibido. Debe abrir la landing compartida de awareness de Hooklight, con transición visual dentro de la pestaña y explicación educativa; no solicita credenciales. Debe registrarse `click` mientras la campaña siga abierta.
- **Admin:** en **Monitoreo e informe**, el ID queda precargado al revisar la prueba. Pulsar **Consultar**. Comparar `Enviado / aceptado`, confirmación independiente `Mailgun delivered`, apertura, clic y timestamps. Los callbacks y las interacciones pueden tardar; actualizar manualmente. Aceptación y entrega son eventos diferentes. [Eventos Mailgun](https://documentation.mailgun.com/docs/mailgun/user-manual/webhooks/webhooks).
- **Cliente:** volver a **Live test**, revisar la prueba y pulsar **Abrir sesión de cliente de prueba**. Es una sesión real del usuario ficticio con rol `analyst`, restringida a esta organización: muestra resultados/PDF y no controles internos. Para volver a Admin, salir e ingresar con la cuenta habitual. Si expira la sesión cliente, abrir otra desde Admin.
- **Cierre:** volver como Admin a **Monitoreo e informe**, consultar esta campaña y elegir **Cerrar resultados** con motivo explícito, una vez observados los eventos deseados y conciliados los pendientes. Después no se aceptan nuevas aperturas/clics ni envíos para esa campaña. No cerrar antes de completar la interacción.
- **PDF:** pulsar **Descargar PDF** después del cierre. Antes, la API lo rechaza con 409. El cliente también puede descargar el informe cerrado.
- **Retorno seguro:** quitar de Mailgun exclusivamente las URLs añadidas para esta prueba, con la autorización correspondiente; ejecutar el arranque LOCAL habitual, que vuelve a Mailpit/`local_safe`, borra los indicadores live del proceso y detiene gateway/túnel. Comprobar readiness. No borrar campaña, eventos, aprobación ni reserva consumida. Al detener el túnel, los enlaces del correo dejan de estar disponibles.

## Evidencia y comparación con servidor

**VALIDADO:** 163 tests Python, 10 JavaScript; integración PostgreSQL temporal con concurrencia (una reserva entre cuatro solicitudes), duplicados, contenido modificado, URL cambiada, allowlist, RLS, callback temprano, cierre y PDF. La integración usó datos y transporte simulados y eliminó exclusivamente su propia base UUID. API real: preview Admin, sesión cliente, lectura de su campaña, 403 internos, 404 otra organización y 409 PDF antes del cierre. UI escritorio 1440 y móvil 390: fixture visual con archivos reales y contenido Groq real, sin errores de consola ni desborde tras corregir el selector; no equivale a envío real. Gateway probado dentro de Docker, sin Internet, y luego detenido. 40 checksums coinciden.

| Categoría | Alcance |
|---|---|
| Igual circuito de aplicación | Generación n8n/Groq, contenido persistido, aprobación, DB, eventos, separación aceptación/entrega, aislamiento por organización y PDF. El Mailgun nativo previsto es el mismo proveedor; el nuevo envío sigue sin ejecutar. |
| Diferente en LOCAL | PC/Docker, login LOCAL y sesión cliente temporal abierta por Admin, organización/participante ficticios y controles especiales de un solo correo. No acredita el login OIDC futuro ni operación de campañas masivas. |
| Dependiente del túnel | HTTPS temporal, píxel, enlace/landing y recepción de callbacks. Sigue pendiente su prueba desde Internet. |
| Dependiente de Mailgun | Aceptación, entrega al servidor de Gmail, posibles rechazos, tiempos y tracking propio del proveedor si existe; este último puede transformar enlaces/píxeles en el mensaje entregado. |
| No validable hasta VPS | DNS/TLS estable, OIDC desplegado, disponibilidad, tareas de fondo, secretos y permisos del servidor, operación continua, capacidad y despliegue concreto. |

**PREPARADO PERO NO EJECUTADO:** aprobación humana real, modo live habilitado, envío Mailgun de esta campaña, recepción Gmail, interacciones públicas, callbacks reales nuevos, cierre/PDF de esta campaña real. Los tests de cierre/PDF no sustituyen ese recorrido.

**Preservación:** campaña histórica `completed`, inactiva, tracking cerrado, `sent=1/open=1/click=1`; guard consumido sin reset ni cambios. DB conserva tres entregas previas; la nueva tiene cero. DOCX intacto. Índice previo de 95 archivos conservado; trabajo nuevo sin stage, commit ni push. Sin VPS/DNS/producción ni cambio de credenciales.

**¿Está preparado para que Martina realice el live test? NO todavía:** el túnel ya fue autorizado y auditado; faltan Mailgun, habilitación de la sesión y aprobación humana del contenido. No se detectó un fallo técnico LOCAL pendiente en las comprobaciones realizadas; ello no certifica aún el recorrido real de correo/tracking por Internet.
