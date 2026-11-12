# Eliminación definitiva con auditoría autocontenida · candidato 10/11/2026

**CANDIDATE_VERIFIED_NOT_INSTALLED. Sin instalar: pendiente del OK del usuario.**

Muestra: <http://127.0.0.1:18937/review/>. API y PostgreSQL separados del LOCAL habitual. La base fue respaldada después del seed y de la instalación de contadores. No se recreó ni modificó el contenedor LOCAL, ni se ejecutó esta migración en su base. No se enviaron correos externos. El candidato parte de la imagen instalada `hooklight-local-organization-counts:20261110-reviewed`, no del checkout divergente.

## Comportamiento

En el detalle de una organización, Más acciones ofrece **Eliminar definitivamente** solo a `platform_admin` humano; **Archivar** permanece separado. La casilla muestra literalmente «Esto borra todos los datos de la organización. El rastro de auditoría se conserva.». Se requieren dos segundos de presión continua con puntero o Espacio/Enter. Soltar, salir del botón, cambiar de ventana/documento o cerrar cancela la presión; un clic o Enter breve no elimina. La API exige un comprobante firmado vinculado al actor y al objetivo, con espera mínima y vencimiento de cinco minutos, y un booleano estricto de consecuencias. El servidor no puede certificar un gesto físico: comprueba el tiempo mínimo; la continuidad del gesto se controla en la interfaz.

PostgreSQL vuelve a verificar la autoridad vigente, bloquea la organización y sus campañas, elimina en una transacción y escribe `organization_permanently_deleted` al final, con hora real y snapshot. Si falla cualquier FK o trigger, también se revierte ese registro. Se devuelve un contexto global válido para que eliminar el ámbito seleccionado no cierre la sesión. Se protege la organización interna `5241b34f-8cf7-5b66-8066-86ea741e0280`, el último administrador y el último ámbito de administración del actor. No cambian IDs, roles ni rutas existentes; se añaden dos rutas de preparación/eliminación.

## Esquema y evidencia

La migración propuesta es **074**, entregada en `prototypes/organization-deletion-20261110/migration.sql`, con inversa en `rollback.sql`. No se incorporó al flujo de migraciones instaladas. Se ejecuta después del seed, dentro de una transacción y con bloqueo asesor. No deshabilita triggers ni usa `session_replication_role`.

- `security_audit_logs.organization_id` y `partner_audit_logs.partner_organization_id` pasan a nullable con FK `ON DELETE SET NULL`. Se añaden `organization_id_snapshot UUID` sin FK, `organization_name_snapshot TEXT` y referencia viva nullable `organization_live_id`. El backfill usa la organización existente; filas históricas sin organización atribuible conservan NULL, sin inventar nombres.
- En las demás tablas de evidencia, el `organization_id` original sigue como identidad histórica sin FK, con sus PK, versiones, hashes y documentos originales intactos. Se añaden los mismos snapshots y una referencia viva nullable con `SET NULL`. Esto evita convertir en NULL una identidad que forma parte de una PK o de un documento firmado.
- Las FK desde evidencia a campañas, participantes u otros padres operativos se trasladan a columnas espejo nullable `_live_*`, manteniendo el nombre de la constraint. Un trigger copia los IDs originales en cada alta y cambio legítimo; las FK siguen comprobando su existencia y ámbito. Al borrar los padres se anulan solamente los espejos, conservando los valores originales como evidencia. Las FK entre evidencias retenidas continúan vigentes.
- Las FK entre tablas operativas pasan a CASCADE. El inventario exacto es `schema-decisions.json`: **83 FK cambiadas**, con definición original y final; 49 tablas en el grafo operativo y 43 clasificadas como evidencia, incluidos catálogos globales que no se borran.
- Se incorporan dos testigos privados de transacción, sin permisos para el runtime: uno para el backfill, que termina vacío, y otro para el comando autorizado de borrado. Los guards operativos solo admiten DELETE dentro de ese comando y para la organización objetivo. Las excepciones a los guards de evidencia solo admiten la anulación de referencias vivas por integridad referencial; no habilitan editar contenido ni borrar filas. Se conservan las excepciones de retención que ya existían.
- La base instalada no tenía triggers de inmutabilidad en las dos auditorías originales. El candidato agrega guards de UPDATE/DELETE/TRUNCATE. Los guards por sentencia de `platform_operation_audit` y `entitlement_audit` se convierten en guard de fila para UPDATE/DELETE y mantienen guard por sentencia para TRUNCATE. La metadata histórica también queda protegida contra cambios directos.
- La auditoría transversal y la de entitlements reciben snapshots propios: ya no necesitan hacer JOIN a una organización o un suscriptor eliminado para identificarla. Los eventos internos de anulación de espejos no generan ruido adicional; se conservan los registros de borrado operativo y el resumen final.

