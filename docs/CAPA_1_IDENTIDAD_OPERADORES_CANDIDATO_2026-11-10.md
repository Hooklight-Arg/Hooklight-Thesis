# Capa 1 · Identidad de operadores · Candidato del 10/11/2026

**CANDIDATE_VERIFIED_NOT_INSTALLED. Pendiente de aprobación para instalar.**

Revisión: <http://127.0.0.1:18941/review/>. La galería abre una sesión temporal exclusiva de QA y reúne las capturas y los resultados. El LOCAL habitual sigue en el puerto 8010.

## Base y preservación del LOCAL

El candidato parte de los **320 archivos efectivos extraídos del contenedor instalado**, imagen `hooklight-local-organization-deletion:20261110-reviewed`, post-migración 074. La extracción y el respaldo se hicieron antes de cambiar el candidato. La imagen, el ID, la fecha de arranque y los hashes de esos archivos del LOCAL se cotejan al cerrar el manifiesto.

Se conservaron el seed, el worker fix, el arreglo del contador y la 074, incluidos sus snapshots de auditoría, FK y protecciones de eliminación. No se ejecutaron scripts de arranque ni se volvió a ejecutar el seed. No se aplicó 075 al LOCAL, no se recreó su contenedor y no se enviaron correos.

Los cambios de aplicación están solo en `prototypes/platform-identity-20261110/candidate/`; `baseline/` conserva la extracción original. `manifest.json` enumera los 18 archivos diferentes y sus hashes. `change.patch` permite revisarlos. El checkout de la aplicación y el índice Git no se actualizaron para instalar el candidato.

## Modelo y transición

La migración nueva es `075_platform_operator_identity.sql`. Agrega:

- `app_users.platform_role`: los cuatro puestos de plataforma.
- `app_users.platform_operator_active`: revoca o suspende solo el acceso de plataforma; permite conservar accesos partner independientes.
- `app_users.operator_scope_restricted`: distingue alcance general de un operador restringido que perdió su último cliente.
- `operator_scopes(user_id, organization_id)`: lista de restricciones separada del puesto, con clave compuesta y sin permisos directos para el runtime.

Las altas nuevas tienen alcance general por defecto. El backfill conserva exactamente las empresas de las membresías activas de operadores no-admin, con restricción explícita. Si un usuario tiene puestos operativos activos contradictorios y no tiene autoridad admin, la migración aborta para exigir una decisión explícita.

**Ninguna membresía preexistente se borra ni se desactiva.** Esto incluye todas las membresías `platform_admin`, cotejadas contra la restauración original. Las membresías de operador quedan como información heredada; los puestos no-admin se resuelven desde el usuario. Los roles `member` y `partner_*` conservan su relación independiente con las organizaciones.

`hooklight_platform_role` centraliza la autoridad. Para un usuario activo con acceso de plataforma habilitado reconoce `platform_role='platform_admin'` **O** una membresía admin activa preexistente. Un estado de suspensión o revocación sigue bloqueando el acceso de plataforma, sin alterar la membresía histórica.

Esta compatibilidad impide representar honestamente una degradación del puesto de un admin heredado mientras su membresía siga activa. El candidato bloquea ese cambio con HTTP 409 y permite suspender el acceso mediante el estado separado. Bloquea también la degradación o suspensión del propio administrador y la revocación del último activo. El guard existe en HTTP y PostgreSQL y serializa las escrituras administrativas.

El bootstrap crea autoridad en el usuario, sin crear una membresía de empresa para otorgarla. La organización interna permanece como casa de auditoría.

## Visibilidad y seguridad

`hooklight_client_visible` es el criterio compartido de visibilidad: conserva la exclusión habitual de archivadas, eliminadas y purgadas y suma el UUID interno `5241b34f-8cf7-5b66-8066-86ea741e0280`. Lo usan el criterio Python compartido, los contadores/directorios, los selectores de Administración y las vistas 069 afectadas.

La opción explícita de consultar archivadas conserva su comportamiento, reutilizando el mismo criterio con su modalidad de inventario. La interna queda excluida también en esa modalidad. No se archivó, no se eliminó ni se cambió su clasificación. Puede seguir apareciendo como contexto histórico de auditoría; eliminar todo rastro no forma parte de esta capa.

