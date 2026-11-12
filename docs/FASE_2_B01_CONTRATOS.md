# B01 — Contratos de dominio, permisos y compatibilidad

Estado: contratos implementados y aislados; ninguna capacidad nueva habilitada en runtime.
Autoridad: `AUDITORIA_FINAL.md`, FASE 2D, B01 y decisiones B.1–B.3/S1–S8.

## 1. Límite de esta entrega

`app/domain_contracts.py` contiene documentos Pydantic inmutables, referencias,
estados independientes, validación de coherencia y hashes versionados.
`app/domain_commands.py` contiene requests y un catálogo declarativo de comandos:
actor, precondiciones, efecto único, transición, idempotencia, errores y bloque
responsable de implementarlo. No hay handlers, repositorios, SQL ejecutable,
routers, importación desde `main.py`/`models.py`, worker ni llamadas externas.

`ContractAvailability.runtime_enabled` y los comandos permanecen en `False`.
No se añadió una feature flag configurable que pudiera habilitarlos por accidente.
Estas clases se importan solamente desde las pruebas nuevas. Los contratos
actuales continúan en `app/models.py` sin modificación ni reexportación.

Validar JSON demuestra coherencia del documento, **no** pertenencia en DB,
autenticación, consentimiento, validación ética, aprobación humana, autoridad
del host, disponibilidad de proveedor ni autorización de envío. Los futuros
handlers deben recargar las entidades desde DB bajo RLS; nunca confiar en un
Approval, hash, actor, rol o estado recibido del navegador.

## 2. Identidades y documentos

Versión wire: `hooklight.domain.v1`. Las referencias nuevas usan UUID; campaign_id
continúa siendo texto. Las referencias de evidencia legacy admiten sus IDs
textuales originales y enlaces NULL, sin normalización ni generación de IDs.

| Documento | Identidad/contenido | Garantía de contrato |
|---|---|---|
| OrganizationRef / CampaignRef | organization_id / campaign_id | Contexto explícito; no equivale a autoridad global |
| EmailDocument | email_id, nombre, scenario | Correo independiente; no es variant_number |
| Revision | revision_id, number, origen/proveedor/modelo, artefactos | Número positivo sin límite legacy 32; nueva versión, no sobrescritura |
| Artifact / Content | artifact_id, participante/dirección/tipo, asunto/remitente/HTML/landing/origen público | Contenido efectivo; no plantilla libre que se personalice después de aprobar |
| RecipientSet | recipient_set_id/version, explicit o all_authorized_snapshot, tupla de destinatarios | “Todos” siempre contiene IDs concretos; duplicados rechazados |
| Approval | approval_id, revisión/hash, decisión, actor y fecha con zona | Decisión independiente de selección; objeto no constituye prueba de autoridad |
| ExecutionItem | revisión + aprobación + conjunto | Revisión aprobada exacta, mismo tenant/campaña/correo y destinatarios cubiertos por artefactos |
| ExecutionSelection | selection_id/version, elementos seleccionados | Una revisión por correo; totales de entregas y destinatarios únicos distintos |
| DeliveryRef / DeliveryAttribution | delivery_id actual, draft compatible y referencias nuevas | Nueva atribución sin regenerar identidad de entrega/tracking |
| EventRef | event_id y referencias opcionales originales | Conserva ausencia de correlación histórica |
| LegacyEvidence | IDs/estado original/procedencia conocida | Solo lectura; contenido actual del draft no acredita bytes enviados |
| PreparationPlan / LocalOperationState | prueba, selección, configuración, URL, expiración/evidencia | Un destinatario/una entrega; preparación no concede autorización de envío |
| ReportPopulation | campaña/correo/revisión, período, población, unidad y métrica | Denominador explícito, bucket legacy sin atribución inventada |

Los modelos rechazan campos desconocidos. Colecciones inmutables y revalidación
de instancias anidadas evitan extender un conjunto validado mediante mutación
de una lista. No usar `model_construct`/`model_copy(update=...)` como sustituto de
validación de entrada. Los límites máximos de tamaño son de documento, no
permisos para crear 10.000 destinatarios ni sustitutos de rate limiting.

