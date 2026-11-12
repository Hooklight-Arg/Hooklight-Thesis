# Pruebas autorizadas LOCAL — retomar manualmente

**Preparación vigente — 08/10/2026:** LOCAL está ahora en `local_live_test`, con
Mailgun real, Groq comprobado, gateway temporal y workflows 10/11 publicados.
La preparación del 07/10 descripta debajo queda como antecedente. No se envió
correo ni se creó/aprobó/activó una campaña en esta preparación.
Continuá desde <http://127.0.0.1:8010/intake/>; para autorizar más direcciones,
usá primero <http://127.0.0.1:8010/operator/#/local/authorized-tests>.
El origen temporal vigente es `https://lease-legacy-alcohol-salaries.trycloudflare.com`.
Conservá los servicios y ese túnel abiertos durante la prueba. Si cambia el origen,
el contenido y la aprobación vinculados al anterior deben revisarse nuevamente.

Estado al 07/10/2026: implementación instalada en la API LOCAL; `local_safe`,
Mailpit, worker apagado y envío real deshabilitado. El padrón está vacío.
No se envió correo real ni se autorizó una dirección por cuenta de Martina.

## Pantalla exacta de inicio

Abrí <http://127.0.0.1:8010/operator/#/local/authorized-tests> con tu cuenta
`platform_admin`. Ruta visible: **Panel Operativo → Local → Pruebas autorizadas**.
Si ya tenías el panel abierto, recargalo para obtener los scripts nuevos.

1. Ingresá los correos reales que vos autorizás, una dirección por alta, con
   motivo/constancia y confirmación del permiso del titular. Incluí el correo
   de contacto que usarás en el formulario y cada destinatario real.
2. Confirmá que aparecen como **Autorizado** y que el cambio quedó en el historial.
   **Desactivar** bloquea nuevas admisiones, conserva evidencia y no retira un
   mensaje ya admitido por el transporte. **Reactivar** registra otra versión.
3. Pulsá **Continuar al formulario LOCAL**. Podés probar el formulario ahora,
   aunque el entorno siga capturando exclusivamente en Mailpit. El correo real
   ya autorizado no necesita reemplazarse por `example.org/com/net`.
4. La solicitud aparece en **Solicitudes** y en la campana de pendientes del
   administrador. Revisá solicitud y sistemas; creá o vinculá explícitamente
   la organización. No se crean cuentas ni campañas automáticamente y no se
   envía correo de confirmación al contacto.

## Antes de crear la campaña que enviará por Mailgun

Para el ensayo externo hacen falta la credencial cifrada existente de Mailgun
en n8n, la firma de webhooks configurada y un gateway temporal HTTPS válido,
con sus callbacks comprobados. **La implementación no abrió un túnel, no tocó
DNS/VPS y no cambió el modo.** El Workflow 10 se entrega desactivado; no se
importó/publicó en el runtime durante este trabajo. WF9 conserva su estado.

Cuando decidas preparar ese perfil, usá `project/hooklight-ai/start-authorized-tests.ps1`
con `-PublicBaseUrl` igual al origen del gateway, `-WebhooksConfirmed` y
`-Confirmation 'PREPARAR PRUEBAS AUTORIZADAS SIN ENVIAR'`.
Este preparador importa/publica únicamente el adaptador Workflow 10, vincula el
identificador de la credencial n8n, mantiene el worker apagado y prepara
`local_live_test`. No invoca envío, no abre túneles y no importa direcciones
desde variables de entorno. Si falla la preparación del perfil, solicita volver
a `local_safe`. No se ejecutó durante esta implementación.

Prepará el origen HTTPS **antes de generar y aprobar los correos de esa campaña**:
la revisión conserva ese origen y B10 rechaza cambios de URL/configuración.
Las campañas ya capturadas en Mailpit conservan su perfil e historia; no se
convierten en campañas reales. La misma autorización institucional vigente puede
usarse para nuevas campañas independientes.

## Recorrido de campaña y ejecución

1. **Organización → Nueva campaña** con autorización institucional vigente.
2. **Campaña → Nuevo correo → Destinatarios**: guardar el conjunto; autorización
   LOCAL y consentimiento institucional son comprobaciones distintas.
3. **Generar con Groq** y revisar la versión exacta. La UI exige Groq y registra
   errores del proveedor; nunca transforma un fallback en contenido Groq.
4. **Aprobar versión**, después **Seleccionar correos para programación** (B08).
5. **Programación**: previsualizar y confirmar agenda B09; revisar y **Activar**
   B10. Estas acciones aún no envían correo real.
6. En esa misma pantalla, **Envío real autorizado · Mailgun**, elegí cuántas
   entregas vencidas admitir (1–20), pulsá **Enviar correos reales autorizados**
   y escribí `ENVIAR CORREOS REALES AUTORIZADOS`. Sólo `platform_admin` humano.
7. La ejecución revalida autorización de cada dirección, consentimiento,
   aprobación, selección, agenda, hashes, perfil, origen y ventana. Una agenda
   futura no produce envío. Una dirección desactivada bloquea la ejecución.
8. Abrí el correo recibido, cargá su píxel si el cliente lo permite, pulsá el
   enlace y revisá la landing educativa. **Resultados e informe** muestra
   eventos y métricas atribuidas a Correo/Revisión; cerrá resultados y descargá
   el PDF. Revocar el correo después de enviar no borra ni invalida ese historial.

Podés ejecutar más entregas vencidas en otra acción explícita y repetir pruebas
con nuevas campañas usando los mismos correos autorizados. Repetir una clave de
ejecución conserva su resultado y no admite nuevos envíos. Cada intención B09
tiene una única unidad/Delivery B10. El payload real se libera una sola vez.
Un timeout queda **incierto**; la campaña bloquea otra ejecución mientras tenga
un envío en curso/incierto. Conciliá esa evidencia sin reenviar ni reiniciar reservas.

El circuito anterior **Live Test** se conserva para consultar su evidencia.
Su endpoint de envío está cerrado y `start-live-test.ps1` dirige al nuevo preparador.
`live_test_send_guard`, reservas históricas y QA previos se preservan; el singleton
ya no controla las nuevas pruebas. **Hooklight Guard (producto) no cambia.**

## Evidencia de esta implementación

- 607 tests Python aprobados; compilación de fuentes correcta.
- 110 comprobaciones PostgreSQL/HTTP en base descartable: formulario con dos
  direcciones reales sintéticas, solicitud, organización, campaña, destinatarios,
  Groq simulado, revisión, aprobación, selección, agenda, dos ejecuciones, otra
  campaña, revocación, timeout, tracking, métricas, cierre y PDF. Conteos del
  ensayo simulado: `sent=2/open=2/click=2`.
- UI completa: 1440 px y 390×844, alta/desactivación/reactivación/historial,
  solicitudes en campana, sin desborde horizontal ni errores de consola.
- Migraciones aditivas 046/047 instaladas dos veces de forma idempotente, sin
  backfill/importación de autorizaciones; 65 tablas previas comparadas por
  conteo y SHA-256 al instalar y al verificar el runtime.
- HTTP de los assets nuevos y readiness LOCAL verificados. Padrón vacío y
  cero ejecuciones reales nuevas en la base LOCAL.
- Evidencia en `outputs/20261007-authorized-tests/`: instalación, QA integral,
  runtime y capturas UI. Los proveedores y envíos de la QA están simulados;
  **queda pendiente tu aceptación manual y el ensayo real que vos autorices**.
