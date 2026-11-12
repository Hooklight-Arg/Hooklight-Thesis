# P2 + addenda instalado en LOCAL · 05/11/2026

El usuario aprobó la instalación después de revisar la muestra. **P2 está instalado**, con `hooklight-local-entitlements:20261105-reviewed`, imagen `sha256:d4341483ab5be5d6bde16f5eea9fabe404ec3305f43b1792bd73981f4cd5a84d`. Health y readiness responden 200. No se instaló en producción.

App: <http://127.0.0.1:8010/operator/#/administration/plans/subscribers>. Galería instalada: <http://127.0.0.1:18922/review/installed/>. Se usan las cuentas habituales; no se modificaron credenciales ni roles.

## Planes y Auditoría

Se aplicaron 068 + 072 y la addenda de forma transaccional: **17 empresas Pro y 2 partners Clientes**, los 19 IDs de organizaciones conservados y ninguna sin plan. No había personas explícitamente suscritas; no se infirieron suscripciones de operadores. Se insertaron exactamente 19 eventos `subscription_migration_auto_assigned`, con actor de sistema y motivo claro que explica cómo cambiar el plan después. El marcador de migración impide duplicaciones o deshacer ajustes posteriores.

La tabla `organization_entitlements` pasa de 2 a 19 filas como proyección del plan; los metadatos de las dos filas previas se conservaron. Los usuarios, membresías, campañas, planes Verify previos, catálogos, configuración e historial anteriores permanecen. Se compararon hashes de las 110 tablas previas dentro de la transacción y después del arranque. Las diferencias autorizadas son la proyección de entitlements y los eventos agregados a Auditoría. Se comprobó además que los **39.709 registros originales** de `platform_operation_audit` siguen idénticos y que las **21 filas del workbook** conservan todos sus campos salvo `checked_at`/`synced_at`, actualizados por el worker habitual. No se borró historia.

## Runtime y productos

Se partió de la versión efectiva `hooklight-local-configuration:20261105`, verificando sus 303 archivos. Se preservaron entorno, secreto de firma, montajes, red, puerto loopback, comando y política de reinicio. Los demás servicios no fueron recreados. El índice Git permanece igual. El perfil activo conserva su entorno y usa ahora la imagen revisada y su contexto de construcción preparado para futuros arranques.

Se comprobaron 169 IDs/atributos del panel y las 289 rutas existentes; P2 agrega 14 rutas. La navegación, login, modelos y Configuración se conservaron byte por byte. Los enlaces abren los productos existentes: Verify/Academy en sus páginas públicas originales, Guard en su extensión original de Gmail y estado del panel, Simulación en Campañas, Métricas en Métricas y Partners en el panel partner. No existe `/subscriber/`. El ZIP de Guard coincide exactamente con el original.

Las páginas públicas existentes reciben el bloque de sesión/cuenta por plan revisado. Sus 17/22 IDs, formularios y ejercicios se conservan. Se aplicaron los seis archivos revisados a `project/web`; no se copiaron los avisos ni datos QA. El login de proveedores externos no se probó; el login LOCAL y su cierre se verificaron en QA. La cuota y los permisos se resuelven en el backend.

## Validación y capturas

- 70 pruebas QA aprobadas: 34 HTTP/PostgreSQL, 8 de migración, 28 de navegación/sesión. Los archivos instalados coinciden por SHA-256 con el candidato que pasó esas pruebas.
- En LOCAL: acceso anónimo e inválido 401, usuario sin platform_admin 403, administrador vigente 200. Catálogo, Auditoría y Configuración responden correctamente.
- 24 capturas nuevas de la instalación, claro/oscuro y escritorio/móvil: Productos, Planes, Suscriptores, Auditoría, Verify y Academy. Sin errores JavaScript, respuestas API fallidas, escrituras de navegador ni desbordamiento horizontal. Se conservan además las 32 capturas de la muestra.
- `installed-verification.json`, `installed-ui-checks.json`, `installed-history-preservation.json` e `installation-result.json` contienen los resultados.

## Respaldo y recuperación

El respaldo original anterior a P2 está en `outputs/entitlements-install-20261105/install/database-before.dump` (3.297.688 bytes), SHA-256 `b0271ef5c6d96050ffd8c32b3aeb03f7b57d73309428bbff5a4a3c06090cd101`; se comprobó su listado con pg_restore. Contiene información privada y permanece ignorado por Git. Las copias de los archivos web y del perfil/entorno están en la misma carpeta y en las subcarpetas de intentos. El contenedor anterior se conserva detenido como `hooklight-ai-before-p2-20261105`; no arrancarlo junto al nuevo.

Un error de codificación al imprimir el primer informe activó la recuperación automática del contenedor. Una comprobación posterior detectó únicamente el orden distinto de los mismos montajes y también recuperó el anterior. Se corrigieron ambas comprobaciones; la instalación final pasó. La migración fue idempotente en los reintentos: se mantuvieron los mismos 19 suscriptores y 19 eventos, sin reasignaciones. No se restauró ni reemplazó la base durante los reintentos.

Para una eventual recuperación, detener la app y evaluar primero los cambios posteriores antes de restaurar datos. No restaurar automáticamente el dump sobre trabajo nuevo. No hubo commit, push, envíos ni llamadas a proveedores durante la validación.
