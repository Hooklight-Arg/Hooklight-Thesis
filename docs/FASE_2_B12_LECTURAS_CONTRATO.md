# B12 — Lecturas globales y recursos canónicos

Implementación LOCAL de B12 original de FASE 2D y ADENDA POST-B02. No implementa
navegación B13, Inicio B14, administración nueva ni comandos globales de dominio.

## Contexto y autenticación

GLOBAL es una capacidad explícita de lectura de un **usuario platform_admin**,
con autoridad vigente; no es una Organization, un UUID ficticio ni una selección
automática del primer tenant. El token global tiene `context=global`,
`organization_id=null`, `organization_name=null`, `analysis_enabled=false`.
La autoridad se revalida por membresía/usuario activos en cada request y en DB.

- `POST /v1/auth/local-login`: admite `context: "global"` con las credenciales
  actuales. Verifica contraseña y autoridad sin consultar/elegir Organization.
- `POST /v1/auth/exchange`: admite el mismo contexto para OIDC. Contexto global
  con organization_id contradictorio: 422 antes de contactar al proveedor.
  OIDC sólo se verificó con contratos/dobles; no se contactó un IdP real.
- `POST /v1/auth/context/global`: intercambio explícito desde la sesión de un
  platform_admin humano autorizado; no modifica membresías o sesiones persistidas.
- `GET /v1/auth/me`: admite organization_id/name nulos en la sesión GLOBAL.
- El login anterior conserva su default `context=organization` para compatibilidad
  con la UI actual. B13/B14 deberán solicitar expresamente la entrada GLOBAL.
- Los tokens técnicos no reciben ni pueden adquirir autoridad GLOBAL.

Los endpoints nuevos requieren `scope=global` o `scope=organization` (default
organization). El primer valor sólo admite platform_admin humano, incluso cuando
el token compatible conserva contexto org. El segundo requiere organización
autenticada. Un token GLOBAL no reutiliza el último tenant.

## Matriz de lectura

| Rol real | GLOBAL | Organización autenticada |
|---|---|---|
| platform_admin humano | Inventarios, detalle, actividad, pendientes, B11/PDF autorizados | Igual, dentro del contexto indicado |
| campaign_manager | 403 | Organization/Campaign/Email/Revision y lectura interna propia |
| approver | 403 | Igual lectura propia; B12 no concede comandos nuevos |
| analyst | 403 | Organization/Campaign, búsqueda de esas entidades, métricas/PDF propios; sin contenido, revisiones, actividad o pendientes internos |
| member | 403 | Sin acceso a esta API Operator |
| partner_admin/partner_manager/partner_analyst | 403 | Sin acceso a esta API Operator; sus APIs Partner conservan sus permisos |

No se crean `viewer`, `gestor` ni `org_admin`: los roles existentes de gestor y
vista de resultados son campaign_manager y analyst. Tener un agregado no concede
lectura individual ni participantes globales.

## Endpoints

Base `R = /v1/operator/resources`. Todos los endpoints de recursos son **GET**.

| Ruta | Contrato |
|---|---|
| R/context | Alcance efectivo, nombre de contexto, rol, disponibilidad GLOBAL; global_writes=false |
| R/organizations | Directorio acotado por permisos y filtros |
| R/campaigns | Inventario con nombre humano, Organization y estado de Campaign |
| R/emails | Identidad estable B04; no draft/latest revision como identidad |
| R/revisions | Identidad B05, número, hash, origen y última decisión B07; metadata, sin artefactos/recipients/documentos |
| R/search?search=nombre | La misma proyección canónica de Organization/Campaign/Email/Revision; analyst sólo Organization/Campaign |
| R/summary | Conteos por tipo, exactamente el alcance/filtros de los inventarios |
| R/activity | Auditoría paginada y vínculo canónico acreditable; sin detalles crudos |
| R/pending | Última revisión editorial sin decisión final/correction_requested en Campaign draft LOCAL safe e inactiva; solicitudes pending/correction_requested; Live Tests con atención registrada |
| R/organizations/{organization_id} | Detalle canónico de Organization |
| R/campaigns/{campaign_id} | Detalle de Campaign, cierre y enlace PDF; `metrics=true` consume B11 |
| R/emails/{email_id} | Detalle del Email y referencia efectiva de aprobación, usando `_effective_review` B07; metrics=true permite foco B11 |
| R/revisions/{revision_id} | Metadata inmutable/approval y foco B11 opcional |
| R/intakes/{intake_id} | Metadata de solicitud y propietario; sin contactos ni payload |
| R/campaigns/{campaign_id}/report.pdf | PDF existente con permiso de lectura, cierre y período; nunca detalle individual |

