# B10 — Ejecución compatible, worker y contrato n8n

Implementación LOCAL del bloque B10 de FASE 2D y ActivateRequest B01. B11 no
implementado. FASE 3 pausada. Este contrato implementa el consumidor que B09
documentaba como futuro; no transforma agendar en activación o autorización real.

## Autoridad y operaciones

La procedencia persistida B03/B04/B05/B08 selecciona el modelo; jamás se infiere
intención por ausencia de campos. Para el modelo nuevo, sólo una agenda B09
vigente y su selección B08 exacta pueden alimentar al motor. B no entra en una
selección A+C aunque esté aprobado, tenga recipients o aparezca primero en DB.

Admin/aprobador, conforme B01, obtiene POST
`/v1/operator/campaigns/{campaign_id}/execution/preview` y confirma POST
`/v1/operator/campaigns/{campaign_id}/activate`. El comando cerrado incluye
schedule_id/version/hash, selection_id/hash, expected_version, preview_hash,
idempotency_key UUID, confirmation=ACTIVAR y observaciones opcionales. El servidor
reconstruye el resumen y revalida JWT/membresía. Misma clave/actor/hash recupera
la activación durable; otra composición o segunda activación distinta da 409.
Un request nuevo inválido no cae al request legacy. Activar no llama n8n/SMTP ni
crea Delivery; habilita exclusivamente la agenda confirmada para procesamiento
posterior en LOCAL safe. La UI muestra A+C, cantidad, período Buenos Aires y Mailpit
antes de la confirmación; preserva la clave tras pérdida de respuesta.

GET `/v1/operator/campaigns/{campaign_id}/execution` devuelve activación y unidades
operacionales a Admin/gestor/aprobador. No incluye HTML ni direcciones. La
desactivación existente sigue siendo Admin/aprobador y corta nuevas admisiones;
no reinterpreta un intento que ya entró al transporte.

## Tiempo, materialización y revalidación

El worker usa las intenciones persistidas B09 y el reloj de PostgreSQL. No acepta
un reloj ni due time del cliente. `scheduled_for <= clock_timestamp()` es condición
de admisión: una campaña activa no adelanta sus items. TIMESTAMPTZ, zona Buenos
Aires, secuencia por destinatario, horarios y snapshots conservan su significado
B09. No se recalcula la agenda ni se eligen tolerancias rápidas; el trabajo vencido
sólo es elegible mientras siguen vigentes las ventanas de campaña e institución.
Para cada destinatario, una intención anterior debe estar sent antes de la siguiente.

En claim se insertan **unidad durable + Delivery claimed**, en la misma transacción.
Antes del due time no existe Delivery del modelo nuevo. La proyección draft B05 ya
existente sigue vinculada para tracking/historia; no es fuente del payload. La
Delivery representa una reserva operacional concreta y mantiene draft_id UNIQUE.

Activación, claim y admisión al transporte verifican: Organization/Campaign; modo
local_safe; agenda y selección vigentes; aprobación efectiva B07 de esa revisión;
revision/hash; RecipientSet ID/version/hash; documentos y hashes inmutables B05;
consentimiento/dirección/casilla y pertenencia institucional actuales; política,
revisión del intake, autorización y ventanas; estado de Campaign y configuración.
Una revisión nueva sin aprobación no elige latest ni cambia la referencia efectiva.
Cambios relevantes dan 409: no sustituyen contenido, destinatario, aprobación,
selección ni agenda. Si la misma autoridad vuelve a ser válida, un claim que aún
no inició transporte puede revalidar su snapshot original.

Los locks de organización/campaña y B08 serializan admisión/reprogramación;
Email usa los mismos locks de B05–B09. Authorization, intake, sistemas y
participantes se mantienen bloqueados durante la decisión transaccional. Una
revocación anterior a esa decisión impide proceder; una operación ya admitida
puede necesitar conciliación y nunca se relanza automáticamente.

## Identidad, estados y retries

Identidad UUIDv5: schedule_id + schedule_version + intention_id. Delivery deriva de
esa unidad. Unicidad durable por agenda/versión/intención y por Delivery, FKs
compuestas y transacciones impiden duplicados incluso entre dos workers/procesos.
Un worker puede recuperar la referencia de un claim previo sin volver a crearlo.

La intención B09 permanece inmutable en planned. Pending/due/bloqueada expresan
elegibilidad, no nuevas versiones editoriales. La unidad usa:

- claimed → dispatching o cancelled;
- dispatching → sent, failed o uncertain;
- terminal: sin reapertura ni cambio de resultado.

`transition_log` se agrega exclusivamente por trigger con origen/destino/hora;
payload, referencias e historia previa no se reemplazan. La activación tiene actor,
recibo y auditoría. Completion conserva un único resultado por Delivery; mismo
resultado devuelve replay, uno distinto da 409. Sent crea una sola correlación de
event por Delivery; no significa delivered ni recepción confirmada.