## RLS

Se eligió **referencia viva para clientes y policy específica de lectura global administrativa**. `organization_id_snapshot` sirve para búsqueda e identificación histórica; nunca autoriza a un cliente a leer huérfanos. En evidencia indirecta se agrega una policy restrictiva que exige `organization_live_id = organización actual` o autoridad global administrativa vigente. Las dos auditorías originales ya quedan fuera de la igualdad tenant al anularse su FK viva. Se habilita y fuerza RLS también sobre la auditoría transversal y la de entitlements.

La ruta de Auditoría ahora consulta con `SET LOCAL ROLE hooklight_rls_runtime`, `NOBYPASSRLS`, `NOSUPERUSER`, y contexto autenticado. El comando de borrado es una función `SECURITY DEFINER` con search_path fijo, EXECUTE revocado a PUBLIC y validación explícita de actor, sesión humana y autoridad global; sigue el patrón de los comandos existentes. No se concede BYPASSRLS al runtime. La interfaz permite buscar el nombre/UUID histórico y muestra «Organización eliminada · auditoría conservada».

## Decisión de cada grupo solicitado

| Migración / tablas reales | Decisión |
|---|---|
| 033 `organization_classifications` | Operativa: CASCADE. `organization_classification_history`: evidencia autocontenida e inmutable. |
| 061 `organization_reviews` | Estado actual operativo: CASCADE. `organization_review_history`: evidencia autocontenida e inmutable. |
| 034 `campaign_creation_requests` | Recibo/cache operativo de creación: CASCADE; historial transversal preservado. |
| 044 `manual_organization_requests` | Recibo/cache operativo del comando manual: CASCADE. |
| 045 `institutional_requests`, `institutional_request_decisions`, `institutional_recipient_authorizations` | Solicitud firmada, decisiones y roster admitido: evidencia retenida con snapshot y referencias vivas SET NULL; se mantiene la inmutabilidad del payload y del historial. |
| 049 `brand_research_runs` | Operativa: CASCADE, porque el servicio actualiza estado/resultado del trabajo. `campaign_revision_reference_bindings`: evidencia inmutable retenida. Referencias y catálogo globales permanecen. |
| 053 `authorization_renewal_links` | Token/enlace operativo: CASCADE; autorización y decisiones firmadas permanecen en evidencia. |
| 031 `live_test_runs`, `live_test_send_guard`, webhooks pendientes | Ejecución/guard operativos: CASCADE. Auditoría histórica retenida. |
| 066 `campaign_operator_controls`, `campaign_recipient_controls` | Operativas: CASCADE. `campaign_detail_requests`: recibo de evidencia retenido. |
| 058 `retention_transactions`, colas/notificaciones operativas | Testigo/colas operativas: CASCADE; recibos de notificación y evidencia inmutable se conservan. |
| 047 `local_test_execution_runs`, `local_test_send_intents` | Ejecución e intents operativos: CASCADE; las activaciones y revisiones inmutables permanecen. |

También se resolvieron perfiles y solicitudes laterales de organización, sitios, vínculos partner, suscriptores, campañas, participantes, eventos y otras dependencias indirectas encontradas en PostgreSQL. Revisiones, artefactos, conjuntos de destinatarios, recibos de programación y selección se conservan en sus tablas originales como evidencia; no se consideran datos operativos descartables. Los borradores compatibles que sostienen esos documentos también se retienen para no romper su evidencia.