Aliases jerárquicos B01, con el mismo resolver y la misma identidad:

```
/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}
/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}/emails/{email_id}
/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}/emails/{email_id}/revisions/{revision_id}
```

Detalle directo puede recibir organization_id/campaign_id/email_id como padres
esperados donde corresponde. Los IDs recibidos **nunca determinan el propietario**.
Se resuelve la fila autorizada y se comparan sus padres: cualquier contradicción
o recurso ajeno devuelve 404 antes de entregar datos. UUID malformado: 422.

Cada resultado tiene `kind`, `id`, `name`, `organization_id`, `organization_name`,
`campaign_id`, `email_id`, `revision_id`, `metadata`, `canonical_url`, `owner_url`
y referencias a Campaign según pertenencia. La clasificación está separada del
nombre humano. Los IDs son los de las tablas originales; no hay entidades de
search-result ni copias por recorrido. El consumidor agrega el scope autorizado
a canonical_url; el vínculo no concede autoridad. Breadcrumbs se construyen con
los nombres y padres reales. Una solicitud no obtiene una Campaign inventada:
permanece vinculada a su Organization si no hay relación inequívoca.

Capacidades informativas: lectura de contenido según rol, métricas según tipo y
`commands_require_organization_context=true`. No prometen aprobación/ejecución de
un recurso: cada comando existente mantiene sus validaciones de rol/estado/hash.

## Paginación, filtros y búsqueda

Listas/search/activity/pending: `limit=1..100`, default 50, `cursor` opcional,
`items`, `total`, `next_cursor`, `scope`. Nunca se devuelve todo el inventario.
Keyset: catálogo por nombre humano normalizado, tipo e ID; auditoría por hora UTC,
tipo e ID descendentes. Empates resueltos por ID. El total se calcula sobre el
mismo conjunto autorizado **antes** del cursor; no es un total de todos los tenants
para usuarios acotados. El cursor queda vinculado al actor, rol, scope y filtros;
un cursor inválido/reutilizado con otro filtro produce 422. No contiene tokens.

Filtros compartidos: organization_id, campaign_id, email_id, classification,
include_tests, include_archived. Listados: search por nombre humano y state del
recurso (estado de Campaign; revisión expone decisión en metadata).
`include_tests=false` incluye operational/unclassified; true incluye demo/qa/live_test.
Clasificación/archivo son filtros de presentación; no conceden permisos ni impiden
abrir directamente un recurso autorizado. No hay inferencia de clasificación por
nombre. B02/historial/provenance no se reescriben.

Cada request usa una instantánea REPEATABLE READ. No se sostiene una transacción
entre páginas: cambios concurrentes de nombre/filtro requieren reiniciar la
consulta para una foto actual; no se promete un snapshot duradero cross-request.
Se probaron empates y recorrido completo de páginas sin repetición/pérdida sobre
el conjunto estable, además de páginas consecutivas de actividad.

## Métricas, aprobación y actividad

`metrics=true` llama al loader original B11 en la organización **derivada** del
recurso, en la misma transacción. No hay otra agregación, media de porcentajes ni
suma de únicos de subgrupos. Summary cuenta recursos; no inventa un denominador
operacional global entre Campaigns con períodos diferentes. El campo
`cross_campaign_unique_recipients=null` significa que no se publica esa métrica.
Las métricas operacionales comparables se consultan por Campaign/Email/Revision
mediante el mismo contrato `hooklight.metrics.v1`.

Email distingue la identidad B04 de su referencia efectiva B07. Las revisiones
canónicas publican metadata/hash, no sus artefactos o destinatarios. La referencia
efectiva no afirma usable/send_authorized; vigencia de recipients/contenido y
comandos siguen siendo autoridad B06–B10. Se preservan las lecturas antiguas de
contenido efectivo en contexto Organization y con permisos internos.

Activity expone id, hora, action, actor_role y Organization; relaciona recurso por
ID y ownership cuando la evidencia lo permite. No expone actor_email, details,
tokens, HTML, payloads o contactos. Sin correspondencia acreditada, resource=null.
Pending es una lectura de estados persistidos, no un motor de prioridades B14 ni
una autorización de aprobación. Las condiciones reales se revalidan al ejecutar
el comando correspondiente. Estados LT: armed/reserved/accepted_unconfirmed/
failed_or_uncertain; se respetan los filtros de pruebas y no se crea ningún run.