La revisión representa el manifiesto de artefactos personalizados: contenido
idéntico puede reutilizarse lógicamente, manteniendo identidad por destinatario.
Añadir un destinatario que requiera nuevo artefacto exige revisión/aprobación
nueva. Una selección puede ser un subconjunto de los artefactos aprobados.

### Hash y significado de aprobación

`document_hash(kind, document)` usa SHA-256 de JSON UTF-8 con claves ordenadas,
separadores compactos, Unicode exacto y prefijo de versión/tipo. Incluye los IDs,
el contexto y los campos completos del documento. Orden de arrays significativo;
los productores conservarán el orden del snapshot. No normalizar HTML/espacios
ni cambiar remitente/landing/origen después de aprobar. La serialización de
fechas y UUIDs se hace mediante Pydantic `mode="json"`; no se hashea una
representación Python ni JSON con reglas variables por cliente.

Hash no es firma ni secreto. El backend debe comparar con la revisión aprobada
persistida y comprobar el actor/permiso vigente. Este protocolo **no reemplaza**
`live_test.py:digest`, preview_hash, approved_content ni hashes históricos.
La aprobación legacy conserva su protocolo y alcance. B07/B22 implementarán
la coexistencia; B01 no transforma ningún guard ni aprobación actual.

## 3. Estados y comandos independientes

Ejes de EmailState: contenido, revisión humana, selección y entregas. Un correo
puede estar aprobado/no seleccionado/sin entregas. Una revisión nueva nace sin
revisión humana; no cambia la aprobación ni entregas de una revisión anterior.
La historia de entregas puede permanecer al deseleccionar o revisar contenido
nuevo. `selected` requiere aprobación; no existe el estado compuesto
“aprobado por tanto enviado”.

El catálogo `COMMANDS` es la fuente machine-readable. Sus transiciones describen
intenciones; no hay función que las aplique a datos. `requested` no significa
`ready`; solicitar safe no acredita modo efectivo. Reservar para envío produce
pendiente, nunca certeza inmediata de aceptación/recepción.

Todas las mutaciones futuras requieren membresía vigente, pertenencia de cada
recurso, capacidad habilitada y control de versión en servidor. Para creación,
`expected_version` corresponde al padre/contexto previamente leído; la identidad
propuesta de campaña no autoriza reutilizar otra campaña. Para cambios,
corresponde al recurso objetivo; un valor obsoleto falla, no mezcla cambios.

Idempotencia común: actor autenticado + tenant + campaña + comando + clave UUID.
El servidor guardará hash del request validado y resultado durable: misma clave
y hash devuelven la misma operación; misma clave con otro hash da conflicto.
No generar otra clave automáticamente tras timeout. Verificar permiso actual
tanto al iniciar como al consultar/reintentar. Una reserva incierta permanece
bloqueada aunque se suministre una clave nueva.