## Verificación ejecutada

- Respaldo custom de PostgreSQL restaurado de forma aislada. SHA-256: `d9ed6a0baa9911ca48d968e8f6d58ffa7e2901d54f13a2d34e7da37807094c6c`. Archivo privado: `outputs/organization-deletion-20261110/before.private.dump`.
- `verify_restore.py` + `verify_data.py`: ida y vuelta de la migración restituye columnas, 227 FK, 261 triggers originales, 52 funciones de trigger, RLS/permisos efectivos de lectura y contenido exacto de las **117 tablas**, comparado con una segunda restauración limpia del mismo respaldo.
- `verify_postgres.py`: borrado con rollback de las **29 organizaciones no internas**, incluidas archivadas, Papelera y grafos profundos. Para la muestra se compara cada payload original retenido; se agrega evidencia partner/revisión sintética dentro de la misma transacción para comprobar ambas familias. Rechaza UPDATE, DELETE y TRUNCATE; las tablas del otro cliente mantienen sus hashes. Prueba aislamiento entre clientes vivos, líneas huérfanas, contexto global falsificado y acceso a los testigos privados.
- `verify_api.py`: gestor, aprobador, analista y token técnico rechazados; comprobantes prematuros, falsificados o para otro objetivo, casilla inválida y organización protegida rechazados. Auditoría real por HTTP bajo RLS: PASS.
- `verify_ui.cjs`: sin botón para gestor; casilla obligatoria; clic, Enter breve y presión corta no borran; presión continua de teclado borra exactamente una vez en QA y conserva sesión. Historial real legible en claro/oscuro. `verify_visual_final.cjs`: cancelación, capturas finales, snapshot visible en móvil y ausencia de desborde horizontal. Diez capturas, sin errores JS/API en la prueba integral.
- Se confirmó un único borrado permanente desde el navegador, de **Almacenes Puente Andino, exclusivamente en QA**. El ejemplo de confirmación final usa Clínica Los Arrayanes del Sur, sin borrarla. LOCAL conserva ambas organizaciones, la misma imagen/contenedor/fecha de arranque y no tiene las columnas nuevas.
- La inversa rechaza ejecutarse después de un borrado confirmado, antes de tocar objetos. No se ejecutó la suite Python completa; son pruebas focalizadas contra PostgreSQL, API y navegador reales.

## Reversión y futura instalación

**Antes del primer borrado confirmado:** detener el candidato, ejecutar `rollback.sql` con `psql -v ON_ERROR_STOP=1`, y volver a la imagen anterior. La inversa se verificó sobre una copia restaurada, sin perder datos.

**Después de borrar:** no es posible reconstruir datos operativos eliminados mediante DDL. La inversa aborta deliberadamente. La recuperación exige conservar un respaldo posterior con toda la nueva auditoría, restaurar el respaldo previo en otra base aislada, verificarla y preparar el corte y la preservación de esa auditoría antes de sustituir la base. No se crean organizaciones ficticias para satisfacer FK ni se elimina evidencia para que la inversa pase.

Cuando el usuario autorice instalar: respaldar otra vez el estado vigente, repetir restauración y pruebas sobre esa versión, aplicar 074 después del seed y promover solo los nueve archivos del manifiesto sobre la imagen LOCAL verificada. No volver a correr el seed después de habilitar este esquema. La instalación y cualquier borrado de una organización LOCAL real quedan fuera de esta entrega.

## Artefactos

`prototypes/organization-deletion-20261110/`: `candidate/`, `baseline/`, `change.patch`, `migration.sql`, `rollback.sql`, `schema-decisions.json`, informes JSON, scripts y `capturas/`. `results.json` contiene el manifiesto SHA-256 y todos los resultados. El respaldo está en `outputs/organization-deletion-20261110/` y no se sirve por el gateway de revisión.
