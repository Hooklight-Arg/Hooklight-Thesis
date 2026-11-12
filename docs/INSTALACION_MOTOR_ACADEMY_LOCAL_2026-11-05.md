# Motor compartido + Academy · instalado en LOCAL

**Instalado y verificado el 05/11/2026 tras el OK del usuario.** Imagen `hooklight-local-analysis-academy:20261105-reviewed`, ID `sha256:52c6a0a1eda33cd1f4898829f18b66aa9944984c140cb6eb0f669ddafdb892a8`. Salud y readiness: 200. No se instaló en producción.

- [Guard instalado](http://127.0.0.1:8010/operator/#/products/guard/overview).
- [Verify instalado](http://127.0.0.1:8765/soluciones/verify.html).
- [Academy instalada](http://127.0.0.1:8765/soluciones/academy.html).
- [Galería: 12 capturas LOCAL y 14 de QA](http://127.0.0.1:18927/review/). Los accesos rápidos con datos ficticios corresponden únicamente a la muestra QA.

## Versión promovida

El código efectivo previo coincidía con la base revisada `hooklight-local-operator-order:20261105-reviewed`. Se construyó la imagen sin red ni descargas, con un overlay de 13 archivos. Sus **318 archivos efectivos** coinciden exactamente por SHA-256 con el candidato aprobado; las rutas, shortcuts y fixtures de revisión no forman parte de la imagen.

Antes de instalar se repitieron las **43 pruebas sobre esa imagen exacta**, sin un montaje que sustituyera `/app/app`. Pasaron las reglas, catálogo, IA/fallback, persistencia, cuota concurrente, gating y personalización. La imagen usó exclusivamente la red QA interna y su base ficticia. No se ejecutó la suite Python completa del repositorio.

Se promovieron los cinco archivos públicos revisados en `project/web`; sus respuestas HTTP en 8765 se compararon por hash. El checkout recibió las modificaciones de los 13 archivos mediante fusión de tres vías cuando era necesario. Dos diferencias correspondían a funcionalidades ya instaladas que faltaban en el checkout: se preservó P2 en Guard y se aplicó el tablero sobre el shell del checkout. Se conservaron las demás ediciones locales. El índice Git permanece igual, sin stage, commit ni push.

El perfil activo de arranque apunta a la imagen nueva y a su contexto offline fijado a la imagen anterior. Se conservaron entorno, secretos, montajes, puertos, comando, red y política de reinicio. Solo se recreó `hooklight-ai`; los otros **38 servicios** conservaron imagen y fecha de arranque durante instalación y verificación. Después se retiró únicamente `hooklight-analysis-image-qa`, el contenedor temporal creado en esta sesión para probar la imagen exacta. Los otros 37 servicios, la muestra funcional y sus bases se conservaron.

## PostgreSQL y auditoría

Se aplicó `project/sql/schema/073_analysis_academy.sql` dentro de una transacción con comprobaciones de preservación antes del commit. Se agregaron **seis columnas nullable y un índice**, sin crear tablas ni modificar restricciones, políticas o definiciones de columnas anteriores:

| Tabla | Columna nueva |
| --- | --- |
| `verify_consultations` | `analysis_details jsonb` |
| `verify_consultations` | `learning_subject_hash text` |
| `email_ai_analyses` | `analysis_details jsonb` |
| `personal_guard_analyses` | `analysis_details jsonb` |
| `academy_personal_progress` | `last_correct boolean` |
| `academy_organization_progress` | `last_correct boolean` |

Índice nuevo: `idx_verify_learning_subject` en `(learning_subject_hash, created_at)`. No se rellenó ni reinterpretó el historial anterior.

Las **117 tablas** conservan conteos y hashes de sus valores originales, comprobados también después de las pruebas instaladas mediante `REPEATABLE READ READ ONLY`. Se excluyen únicamente las seis columnas aditivas del cotejo con el esquema anterior y `checked_at`/`synced_at` del worker habitual de la planilla. No se exportaron filas ni datos de usuarios para hacer esta comparación.

El prefijo original de **50.398 filas de `platform_operation_audit`** permanece idéntico. Se agregó un solo evento propio, `analysis_academy_migration_applied`, con actor de sistema, motivo de aprobación, columnas y checksum de la migración. La clave de origen evita duplicarlo. Los otros eventos posteriores observados corresponden únicamente a la sincronización rutinaria del workbook; no se atribuyeron operaciones técnicas a Martina u otra persona.

## Comprobaciones instaladas

Se verificaron seis grupos HTTP/código sobre la app instalada: salud/readiness, rechazo anónimo/inválido, límites de `platform_admin`, cuota efectiva del suscriptor, diez ejercicios y ausencia de shortcuts QA. El motor instalado consultó el `brand_catalog` vigente con un mensaje sintético en memoria y dejó trazada la marca detectada; se anuló el refuerzo solo en ese proceso de prueba para impedir una llamada externa. No se guardó el mensaje ni se consumió cuota.

Se revisaron Guard, Verify y Academy en escritorio/móvil, claro/oscuro, con **12 capturas nuevas de los puertos habituales**. Se usaron sesiones breves de identidades ya existentes en LOCAL. No se crearon cuentas, no se cambiaron contraseñas y no se fabricó historial para llenar las pantallas. Guard muestra **Sin datos** donde no existen análisis; Academy ofrece una base preventiva cuando la identidad seleccionada todavía no tiene señales propias. La muestra QA conserva la demostración del recorrido personalizado y del agotamiento de cuota.

El navegador bloqueó peticiones externas y escrituras de negocio. Únicamente permitió el cambio de contexto `/v1/auth/organization`, que emite el token del contexto sin alterar datos. No hubo errores JavaScript, respuestas API fallidas ni desbordamiento horizontal.

Auth, `ALLOWED_ROLES`, `require_*`, las **311 rutas existentes** y los IDs anteriores permanecen conservados. Configuración sigue en versión 7: **Mailpit**, proveedor **Groq**, refuerzo de IA **apagado**, igual que antes. No se activaron proveedores ni se enviaron correos reales. No hubo llamadas reales a Groq durante instalación o validación.

## Recuperación y evidencia

Se conserva el contenedor anterior detenido como `hooklight-ai-before-analysis-20261105`. No iniciarlo junto al nuevo. Se guardaron el esquema previo —solo DDL—, los archivos previos del checkout/web, el perfil activo y la configuración del contenedor en `outputs/analysis-academy-install-local-20261105/`, ignorado por Git. Los archivos `.private.json`/`.private` contienen sesiones o configuración y no se publican en la galería. Las sesiones de verificación caducan a los 20 minutos.

La recuperación inicial consiste en volver a la imagen anterior y a los archivos públicos anteriores después de evaluar actividad posterior. Las columnas nuevas son aditivas y compatibles con la versión previa: no es necesario borrar historial, restaurar una base ni eliminar esas columnas automáticamente para volver a esa versión. No se generó un dump de filas ni se restauró la base.

Resultados principales en `prototypes/analysis-academy-20261105/`: `installation-result.json`, `installed-verification.json`, `installed-http-checks.json`, `installed-ui-checks.json` y `prepared-install.json`. Evidencia completa en `outputs/analysis-academy-install-local-20261105/`: `postgres-migration.json`, `postgres-after-verification.json`, `postgres-structure-after.json`, `verification.json` y `capturas/`. La documentación de preparación permanece en `docs/MOTOR_ANALISIS_ACADEMY_CANDIDATO_2026-11-05.md` como antecedente de QA.