| Comando | Rol permitido | Request | Precondición específica / efecto único | Implementación futura |
|---|---|---|---|---|
| create_campaign | Admin/gestor | CreateCampaignRequest | Autorización institucional / campaña draft en contexto | B03 |
| create_email | Admin/gestor | CreateEmailRequest | Campaña editable / identidad Correo | B04 |
| generate_revision | Admin/gestor | GenerateRevisionRequest | Destinatarios autorizados, contenido validado / revisión nueva sin aprobación | B05 |
| edit_revision | Admin/gestor | EditRevisionRequest | Padre/hash vigentes, artefactos de reemplazo / revisión nueva | B05 |
| replace_recipients | Admin/gestor | ReplaceRecipientsRequest | Consentimiento y nueva versión / snapshot, invalidar preview pendiente | B06 |
| approve_revision | Admin/aprobador | ApproveRevisionRequest | Hash efectivo y consentimiento / registrar aprobación solamente | B07 |
| reject_revision | Admin/aprobador | RejectRevisionRequest | Hash efectivo / rechazo solamente | B07 |
| request_correction | Admin/aprobador | RequestCorrectionRequest | Hash efectivo / pedido de corrección solamente | B07 |
| select_execution | Admin/gestor | SelectionRequest | Manifiesto aprobado y sin claim incompatible / nueva selección | B08 |
| deselect_execution | Admin/gestor | SelectionRequest | Sin claim incompatible / deselección versionada | B08 |
| confirm_schedule | Admin/gestor | ScheduleRequest | Preview/selección/ventana vigentes / deliveries planificados | B09 |
| activate_campaign | Admin/aprobador | ActivateRequest | Campaña ordinaria, agenda y aprobación vigentes / habilitar ejecución ordinaria | B10 |
| deactivate_campaign | Admin/aprobador | ReasonedRequest | Conservar claims / bloquear nuevos claims ordinarios | B10 |
| close_campaign | Admin/aprobador | ReasonedRequest | Ventana terminada y sin entrega incierta / cerrar resultados | B11 |
| authorize_live_recipient | Admin LOCAL | AuthorizeRecipientRequest | Autorización explícita unitaria / permiso acotado, no aplicar allowlist por crear | B19 |
| prepare_live | Admin LOCAL | PrepareLiveRequest | Allowlist ya autorizada, IA aprobada, plan vigente / preparación sin activar/claim/enviar | B21 |
| send_live | Admin LOCAL | SendLiveRequest | Preparación/preview/consentimiento/allowlist vigentes y confirmación / reservar atómicamente una entrega | B22 |
| reconcile_live | Admin LOCAL | ReasonedRequest | Evidencia autorizada / reconstruir lectura sin reset ni envío | B22 |
| block_live_sends | Admin LOCAL | ReasonedRequest | Conservar claims / cerrar admisión de envíos reales | B23 |
| return_safe | Admin LOCAL | SafeRequest | Admisión cerrada, claims conciliados y política de tracking / solicitar perfil safe y verificarlo | B23 |

Admin significa `platform_admin`, gestor `campaign_manager`, aprobador `approver`.
Analyst/member/roles Partner no están autorizados para estos comandos. No se
crean roles `org_admin`, `client` o `jurado`. Las lecturas futuras de B12/B17
deben distinguir resultados/PDF para analyst de borradores/auditoría internos;
Partner conserva su cartera sin autoridad automática sobre tenants cliente.
No se modificó ninguna dependencia actual de `auth.py` ni la protección de
membresías Partner.

LOCAL sensible añade autenticación reciente, entorno LOCAL, autorización propia
del ejecutor y versión exclusiva de configuración. Production sigue siendo
entorno de despliegue; no valor seleccionable del modo LOCAL. No se sustituye
JWT/OIDC por un campo `role` en el request: ese campo se rechaza.

Errores declarados: capability_disabled (404 hasta habilitar), invalid_contract
(422), forbidden/scope_mismatch (403 o 404 para no enumerar recursos), invalid_state,
stale_version, idempotency_conflict, approval_required, consent_required,
content_invalid, allowlist_mismatch, preparation_expired, configuration_changed,
reservation_blocked, outcome_uncertain y legacy_read_only (409 en una capacidad
habilitada con estado incompatible). Se conservarán mensajes sin secretos.
`retry_same_operation_only` no autoriza un retry: únicamente prohíbe crear otra
operación para eludir el rechazo. No hay nuevos códigos HTTP emitidos hoy.

## 4. Contrato DB/RLS propuesto, no migración aplicada

Los nombres siguientes quedan reservados por este diseño. Columnas de PK/FK
son especificación para B04–B09, no tablas creadas por B01. Nada de esto cambia
roles, políticas o constraints de la DB actual.