El cotejo final dio **13 clientes actuales**, el mismo número en Inicio, el directorio y la vista 069; **29** en el inventario completo y **16** en papelera. La paginación de actuales conserva páginas de **10 + 3**. La diferencia con el contador anterior es la exclusión de la interna, no una reclasificación ni una eliminación.

Las **políticas RLS, ENABLE/FORCE RLS, el rol NOBYPASSRLS/NOSUPERUSER, las FK post-074, los índices y las funciones de inmutabilidad existentes se conservaron**. Se adaptan los helpers de autoridad y los guards que antes consultaban el puesto en membresías; no se otorga bypass ni se agregan políticas de acceso global. Las lecturas globales de inventario que ya tenía el admin conservan sus políticas existentes. Los datos de un cliente siguen consultándose con contexto de organización explícito y rol runtime. Las entradas explícitas a un cliente se auditan.

La excepción deliberada de permisos es `app_users`, una tabla de identidad sin RLS: el permiso de INSERT/UPDATE del runtime se expresa por las mismas columnas anteriores, excluyendo las tres nuevas de autoridad. Conserva sus permisos efectivos anteriores y no puede escribirse un puesto ni ampliar su alcance directamente. `authority-column-checks.json` lo verifica con una escritura real rechazada.

La revisión de preservación compara las 119 tablas originales antes de crear fixtures QA. En `app_users` normaliza los timestamps ordinarios de login/actualización; en la auditoría compara el prefijo original y permite solo anexos posteriores. Las columnas nuevas de la migración se cotejan por separado. Los hashes y las excepciones explícitas están en `preservation-checks.json`.

## Interfaz y acciones sensibles

Administración → Usuarios y roles muestra **Equipo Hooklight**, persona, puesto y alcance: Dueña, Gerente de campañas, Aprobador o Analista; “Todos los clientes” o clientes restringidos. Conserva los tokens, aurora y superficies del sistema visual instalado, en claro y oscuro.

Editar acceso permite poner o quitar restricciones. Cambiar acceso, suspender o revocar exige mantener presionado dos segundos, con mouse o teclado. La API exige además una confirmación firmada, ligada al actor, destino, versión y contenido del cambio, con espera mínima y vencimiento. La auditoría conserva actor y antes/después. Clicks breves y pulsaciones interrumpidas no confirman.

La galería contiene 14 capturas: equipo con general y restringido, restricción actual, quitar, poner, confirmación móvil, equipo móvil y auditoría; cada una en claro y oscuro. Las personas añadidas y las modificaciones visibles de las capturas son de la restauración QA.

## Respaldo y recuperación ensayada

Respaldo fresco de `hooklight_app`, obtenido con `pg_dump -Fc`:

- Archivo privado: `outputs/platform-identity-20261110/before.dump`.
- Tamaño: **4.507.094 bytes**.
- SHA-256: `38e6c0d1ea4c7ae86a4d2f7658f00c8a69329985cd2de9c8d4f75ff92f352829`.
- Esquema previo: `before.schema.sql`.

Se restauró con `pg_restore --exit-on-error` en dos bases dentro de `hooklight-identity-db`, en una red interna nueva: `identity_candidate` y `identity_reference`. Se cotejaron esquema, datos normalizados y prefijo de auditoría. Los roles requeridos por el respaldo se crearon en ese servidor aislado; se mantuvieron sus atributos sin bypass.

`rollback.sql` restaura las definiciones originales exactas post-074, los permisos de identidad y las vistas, y retira los objetos nuevos. Se ensayó 075 → rollback sobre la segunda restauración y se obtuvo el esquema original exacto, conservando la auditoría anexada. La reversa **aborta si hubo cambios posteriores de identidad o alcance**; ese bloqueo también se probó. Después de uso real hace falta un plan de recuperación que preserve esas operaciones, no una reversa ciega.

## Verificaciones ejecutadas

