# Prueba LOCAL con n8n activo y Mailpit

22/10/2026. **Resultado: pasó.** n8n 2.10.3 ejecutó la generación, el envío programado y los avisos de inicio/fin. Mailpit recibió **tres mensajes por SMTP real**, exportados como `.eml`. El candidato sigue sin instalarse en el servicio habitual.

## Capturas comprobadas

Empresa y destinatarios ficticios del recorrido `41024cee`. Horarios de Argentina (UTC−3), tomados del SMTP capturado y las ejecuciones de n8n.

| Evento | Hora | Evidencia SMTP |
|---|---|---|
| Inicio, al responsable | 12:22:28 | [Aviso de inicio](../outputs/campaign-n8n-mailpit-20261022/evidence/message-3.eml) |
| Simulación, al destinatario seleccionado | 12:24:00, en su minuto programado | [Correo de simulación](../outputs/campaign-n8n-mailpit-20261022/evidence/message-2.eml) |
| Finalización, al responsable | 12:24:01 | [Aviso de fin](../outputs/campaign-n8n-mailpit-20261022/evidence/message-1.eml) |

Los avisos de inicio y fin quedaron en estado `sent`, con recibo, notificación del panel y evento de Actividad. Las API canónicas de notificaciones y Actividad devolvieron ambos eventos. El reintento del manifiesto no envió de nuevo; un segundo intento del aviso terminado fue rechazado; Mailpit conservó exactamente tres mensajes.

## Recorrido y resultados

Se aprobó una solicitud ficticia mediante HTTP: se creó un único borrador y se generaron cuatro revisiones recorriendo el workflow real de n8n. El borrador permaneció inactivo y sin aprobación automática. Un operador sintético aprobó explícitamente los cuatro correos mediante el contrato de lote. Luego se seleccionó un correo, se confirmó su agenda y se autorizó su ejecución mediante los contratos HTTP existentes. Se esperó el horario real y se ejecutó B10 por n8n. Un cierre explícito de la campaña de prueba recorrió el lifecycle `completed` y emitió el aviso final por n8n.

| Verificación | Resultado |
|---|---|
| Recorrido HTTP + PostgreSQL + n8n activo + SMTP | **13 comprobaciones aprobadas** |
| Sedes, identidad, consentimiento, RLS y migración repetible | **9 comprobaciones aprobadas** |
| Regresión de automatización, avisos, creación, revisiones, selección, agenda y ejecución | **233 aprobadas, 1 omitida** |
| Workflows activos en el entorno descartable | Generación WF11; avisos Mailpit WF15; rama B10 aislada de WF9 |
| Ejecuciones n8n del recorrido | 8 exitosas; 1 rechazo esperado al intentar repetir el aviso final |
| Idempotencia | Una campaña por aprobación; ningún mensaje adicional en los reintentos |
| Callback sin firma | Rechazado con 403 |

El rechazo esperado aparece como ejecución `error` 29 en n8n: el backend respondió 409 porque el aviso ya había sido consumido, y n8n devolvió 500 al invocador. Es la prueba negativa de no reenvío; no corresponde a un fallo del envío inicial.

## Ajustes encontrados al probar

1. **Avisos por n8n en Mailpit:** se agregó el workflow 15 y el callback firmado `/internal/n8n/authority-notifications/mailpit`. El backend conserva destinatario, contenido, preflight SMTP y admisión durable de un solo uso. La opción `HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED` queda deshabilitada por defecto y requiere `local_safe` + `mailpit`. No habilita Mailgun.
2. **Compatibilidad de sedes en B08/B09/B10:** la migración aditiva `063_align_execution_workplace_snapshots.sql` corrige la comparación del snapshot que todavía esperaba el formato anterior sin sede. Conserva consentimiento, pertenencia a la autorización y RLS. Se aplicó dos veces en la base descartable sin cambiar sus filas; rechaza sede, dirección, campos extra y destinatarios inválidos. La migración 062 aprobada no se reescribió.

Estos ajustes están únicamente en el candidato del checkout. Una futura instalación necesita **062 + 063**, además de los archivos del candidato. WF15 y el adaptador Mailgun WF13 comparten el webhook de avisos: corresponde elegir el workflow del transporte autorizado, sin activarlos simultáneamente. Ninguno se activó en el n8n habitual.

## Alcance exacto

- PostgreSQL, API, n8n y Mailpit se levantaron en el proyecto Docker independiente `hooklight-campaign-n8n-qa`, con red `internal: true`, sin credenciales de proveedores externos ni salida a Internet. El envío SMTP y la ejecución n8n fueron reales; el reloj no se simuló.
- La generación usó el generador LOCAL, sin proveedor IA externo. Esta prueba verifica la orquestación y persistencia; no evalúa una respuesta actual de Groq.
- Solo se movió a hoy la ventana autorizada del fixture ficticio para ejecutar en el horario real. Los recordatorios previos de calendario de esa campaña se excluyeron del ensayo de inicio/fin; el aviso de resultados quedó fuera de alcance.
- La finalización fue un **cierre explícito de prueba**, recorriendo `completed`; no se esperaron las 72 horas del período de observación ni se acreditó aquí su vencimiento automático.
- La rama B10 probada conserva el webhook y el nodo HTTP originales, aislados del cron y de las ramas externas de WF9. No se probó un disparador periódico.
- El servicio habitual conservó `local_live_test` + `mailgun`, su módulo de avisos y su configuración; el adaptador candidato no está instalado allí. Se comprobó igualdad SHA-256 de los 13 archivos de Grafana y del índice de Git respecto del inicio. No hubo conexión a producción ni commit/push.
- El entorno descartable, su red y su volumen n8n fueron retirados después de exportar la evidencia. Grafana y los servicios habituales permanecieron activos.

## Evidencia y reproducción

- [Resultado y hashes de los tres `.eml`](../outputs/campaign-n8n-mailpit-20261022/evidence/result.json)
- [Workflows activos y ejecuciones reales de n8n](../outputs/campaign-n8n-mailpit-20261022/evidence/n8n-executions.json)
- [Validación de sedes y repetición de 063](../outputs/campaign-n8n-mailpit-20261022/evidence/workplace-validation.json)
- [Regresión JUnit](../outputs/campaign-n8n-mailpit-20261022/regression-results.xml)
- [Preservación final](../outputs/campaign-n8n-mailpit-20261022/evidence/cleanup-preservation.json)
- [Configuración del entorno aislado](../outputs/campaign-n8n-mailpit-20261022/compose.yml) y [validador](../project/hooklight-ai/scripts/validate_campaign_n8n_mailpit.py)

La configuración y los workflows exportados son material de QA. Reproducir requiere inicializar la base descartable (`--init`), importar/activar las tres copias QA en ese n8n y ejecutar el validador dentro de su servicio `hooklight-ai`. No ejecutar este arnés contra el servicio habitual.

En el momento de este ensayo la instalación estaba pendiente. Martina la autorizó después y el candidato quedó **instalado únicamente en LOCAL**: ver [instalación y comprobaciones](INSTALACION_CAMPANAS_LOCAL_2026-10-22.md).