| Tabla futura | Claves/relaciones obligatorias |
|---|---|
| campaign_emails | id UUID PK; UNIQUE(organization_id,campaign_id,id); FK compuesta al tenant/campaña |
| campaign_email_revisions | id PK; FK completa al Correo; UNIQUE(email_id,number); hash inmutable; UNIQUE(org,campaign,email,id,content_hash) para aprobación |
| campaign_email_artifacts | id PK; FK completa a revisión; FK(org,participant_id); UNIQUE(revision_id,participant_id); contenido efectivo inmutable |
| campaign_revision_reviews | id PK; FK(org,campaign,email,revision,revision_hash); actor/fecha/decisión; append-only, sin UPDATE de bytes aprobados |
| campaign_email_recipient_sets | PK(id,version); FK al Correo y tenant; basis y hash del conjunto |
| campaign_email_recipient_members | PK(set_id,set_version,participant_id); FK completa al conjunto y participante del mismo tenant; dirección/tipo como snapshot |
| campaign_execution_selections | PK(id,version); FK(org,campaign); hash y estado de selección |
| campaign_execution_items | PK(selection_id,selection_version,email_id); FK completas a revisión, aprobación y conjunto; una revisión por correo en ese manifiesto |
| campaign_delivery_attributions | delivery_id PK/FK; referencias completas a artefacto, revisión, selección, participante, tenant/campaña; evidencia vieja enlazada solo si inequívoca |
| campaign_legacy_draft_links | legacy_draft_id UNIQUE/FK; email_id/revision_id y procedencia; idempotencia por ID original, nunca por texto/variante |
| local_operation_requests / live_test_preparations | PK operación; unique de clave idempotente y alcance; actor/hash/vigencia/configuración/estado/lease; B19/B21, nunca guardar secretos |

FKs de nuevas relaciones deben incluir tenant/campaña y resource ID; un UUID
válido no prueba pertenencia. Agregar UNIQUE compuestos necesarios a los padres
mediante migraciones incrementales. No usar ON DELETE CASCADE para borrar nueva
evidencia: RESTRICT/NO ACTION y archivo visual. No cambiar reglas de eliminación
históricas como efecto secundario; impedir borrado operativo por API/permisos.

Toda tabla por tenant: ENABLE + FORCE ROW LEVEL SECURITY; políticas USING y WITH
CHECK para el contexto autorizado; runtime `hooklight_rls_runtime` NOBYPASSRLS y
NOINHERIT. Vistas nuevas con security_invoker. Ninguna función privilegiada recibe
el tenant del cliente como prueba suficiente; comprobar autoridad y fijar contexto
según contrato existente. B01 no introduce conexiones superuser ni un camino de
escritura alternativo. RLS no sustituye permisos de acción/consentimiento.

La FK de una aprobación solo acredita referencia, no decisión aprobada ni
vigencia: B07–B10 deberán imponer checks transaccionales/función de claim que
verifiquen decisión/hash/consentimiento/selección. Pruebas PostgreSQL reales de
allowed/denied/cross-org y concurrencia pertenecen a esos bloques.

### Draft compatible, índices y variantes

Se conserva `campaign_deliveries.draft_id UNIQUE`: cada entrega nueva necesita
su propia proyección draft. UUIDv5 y `(campaign_id,participant_id,variant_number)`
con variantes 1–32 siguen significando identidad **legacy**, no revisiones.
La migración aplicada 018 no se edita.

Diseño incremental de B05: discriminador `model_kind` legacy/domain_v1, enlace
`artifact_id` para proyecciones nuevas y variant_number NULL solo en domain_v1.
Un CHECK preserva 1–32 y NOT NULL lógicos para legacy y exige artifact_id para
domain_v1. Un UNIQUE(artifact_id) identifica la proyección nueva; su ID no reutiliza
el de un draft ya entregado. El índice parcial de variantes se limita al grupo
legacy, conservando sus valores y unicidad. No levantar `draft_id UNIQUE` para
compartir un draft entre 50 deliveries.

Secuencia futura: expandir columnas/constraints compatibles → adaptar escritor
legacy y predicado ON CONFLICT para ambos índices → reemplazar índice parcial
mediante migración nueva → habilitar escritor domain_v1. Nunca dejar un escritor
antiguo sin índice inferible. El predicado legacy nuevo incluye model_kind='legacy'
y las condiciones de no-NULL actuales; mientras exista el índice más amplio el
predicado más específico también lo puede usar. Ensayar la secuencia y más de 32
revisiones en PostgreSQL temporal en B05; B01 solo fija este contrato.

Las restricciones de Agenda por participante/secuencia/día y campaña/horario de
017 siguen siendo restricciones de planificación. Seleccionar varios correos no
autoriza violarlas: B09 distribuye dentro de ventana o rechaza el preview con
motivo; no borrar constraints de frecuencia para hacer pasar una selección.

## 5. Compatibilidad y mapa de evidencia

