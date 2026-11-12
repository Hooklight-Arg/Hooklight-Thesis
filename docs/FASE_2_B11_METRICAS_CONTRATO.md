# B11 — Métricas e informes por Correo/Revisión

Alcance LOCAL de los 18 campos originales de B11 en FASE 2D. B12 no implementado;
FASE 3 pausada. B11 observa ejecución B10: no selecciona, aprueba, agenda, reclama,
envía ni reintenta. La UI final sigue asignada a B15/B16.

## Lectura y drill-down

Se amplía exclusivamente GET `/v1/operator/campaigns/{campaign_id}/monitoring`.
Los campos anteriores se conservan. El campo adicional `metrics` contiene:

| Campo | Significado |
|---|---|
| schema_version | `hooklight.metrics.v1` |
| period | Inicio persistido de campaña, fin observado y fin autorizado de envío |
| total | Consolidado de toda la campaña, incluido el bucket sin atribución |
| emails | Sólo correos con evidencia operacional; identidad B04 y nombre humano |
| emails[].revisions | Revisiones ejecutadas: ID estable, número B05 y sus métricas |
| legacy_unattributed | Evidencia sin atribución completa acreditada |
| focus | Correo/revisión solicitados; null si el recurso válido no tiene ejecución |

Filtros opcionales `email_id` y `revision_id` reutilizan recursos existentes.
Revisión exige correo (422). Recurso ajeno a campaña/organización o revisión de
otro correo: 404; UUID inválido: 422. El filtro sólo selecciona `focus`; siempre
se conserva el consolidado de campaña. No cambia la atribución ni el período.
Un correo B aprobado pero no ejecutado no aparece como envío en `emails`.
Un filtro B válido devuelve 200 y `focus=null`, sin inventar evidencia.

Admin, gestor, aprobador y analyst leen resultados con JWT y membresía vigente.
Member y roles Partner no ganan ese permiso. Revocación real produce 401.
No se añade detalle individual ni un permiso nuevo. El API no expone address,
recipient_key, user_id, participant_id, HTML, nombre de persona o estimación de
usuarios detrás de casillas en el nuevo campo. Las superficies anteriores y sus
permisos se conservan; B11 no amplía su información individual.

## Autoridad de atribución

La relación es Delivery → unidad B10 → intención B09 → Email/Revision B04/B05.
Los joins validan Organization, Campaign, unidad/Delivery, agenda/versión/intención,
participant y draft. PK/FK compuestas y unicidad existentes evitan multiplicación.
La intención referencia exactamente selección B08, revisión, artefacto y snapshot
autorizados. No se consulta latest, subject, similitud, revisión efectiva actual
ni contenido mutable para decidir la identidad ejecutada.

El tipo y clave de destinatario explícitos vienen del recipient congelado en el
payload B10. La clave se usa internamente para contar direcciones y no sale del
loader. Nombre actual de Email es presentación: un cambio de nombre conserva
email_id/revision_id y todos los conteos. Aprobaciones/revisiones posteriores
tampoco cambian ese join. B04–B10 mantienen sus prohibiciones de escritura tras
ejecución; las pruebas de cambios hipotéticos usan fixtures desechables y rollback.

Los eventos heredan dimensiones sólo si campaign_id, delivery_id y user_id
coinciden con la Delivery visible. Un enlace inconsistente conserva el evento
en su campaña original, sin atribución. No se confía en un email_id/revision_id
del cliente. Receipts correlacionan Organization + Campaign + Delivery.
Firmas, URLs, tracking, escritores e índices de deduplicación previos no cambian.

## Conteos y poblaciones

| Métrica | Regla |
|---|---|
| delivery_count | Registros de Delivery, incluidos estados no confirmados |
| delivery_statuses | Conteo por estado real persistido |
| accepted_deliveries | Delivery con sent_at o evento sent correctamente correlacionado |
| delivered_deliveries | Delivery con al menos un receipt delivered correctamente correlacionado |
| events | sent/open/click/bounce existentes: eventos crudos y usuarios únicos no NULL |
| provider_receipts | Recibos por tipo, sin confundirlos con eventos o entregas únicas |
| unique_recipients | Unión de direcciones de Delivery, usando snapshot explícito |
| individual_recipients / shared_mailboxes | Direcciones por tipo; una casilla nunca representa N personas |

Sent/accepted no prueba recepción SMTP; open tampoco. No se inventa submit ni
un evento delivered en la tabla events: el esquema captura sent/open/click/bounce,
y delivered procede de receipts. Un estado incierto no se presenta como aceptado
por el solo hecho de existir una Delivery o una apertura. Una confirmación
persistida delivered sí se informa, aunque el transporte no tenga confirmación
sent disponible.

`rates` extiende `ReportPopulation` B01 mediante `MetricRate` B11. Conserva
campaña/correo/revisión, métrica, población, unidad, numerador, denominador y
período. Añade scope, percent nullable y atribución mixed exclusivamente para el
consolidado con evidencia explícita y/o legacy. El modelo valida numerador ≤
denominador, período, padre de revisión y ausencia de IDs en legacy.