La transición dispatching **se confirma antes de SMTP**. Sólo un caller puede
entrar al transporte; otro callback recupera el resultado o incertidumbre. No hay
lease que expire y permita reenviar: SMTP no ofrece exactamente una recepción
tras timeout/respuesta perdida. Timeout, proceso interrumpido o aceptación sin
confirmación dejan admisión consumida/resultado incierto para conciliación. No se
reenvía automáticamente ni se fabrica otra intención. Failed se reserva para un
resultado inequívoco del ejecutor; el adaptador SMTP trata una excepción como
uncertain. Esta decisión sacrifica retry automático de transporte para garantizar
ausencia de duplicados; no implementa un nuevo flujo de conciliación B11+.

Errores: 401 sesión; 403 rol/firma/alcance técnico; 404 recurso ajeno; 409
precondición/configuración/estado/idempotencia incompatibles; 422 contrato abierto
o manipulado; 503 disponibilidad DB. Un retry nunca amplía autoridad.

## Contrato n8n y payload

Workflow 9 agrega una rama aislada e **inactiva**:
`hooklight-manifest-execute` → POST `/internal/n8n/manifest-execute`.
Publicación/importación/credenciales y habilitación de worker quedan como operación
técnica separada; esta implementación no las ejecuta.

n8n recibe exclusivamente `hooklight.execution.v1`:

```json
{
  "schema_version": "hooklight.execution.v1",
  "organization_id": "UUID",
  "campaign_id": "Campaign",
  "schedule_id": "UUID",
  "schedule_version": 2,
  "intention_id": "UUID",
  "execution_id": "UUID",
  "delivery_id": "UUID",
  "payload_hash": "SHA256"
}
```

Todas esas referencias se firman juntas en una capacidad HMAC de 120 segundos
para la acción exacta, junto al marcador n8n. Backend verifica firma, expiración,
Organization context, identidad completa y digest contra DB. La capacidad es
reutilizable únicamente para esa unidad; idempotencia durable reemplaza consumo
de nonce en B10. Las capacidades legacy conservan su semántica de un solo uso.
Una capacidad vencida se rechaza; no autoriza un intento nuevo.

La FK unidad → intención B09 → item B08 → Email/revisión/aprobación/RecipientSet y
artefacto acredita el vínculo completo. El snapshot privado
`hooklight.execution.payload.v1` contiene las referencias, recipient exacto,
contenido aprobado, HTML firmado de tracking y configuración congelada. n8n no
recibe ni selecciona asunto, cuerpo, dirección, secretos SMTP o tracking keys.
El backend realiza Mailpit y persiste el resultado; la respuesta de ese callback
es idempotente por Delivery. No existe endpoint nuevo de callback que acepte un
resultado de Mailgun ni contenido arbitrario.

Se verifican el hash del payload y el HTML firmado antes del transporte. Cambio
de URL, claves de tracking o configuración bloquea; nunca se re-renderizan bytes
distintos para hacer funcionar un snapshot anterior. Tracking sigue privado,
firmado por Delivery, sin URLs con identidad de Organization/recipient ni túnel.

## Persistencia, compatibilidad y operación segura

Migración incremental `041_create_manifest_execution.sql`: dos tablas nuevas,
execution_unit_id nullable en Delivery, unicidad y FKs compuestas, triggers y
validador SECURITY INVOKER. FORCE RLS, contexto Organization y NOBYPASSRLS se
mantienen; agendas/snapshots siguen sin UPDATE/DELETE para runtime. Sin backfill,
sin editar 040 o migraciones anteriores y sin reinterpretar Deliveries/events.

Legacy mantiene su adaptador, seguimiento y reportes/PDF. Requests de activación
legacy a Campaign nueva se rechazan; el consumidor existente del worker sólo se
adapta a la intención B09 exacta por marcador persistido. No vuelve a drafts si
falla B10. No hay transporte nuevo de Live Test; el canal /send y guards existentes
permanecen separados.

Admisión B10 puede cerrarse mediante `HOOKLIGHT_MANIFEST_EXECUTION_ENABLED=false`,
conservando lecturas, claims e historia. Mantener worker deshabilitado y conciliar
intentos admitidos; no borrar filas ni bajar el consumidor a una versión legacy.
Compose queda con HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED=false. El runtime
heredado conserva su modo/transporte; B10 no opera fuera de LOCAL safe/Mailpit.

Aceptación: suite Python completa; PostgreSQL descartable con A+C/B excluido,
claims/callbacks concurrentes, consentimiento, reemplazos, RLS, fake de transporte
y timeout; UI 1440/390 con respuesta perdida; lecturas y readiness del runtime.
Evidencia en `outputs/b10/`. No SMTP real ni Mailpit real durante las pruebas.
B11 — Métricas e informes con dimensión Correo/Revisión — sigue sin implementar.