Dos rutas explícitas: legacy y domain_v1. B01 no promueve campañas. Las nuevas
capacidades permanecen cerradas hasta sus consumidores; campañas activas,
cerradas o con claims inciertos conservan su ruta compatible. Un request legacy
contra recurso nuevo deberá adaptarse inequívocamente o rechazarse; nunca caer
silenciosamente al scheduler de primeros N.

| Caso mínimo | Tratamiento fijado |
|---|---|
| Draft mutable | Capturar contenido disponible como legacy_snapshot; edición posterior crea versión; texto perdido no reconstruido |
| Draft aprobado/rechazado | Conservar actor/fecha/estado; no inventar aprobación del nuevo modelo |
| Varios drafts iguales o con igual variante | Un vínculo por draft; no agrupar por igualdad textual ni asumir correo compartido |
| Draft → Correo | Insertar mapping único por draft_id una sola vez y reutilizarlo al repetir backfill; asignar ID nuevo solo a entidad nueva |
| Organización/campaña NULL o ambigua | No inventar padre ni mapear a tenant actual; LegacyEvidence y lectura administrativa restringida |
| Delivery/evento sin draft o vínculo completo | Mantener ID y métricas legacy; atribución desconocida, no aproximación por fecha/dirección |
| Campaña cerrada/PDF | Solo lectura histórica; documento PDF existente intacto; render futuro conserva semántica y señala límites |
| Campaña activa/programada/incierta | No promover durante ejecución ni regenerar su agenda; conciliación por misma identidad |
| QA/Live Tests | No clasificar, mover, limpiar, fusionar ni reautorizar en B01 |
| Guard consumido/reserva pendiente | No reset, traslado, nuevo run automático ni cambio de transporte de su delivery |

Backfill futuro reanudable por claves únicas, transaccional por campaña y con
preview de excepciones. Hash/contadores de evidencia antes/después; un mapping
no cambia filas originales. `LegacyEvidence` no es un importador ni modifica
el estado original. Acceso live a evidencia/DB no se verificó en B01 porque no
se tocó DB ni se ejecutó ningún adaptador.

## 6. API y navegación canónica futuras

Sin nuevas rutas registradas. Contratos JSON serializables, JSON Schema disponible
mediante `model_json_schema()`. Las rutas propuestas quedan bajo el API privado
y sus dependencias JWT/OIDC/RLS; el gateway público jamás las expone.

Base propuesta de recursos: `/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}`.
Correo `/emails/{email_id}`, revisión `/revisions/{revision_id}`, conjuntos
`/recipient-sets/{id}/versions/{version}`, selecciones de campaña
`/execution-selections/{id}/versions/{version}`. Acciones POST nombradas por los
comandos de §3; las revisiones y decisiones no se actualizan con un PUT destructivo.
GLOBAL es lectura Admin explícita de B12, no tenant='*' ni bypass RLS.

Ruta UI canónica propuesta: `#/organizations/{organization_id}/campaigns/{campaign_id}/emails/{email_id}?tab=content`.
Sin tokens/recipient/HTML en URL. Sidebar, búsqueda, actividad y resumen llevan al
mismo recurso. Resolver permiso/contexto antes de mostrarlo, invalidar respuestas
tardías al cambiar tenant y restaurar foco/origen al cerrar drawer. Los enlaces
actuales no se sustituyen en B01; adaptación en B13. Guard conserva organización
→ Protección, diagnóstico técnico únicamente en Centro LOCAL.

## 7. n8n y Live Test

`WorkflowDeliveryEnvelope.payload_version = hooklight.delivery.v2`: conserva
delivery_id/draft_id y añade tenant/campaña/correo/revisión/artefacto/selección,
hash efectivo y versión de configuración. La clave idempotente persistida se
reutiliza al consultar/reintentar. No autoriza enviar por contener estos campos.
El consumidor deberá validar contra claim/manifiesto persistidos. Generación
futura transportará scope/email/parent_revision/idempotency_key de
GenerateRevisionRequest y devolverá Revision; no aprobará al generar.

Contrato legacy y Workflow 9 permanecen intactos. B05 adapta generación, B10
prueba consumidor antes de habilitar productores; versión desconocida se rechaza,
sin fallback implícito. Instalar/publicar workflow y gestionar credenciales sigue
siendo operación técnica separada.