Un fallo DB/autoridad no se convierte en counts=0: 503 ante error; 403 por falta
de capacidad; 401 ante sesión revocada. Cero/null sólo representan resultados
vacíos o contratos que explícitamente no publican un valor.

## Seguridad PostgreSQL

Migración incremental **043_create_canonical_reads.sql**; no cambia 042/anteriores.
SHA-256 aplicado LOCAL:
`f4aa43209a6d8c133b79805ef1008c5dd3bd071bf341a73e792d44ae86095401`.
Sin backfill ni mutación de evidencia.

Todas las consultas B12 bajan a `hooklight_rls_runtime`:
NOSUPERUSER/NOBYPASSRLS/NOINHERIT, transacción read_only/REPEATABLE READ,
actor/scope/org locales a la transacción. GLOBAL deja org vacía, que el helper
existente interpreta NULL. No se modifica la sesión para recorrer organizaciones.

Nueve políticas nuevas **FOR SELECT** únicamente: organizations,
organization_classifications, campaigns, campaign_emails, campaign_email_revisions,
campaign_revision_reviews, security_audit_logs, intake_submissions, live_test_runs.
No se cambia FORCE RLS, no hay políticas globales de INSERT/UPDATE/DELETE ni grants
de escritura nuevos. El predicado exige scope GLOBAL, org NULL y platform_admin
activo acreditado. Cada API devuelve una proyección mínima de esas filas, nunca
documentos sensibles por mera accesibilidad del inventario.

Único SECURITY DEFINER nuevo: `hooklight_read_authority(UUID,TEXT)`, una comprobación
booleana de usuario/membresía activa. No lee contenido tenant ni concede
membresías. Nombres de tablas calificados, `search_path=pg_catalog,public,pg_temp`,
EXECUTE revocado a PUBLIC. `hooklight_global_read_allowed` es invoker. Las tres
vistas B11 mantienen security_invoker=true. Los accesos globales no habilitan
participantes, drafts, artefactos, recipients, deliveries, eventos o guards.

Tras resolver Campaign/Email/Revision, el cursor cambia a Organization derivada
sólo para ese recurso y consume B07/B11 con RLS tenant existente; no modifica el
token ni la organización activa de sesión. Funciones del backend son el límite
confiable que coloca el actor validado; no se exponen credenciales/SQL al cliente.

El proceso conserva el bootstrap de conexión preexistente; la identidad efectiva
de las nuevas consultas de contenido/inventario es el rol restringido. La conexión
administrativa se usa únicamente para migración y verificación fuera del API,
no para producir las lecturas globales.

## Legacy, performance y compatibilidad

Los dos drafts sin Organization permanecen sin atribución y fuera de la jerarquía
canónica. No se reasignan ni se borran; tampoco se cambia clasificación B02,
revisiones, aprobación, guards, monitoring, deliveries/events o PDFs históricos.

Una consulta compartida produce lista y total; sin loop por Organization/Campaign
ni métricas/revisiones documentales cargadas por cada fila de inventario.
Paginación limita lo devuelto, no evita el costo DB del count autorizado. Cinco
índices nuevos: nombres normalizados Campaign/Email, actividad, intake pending y
última review por revision. EXPLAIN sobre fixture acotado, sin benchmark masivo.
Detalle metrics mantiene el costo B11 por Campaign y no calcula métricas por cada
fila del inventario. No se acredita escalabilidad masiva.

APIs antiguas, UI y selector permanecen compatibles; los nuevos tokens globales
deben escoger Organization explícita antes de cualquier comando antiguo.
Rollback lógico: retirar router/lecturas nuevas y solicitud de token GLOBAL,
restaurar los cinco módulos anteriores de outputs/b12/hooklight-b12-runtime-backup.
Los backups coinciden por hash con el checkout inicial, incluidos sus cambios
previos. Conservar migración/índices,
evidencia y endpoints anteriores; sin down migration, restore DB o reset de guards.

Aceptación/evidencia concreta: apéndice IMPLEMENTACIÓN B12 de AUDITORIA_FINAL.md
y carpeta outputs/b12. Siguiente bloque: **B13 — Navegación común y contexto seguro**.