Poblaciones realizadas: accepted y delivered. Unidades: deliveries,
unique_recipients (direcciones) y shared_mailboxes. Métricas: opened_unique,
clicked_unique, delivered_unique. Cada tasa toma numerador y denominador de la
misma cohorte y ventana inclusiva. La cohorte accepted exige aceptación en el
período; delivered exige receipt delivered en el período. El numerador intersecta
la cohorte con las Deliveries con observación de esa métrica en el mismo período.
Duplicados de eventos/receipts no multiplican unidades. Denominador cero produce
percent=null/N/D; período legacy no acreditado produce `rates=[]`.

Selected/scheduled siguen siendo intención B08/B09, no resultados operacionales.
B11 no los convierte en Deliveries, no publica nuevas consultas de intención ni
tasas especulativas. Sus poblaciones siguen disponibles en contratos/lecturas
B08/B09, sin alterar su semántica.

Período: start_date de campaña hasta results_closed_at; antes del cierre,
min(results_close_at, reloj de DB). Si no hay fecha prevista, reloj de DB. Eventos
TIMESTAMP existentes se interpretan en UTC, conforme a escritores/configuración
LOCAL verificados; no se reescriben timestamps. Fin autorizado de envío se expone
por separado. Los conteos históricos crudos conservan todos sus eventos; las
tasas acotadas pueden diferir y el PDF lo explica con fechas.

Invariantes: Delivery/status/eventos crudos/aceptados/delivered de campaña se
reconcilian con desglose y bucket legacy. Únicos de direcciones o usuarios se
reconcilian por unión, nunca sumando únicos de correos/revisiones. No se suman
porcentajes. La misma dirección puede participar en más de un correo.

## Legacy y campañas cerradas

Sin relación operacional completa B10, Email/Revision quedan sin atribución.
El vínculo B04 a draft acredita identidad, pero un legacy_snapshot B05 capturado
después del envío no acredita el contenido ejecutado. No se promueve ese snapshot
como revisión histórica ni se reparte un evento sin Delivery entre correos.
No hay backfill ni modificación de eventos, receipts, drafts o Deliveries.

Las vistas y cifras anteriores de campaña continúan disponibles. Los loaders
se ejecutan con snapshot REPEATABLE READ / READ ONLY para que resumen y desglose
no observen diferentes momentos de ingreso de eventos. El informe sigue
exigiendo período completo, cierre y permiso. El PDF conserva resumen, período,
modo, horas observadas y privacidad anteriores; agrega tablas por correo/revisión
y sin atribución, cohortes y fechas explícitas. Cero denominador se identifica
N/D. Para ejecuciones nuevas, generación se describe con origen de revisiones
ejecutadas, no de drafts actuales sin envío. Legacy conserva su generación previa.
No se sobrescribe ni regenera ningún PDF histórico en disco; renders de prueba
son sintéticos y las lecturas HTTP históricas se verifican en memoria.

## SQL, performance y operación

Migración incremental 042_create_email_revision_metrics.sql. Tres vistas
security_invoker: campaign_delivery_attribution, campaign_event_attribution,
campaign_receipt_attribution; SELECT para hooklight_rls_runtime y ningún grant a
PUBLIC. Conserva FORCE RLS y NOBYPASSRLS/NOINHERIT. Dos índices nuevos por
campaign_id/delivery_id para events y receipts. Idempotente, sin tablas nuevas,
sin funciones SECURITY DEFINER ni backfill. No cambia 041 ni anteriores.

El loader usa cuatro consultas de datos independientes del número de correos
(una adicional si hay filtro), con agregación lineal en memoria. Monitoring
mantiene sus seis consultas previas, sin N+1. Joins de vistas son a relaciones
únicas. Los planes se verificaron bajo rol/contexto RLS. No se afirma una prueba
de carga masiva: una campaña grande puede requerir agregación SQL/paginación
posterior manteniendo estos denominadores y la privacidad.

Reporting no importa transporte, scheduler, worker ni n8n. Fallos de lectura
devuelven error; no se disfrazan como cero y no producen retries de transporte.
La migración debe instalarse antes del código consumidor. Rollback lógico:
restaurar los tres consumidores previos y dejar las vistas/índices y evidencia
intactos; no regenerar históricos. Construir/reiniciar con el source anterior
es un procedimiento técnico separado, nunca una acción de métricas.

## Aceptación LOCAL y límites

Pruebas focales de tasas, múltiples revisiones, unión de direcciones, ventanas,
legacy NULL, privacidad, JWT/permisos y revocación; integración PostgreSQL/API
desechable que conserva todas las garantías B10 y verifica A/r2, C/r4 y B sin
ejecución. La incertidumbre de C se mantiene: sus interacciones no inventan
aceptación de transporte. Fixture de casilla estimada en 50 usuarios cuenta una.
PDF extracción/render de cuatro páginas (dos informes de dos páginas) con tablas
completas, nombres humanos y sin PII. No hay QA desktop/390×844 porque no se
expuso/modificó UI. B15/B16 consumirán este contrato, sin anticipar B12/B13.

Evidencia y resultados: sección IMPLEMENTACIÓN B11 de AUDITORIA_FINAL.md y
outputs/b11/. Siguiente bloque exacto: B12 — APIs de lectura global y recursos
canónicos. No implementado.