PreparationPlan contiene selección unitaria de origen ai_provider, URL HTTPS
idéntica al contenido aprobado, configuración y expiración. Puede describir una
preparación aún no verificada: fecha/estado/allowlist efectiva, origen público,
callback y aprobación se revalidarán en B21/B22, no al parsear el documento.
Manual_for_origin no es comprobación del proveedor ni callback recibido.
Content valida sintaxis de origen sin credenciales/ruta/query; no acredita
conectividad, exposición segura o ausencia de SSRF, que corresponden a B20.

Preparar no activa, arma, reclama, reserva ni envía. `send_live` exige otro request
y frase `ENVIAR 1 CORREO REAL A <destinatario>` en su contrato futuro. Las frases
actuales de Live Test no se modifican. Autorización inicial del destinatario es
otro comando; introducir una dirección no amplía allowlist. `return_safe` no
borra claims ni promete revocar mensajes aceptados y conserva una decisión
explícita sobre tracking. Ninguno de estos comandos tiene implementación hoy.

## 8. Métricas y PDF

ReportPopulation fija dimensiones campaña/correo/revisión, período y población
selected/scheduled/accepted/delivered. Unidad: deliveries, unique_recipients o
shared_mailboxes. Métrica: opened_unique, clicked_unique o delivered_unique;
numerador cuenta unidades únicas de esa cohorte que cumplen la métrica, no eventos
crudos ni aperturas repetidas. Denominador es el tamaño de la misma cohorte/ventana;
cero representa tasa no disponible, no 0% por división artificial. Eventos crudos
se informan aparte y nunca se validan como una tasa de únicos.

Aceptado, delivered y apertura no son sinónimos. Destinatarios repetidos entre
correos cuentan varias deliveries pero una dirección única de campaña; casillas
compartidas no multiplican personas por usuarios estimados. B11 deberá verificar
joins sin duplicación y reconciliar el agregado con el bucket legacy_unattributed.
No repartir proporcionalmente eventos legacy entre correos nuevos.

PDF sigue exigiendo cierre y permiso. Detalle individual requiere autorización y
auditoría específicas; tener acceso a agregado no concede lectura de identidades.
Sin tabla de reportes/versiones creada en B01 y sin regenerar PDF histórico.

## 9. Ejemplos verificables y rollback

Fixtures ejecutables: `tests/test_domain_contracts.py`.

| Recorrido de documentos | Resultado esperado |
|---|---|
| A aprobado/50 + B aprobado/1 no seleccionado + C aprobado/todos congelados=60 | Selección A/C = 110 entregas y 60 destinatarios únicos; B aprobado/sin envío |
| Nueva revisión 33 | Válida como Revision; variant_number=33 sigue inválido en CampaignContext legacy |
| Cambiar asunto/remitente/HTML/landing/URL tras aprobar | ExecutionItem rechaza stale_approval |
| Tenant/campaña/correo/revisión/dirección ajenos | Documento incoherente rechazado; DB deberá comprobar pertenencia real en futuros bloques |
| Legacy closed/draft/correction_requested con NULL | IDs/estado conservados, sin atribución ni permiso de escritura inventados |
| Run incierto/consumido o preparación ready | send_authorized sigue False; no genera operación ni libera reserva |
| Preparar con send/activate/claim/reset_guard | Campos extra rechazados; esquema no ejecuta ninguna acción |
| Cambiar modo a production, cantidad=2 o confirmación equivocada | Request incompatible rechazado |

La revisión manual de estos ejemplos es lectura de fixtures/requests/resultados,
no QA de UI ni una prueba de envío. Las pruebas también comparan los roles con
dependencias actuales de auth y la serialización de modelos legacy. No ensayan
PostgreSQL/RLS porque B01 no crea persistencia ni toca esa frontera runtime.

Rollback lógico: dejar de importar/retirar los dos módulos y sus pruebas/doc de
contratos; no hay consumidor productivo que desconectar ni migración que revertir.
El catálogo no se expone por UI/API y ninguna variable de entorno lo activa.
Resultados y evidencia de ejecución se registran en AUDITORIA_FINAL.md.
