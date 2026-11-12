# Retención, borradores y avisos programados

Implementación del 19/10/2026, validada en PostgreSQL descartable y Mailpit LOCAL. La base de negocio y el código del servicio activo no se reemplazaron; el workflow se entrega inactivo para configurar su credencial antes de habilitarlo. No se habilitó Mailgun ni se importaron/activaron workflows.

## Decisión de esquema previa a la anonimización

Hooklight usa **caso A: roster vivo compartido**, con copias adicionales. `participants` contiene nombre, apellido y correo. Las renovaciones conservan IDs y `institutional_recipient_authorizations` acredita la pertenencia a cada autorización. Los conjuntos B06, artefactos B05 y payloads B08–B10 también contienen direcciones y contenido personalizado.

Se implementa la alternativa de **postergar a la persona mientras cualquiera de sus campañas siga activa o dentro de retención**. No se agrega una segunda infraestructura de destinatarios. La vista privada `hooklight_retention_participation` reúne envíos, eventos, borradores, miembros y artefactos. Mientras una campaña no tenga un alcance materializado, protege su roster autorizado como posible participante. Una campaña activa con destinatarios distintos de la misma organización no impide limpiar a las personas elegibles.

La retención usa el `data_retention_days` de la autorización exacta de la campaña, y días calendario argentinos desde `results_closed_at`, con estado `completed`/`cancelled`, tracking cerrado e inactividad. No se infiere cierre a partir de `end_date`. Sin autorización, plazo válido o cierre acreditado no se considera candidata. Si vence el plazo pero falta atribución personal suficiente o existe una campaña protegida, se conserva el registro y se informa como postergado. Las entregas pendientes y ejecuciones inciertas también impiden declarar la campaña anonimizada.

Se reemplazan nombre/apellido/correo por un pseudónimo derivado de UUID y una dirección en `retention.invalid`. No se guarda correo original, hash de correo ni mapa de reversión. Se limpian las copias de campañas vencidas y los objetos de identidad en fuentes institucionales, admisiones, renovaciones y borradores. En fuentes compartidas se selecciona por UUID/correo antes de redactar: dos personas con igual nombre no se confunden. El roster y las copias de campañas activas se conservan. Las variantes HTML escapadas también se redactan.

IDs, organización, área, rol, banda etaria, eventos, entregas y atribución permanecen. Una campaña recibe `anonymized_at` únicamente cuando todos sus participantes quedaron anonimizados; una campaña parcialmente postergada conserva la marca vacía para el siguiente ciclo. Los hashes históricos siguen identificando evidencia anterior a la redacción y no se regeneran como si fuera una nueva aprobación. Las revisiones personales dejan de ser evidencia reutilizable para ejecución; las lecturas agregadas permanecen disponibles. Los guards impiden reabrir campañas anonimizadas o restaurar la identidad de la misma ficha: una nueva participación requiere nueva ficha/autorización.

La transacción serializa los escritores de campañas, roster y snapshots. Una excepción privada de mantenimiento permite redactar evidencia normalmente inmutable, sin desactivar triggers ni conceder UPDATE al rol tenant. Un testigo transaccional sin PII habilita únicamente al propietario de mantenimiento y se elimina antes del commit. Ante error se revierte toda la operación. Los respaldos históricos, archivos exportados y mensajes ya entregados fuera de PostgreSQL no se modifican con este endpoint.

## Endpoints

Todos son POST, sin cuerpo, destinatarios ni fechas elegidos por quien llama:

| Endpoint | Resultado |
| --- | --- |
| `/internal/retention/anonymize-expired` | Campañas anonimizadas y postergadas; nunca borra eventos ni personas. |
| `/internal/drafts/cleanup-abandoned` | Elimina solamente `intake_drafts` sin actividad o vencidos. |
| `/internal/authorizations/expiry-notices` | Encola un aviso fijo por autorización/período próximo a vencer. |
| `/internal/operator/pending-digest` | Encola un resumen por operador/período únicamente si hay pendientes. |

Se exige `X-Hooklight-Maintenance-Token`, con secreto de al menos 32 bytes configurado en backend. Sin configuración responde 503; sin credencial válida, 403. El rol tenant no puede invocar la función de anonimización en PostgreSQL. Las repeticiones y concurrencia no duplican el efecto.

`intake_drafts` ya existe en servidor desde la migración 057 y contiene exclusivamente formularios **sin firma ni envío**. La limpieza no toca solicitudes firmadas, contenido aprobado, agenda, ejecución ni borradores de correo de campaña. El worker de expiración y el endpoint comparten `purge`. Las fechas de los nuevos borradores, la cookie y su correo de recuperación usan el mismo parámetro; los borradores anteriores conservan como máximo su vencimiento ya informado.

## Cola y correos

La migración 058 extiende **`campaign_authority_notifications`**, manteniendo sus estados, worker, preflight Mailpit, callbacks firmados y Workflow 13 para Mailgun. No crea otra cola ni otro worker de correo. Los nuevos tipos son `authorization_expiry` y `operator_digest`.

El aviso selecciona autorizaciones confirmadas y actualmente vigentes dentro de la ventana configurable. Una autorización posterior ya aprobada con período más amplio suprime el aviso anterior. La clave única combina UUID de autorización y vencimiento normalizado a UTC. El texto profesional es fijo: organización, fecha argentina y una instrucción configurable para solicitar el enlace privado de renovación. No crea ni aprueba renovaciones.