| Verificación | Resultado y evidencia |
|---|---|
| Login real HTTP y `/auth/me` de los cuatro roles con las mismas credenciales, antes y después | PASS · `login-before-checks.json`, `login-after-checks.json` |
| Login nuevo de admin con `platform_role=NULL`, por fallback heredado | PASS · `regression-checks.json` |
| Alta y login de los cuatro puestos sin membresía de empresa | PASS · `security-checks.json` |
| Roles member y los tres partner conservan login y permisos independientes | PASS · `regression-checks.json` |
| Resolución de identidad OIDC por los cuatro puestos de usuario | PASS · PostgreSQL; no se ejercitó el intercambio externo con el proveedor |
| Auto-degradación/suspensión y último admin | PASS · HTTP y guard PostgreSQL |
| Operador restringido, general y sesión emitida antes de reducir alcance | PASS · accesos permitidos/rechazados y revocación inmediata |
| Consulta de Y con runtime parado en X | PASS · cero filas, comprobado para los cuatro roles · `archive-rls-checks.json` |
| Rol sigue limitando Administración y contexto global | PASS · los tres no-admin reciben 403 |
| Confirmación ausente, prematura, alterada o desactualizada | PASS · `security-checks.json`, `action-checks.json` |
| Revocación confirmada conserva identidad e historial | PASS · `action-checks.json` |
| Protección de columnas nuevas frente al runtime | PASS · `authority-column-checks.json` |
| Auditoría inmutable y actor + antes/después | PASS · escritura prohibida y registros reales |
| Org interna fuera de directorios, selectores y entitlements; no seleccionable | PASS · conserva fila, clasificación y protección 074 |
| 074 con la nueva FK de scopes | PASS · eliminación dentro de transacción QA revertida; la restricción vacía no se vuelve general |
| Archivadas excluidas por defecto y disponibles mediante consulta explícita | PASS · 16 fixtures restaurados comprobados |
| Rutas, IDs y `ALLOWED_ROLES` | PASS · `main.py` y `models.py` idénticos; ruta de preparación aditiva |
| UI real, mantener presionado, temas y móvil | PASS · `ui-checks.json`, 14 capturas, sin errores JS/API ni desborde horizontal |

La batería es específica de esta capa, contra PostgreSQL, HTTP y navegador reales. **No se ejecutó la suite pytest completa**; la imagen instalada no incluye pytest. Los primeros ensayos detectaron y corrigieron la conexión inicial a QA, una selección de botón de pulsación y aserciones que no respetaban la forma o capitalización de las respuestas. Las ventanas de pruebas de login se separaron reiniciando únicamente la API QA cuando actuó su limitador de intentos; el límite no se relajó. Los resultados finales corresponden al candidato corregido.

Durante el cierre se observó un reinicio del mismo contenedor LOCAL a las **14:14:48 de Argentina**, con el mismo ID e imagen; este trabajo no lo recreó ni emitió un reinicio contra él. El PostgreSQL QA también apareció detenido, sin marca OOM, y se recuperó su contenedor conservando las restauraciones. No se atribuye una causa sin evidencia. Después se repitieron login y los contratos finales; los 320 archivos instalados se cotejaron de nuevo. `results.json` conserva las fechas de arranque observadas y distingue preservación de imagen/archivos de continuidad del proceso.

## Entrega y trabajo futuro

`prototypes/platform-identity-20261110/results.json` reúne los resultados; `manifest.json` fija archivos y SHA de 075/rollback. `reports/` reúne la evidencia publicable en la galería. Los dumps, credenciales sintéticas y sesiones detalladas permanecen en la carpeta privada de outputs y no se publican allí.

**Pendiente de OK para instalar.** Antes de una futura instalación se debe comparar nuevamente el runtime actual, tomar respaldo fresco y repetir la restauración y el login con esa base. Este candidato no autoriza instalar ni reemplazar el LOCAL.

**FUTURO, no implementado:** “cero rastro” de la organización interna, para que la auditoría de plataforma no requiera ninguna organización. Requiere un cambio específico de auditoría y esquema después de la defensa. Retirar la compatibilidad de membresía admin también requiere un corte explícito posterior.
