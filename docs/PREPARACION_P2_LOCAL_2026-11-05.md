**Actualización: instalación completada.** Ver [resultado](INSTALACION_P2_LOCAL_2026-11-05.md). Se conserva a continuación la preparación previa.

# P2 entitlements + addenda · preparación LOCAL

**Estado: muestra lista; instalación en 8010 pendiente de confirmación.** El usuario pidió revisar primero.

Muestra: <http://127.0.0.1:18922/review/>. Evidencia: `prototypes/entitlements-install-20261105/README.md`.

La revisión conserva la instalación vigente `hooklight-local-configuration:20261105`, incluyendo Visual Hub, login, navegación, catálogo, usuarios, datos y Configuración. Imagen preparada: `hooklight-local-entitlements:20261105-reviewed`; no se activó.

La copia de las 19 organizaciones recibe automáticamente **17 Pro y 2 Clientes** según su registro existente de partners, con **19 eventos** de asignación automática en Auditoría. No se transforman operadores en personas Plus. Las personas explícitamente suscritas sin plan recibirían Plus; se verificó ese caso con datos ficticios. Los planes pueden cambiarse después desde Suscriptores; repetir la migración no deshace esos cambios.

Validación: 34 pruebas HTTP/PostgreSQL, 8 de migración y 28 de navegación/sesión aprobadas; 169 IDs/atributos y 289 rutas existentes conservados; 32 capturas de revisión en claro/oscuro y escritorio/móvil. Se verificó además login, cuenta, práctica, cuota y logout en las páginas existentes de Verify/Academy con su bloque de acceso por plan, sin crear otras pantallas; sus IDs permanecen iguales. Los seis archivos web revisados están preparados y todavía no se aplicaron a `project/web`.

Los cambios están aplicados únicamente en QA. No se ejecutó P2 ni la addenda en la base habitual. Las migraciones preparadas son `068_create_subscription_entitlements.sql` y `072_default_subscription_plan_migration.sql`, con el asignador transaccional `entitlements_migration.py`.