El digest cuenta solicitudes pendientes, renovaciones pendientes y revisiones de sistemas/alcance; incluye ingresos antiguos sin revisión que no estén representados por una solicitud. Evita contar la misma solicitud dos veces. Incluye conteos y hasta diez elementos, con enlace al panel configurado. Se envía a usuarios activos con membresía activa `platform_admin`, siguiendo la selección de operadores del circuito administrativo existente. No se encola un digest vacío.

Antes de reclamar y antes de liberar el mensaje externo se revalidan fuente, correo, membresía y contexto. Si los pendientes se resolvieron o se revocó al operador, se bloquea el aviso. Un fallo de transporte previo al claim conserva la cola; una reclamación interrumpida o resultado ambiguo queda `uncertain`, sin reenvío automático. Los correos no crean eventos de simulación.

## Configuración y habilitación

| Parámetro | Valor inicial / función |
| --- | --- |
| `organization_authorizations.data_retention_days` | 90 por defecto en el esquema existente; se usa el valor de cada autorización. |
| `HOOKLIGHT_DRAFT_RETENTION_DAYS` | 14, conserva la política de borradores existente; puede configurarse, por ejemplo, en 30. |
| `HOOKLIGHT_AUTHORIZATION_NOTICE_DAYS` | 7. |
| `HOOKLIGHT_OPERATOR_DIGEST_DAYS` | 1; usar 7 para períodos semanales. |
| `HOOKLIGHT_MAINTENANCE_TOKEN` / `HOOKLIGHT_MAINTENANCE_TOKEN_FILE` | Secreto interno; el archivo tiene prioridad. Sin valor predeterminado. |
| `HOOKLIGHT_RENEWAL_INSTRUCTION` | Instrucción para solicitar el enlace privado existente de renovación. |
| `HOOKLIGHT_OPERATOR_BASE_URL` | URL del panel; predeterminada LOCAL. |

Los valores de días de entorno se validan como enteros positivos. Los parámetros están expuestos en `docker-compose.hooklight-ai.yml`. El workflow permite ajustar la periodicidad desde n8n; el período de deduplicación del digest se configura en backend.

Pasos pendientes para habilitar la instancia de negocio:

1. Aplicar `058_create_scheduled_maintenance.sql` mediante el migrador LOCAL y desplegar el código actualizado. La migración por sí sola no anonimiza, elimina borradores ni encola correos históricos.
2. Configurar el secreto nuevo del backend y la credencial cifrada **Header Auth** de n8n `Hooklight Maintenance Token`, con nombre de header `X-Hooklight-Maintenance-Token`. Seleccionarla en los cuatro nodos HTTP del Workflow 14.
3. Importar `Workflow 14 - Hooklight Scheduled Maintenance.json`. Revisar backend de destino y horarios: 03:00 retención, 03:10 borradores, 09:00 vencimientos, 09:15 digest, todos en `America/Argentina/Buenos_Aires`. Luego activar el workflow.
4. Para correos LOCAL se conserva `local_safe`/Mailpit. El transporte externo mantiene los mismos cierres existentes: Mailgun requiere su habilitación expresa, perfil válido, responsable/operador autorizado y Workflow 13 configurado. No se cambió el modo ni se habilitó envío externo.

El workflow no contiene secretos, texto de correos, destinatarios ni consultas SQL. Solo llama los endpoints autenticados. Sus reintentos son seguros por la idempotencia del backend. La conexión al cron se entrega preparada; **todavía no está activa en la instancia de negocio**.

## Validación

- **148 pruebas aprobadas**, una omitida por falta de `pypdf` en el venv usado. Se cubren mantenimiento, avisos existentes, borradores, solicitudes, renovaciones, métricas, destinatarios y ejecución.
- Esquema real exportado sin datos y migración aplicada dos veces en una base descartable.
- Concurrencia: una campaña anonimizada una sola vez. Repetición sin cambios.
- Campaña activa con la misma persona: roster intacto. Cierre reciente dentro de retención: sigue protegido.
- Campaña activa independiente de la misma organización: no bloquea la limpieza. Nombre idéntico en otra ficha/fuente: se conserva.
- Siete proyecciones de eventos/entregas/métricas y el total canónico con sus tasas permanecen iguales.
- Fuentes firmadas, admisiones, renovaciones y snapshots sin los correos originales de los destinatarios limpiados.
- Fallo deliberado después de comenzar la redacción: rollback completo; testigo privado vacío. Reapertura de campaña y restauración de identidad rechazadas.
- Borrador de 31 días eliminado con parámetro 30; reciente conservado; repetición elimina cero.
- Encolado concurrente de vencimiento/digest produce un aviso de cada tipo; digest vacío produce cero; revocación del operador bloquea el siguiente.
- Dos mensajes sintéticos efectivamente recibidos por SMTP en Mailpit, verificados sin tracking de campaña y eliminados por su header administrativo exacto. Base descartable eliminada al finalizar.
- Sin modificaciones de datos de negocio, activación de workflows, tráfico Mailgun, stage, commit ni push durante la validación.

Validador reproducible: `project/hooklight-ai/scripts/validate_scheduled_maintenance.py`; código de prueba cargado en carpeta temporal, separado del servicio activo. Resultado resumido: `output/maintenance-validation-2026-10-19.json`.
