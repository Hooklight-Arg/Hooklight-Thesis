# Datos del sistema instalado en LOCAL

Instalación autorizada por el usuario y completada el **02/11/2026**. Aceptación final: **PASS**.

**App habitual:** <http://127.0.0.1:8010/operator/#/administration/data>. Imagen: `hooklight-local-system-data:20261102`.

La sección tiene una sola vista: «Preguntá a los datos (IA)» arriba y la misma tabla con entidad, nombre, estado, fechas, columnas y exportación debajo. La pregunta completa los filtros de esa tabla; después se puede refinar a mano o limpiar para empezar de cero. Se conserva «Ver consulta usada» con SQL y parámetros separados.

## Instalación acotada

Se verificaron nuevamente los **273 archivos efectivos** de la app instalada, basada en `hooklight-local-products-navigation:20261102`. Coincidían con la extracción revisada del Prompt 1. Se mantuvieron su navegación, selector de productos, seis accesos de Administración y los detalles existentes.

Solo se modificaron `main.py`, `static/operator.html` y `static/operator-products.js`. Se agregaron `system_data.py`, `static/operator-system-data.js` y `static/operator-system-data.css`. Los otros **270 archivos** permanecen idénticos por SHA-256; el runtime final contiene **276 archivos**. La imagen se construyó desde la imagen efectiva, sin red, sin actualizar dependencias y sin publicar el checkout completo.

La integración en el checkout conservó sus diferencias previas de HTML, versiones de assets y main.py. Se añadió `project/sql/schema/069_create_system_data_views.sql`; no se incorporaron los otros candidatos concurrentes.

En PostgreSQL se crearon las siete vistas de `hooklight_data`, el rol NOLOGIN `hooklight_system_data_reader` y el login dedicado `hooklight_system_data_runtime`. El propietario de migración es el administrador existente de la base, `hooklight`; el lector no es propietario de las vistas ni de las tablas. La conexión separada se guarda como configuración privada LOCAL. Las tres variantes persistentes existentes —activa, Mailpit y Mailgun— recibieron únicamente la nueva referencia de imagen y `HOOKLIGHT_SYSTEM_DATA_DATABASE_URL`. El perfil activo continúa usando **Mailpit**.

Se recreó únicamente `hooklight-ai`. Un primer control restauró automáticamente la imagen anterior y retiró las vistas y roles recién creados al detectar reinicios concurrentes de dos muestras QA ajenas (`hooklight-users-audit-preview` y `hooklight-catalog-candidate-api`). Se comprobó que los servicios principales y las filas de negocio seguían iguales; se repitió la instalación registrando los cambios de QA por separado. La aceptación final verifica estrictamente los diez servicios principales y no exige inmovilidad a las muestras que otros trabajos están usando.

## Seguridad comprobada en la app instalada

- Solo sesiones humanas `platform_admin`, con membresía vigente; rechazo para otros roles, tokens técnicos y solicitudes sin autenticación. La vista funciona en el contexto global de Administración.
- Groq devuelve un plan estructurado, validado localmente; el servidor construye el SELECT sobre una lista cerrada de entidades y columnas. No se ejecuta SQL libre recibido de la IA o del cliente.
- El lector solo pertenece a `hooklight_system_data_reader`, no tiene superusuario, creación de base/roles ni bypass de RLS, y solo tiene SELECT sobre las siete vistas. Se verificó el rechazo del acceso a las relaciones de `public`, la escritura de vistas y la creación de tablas.
- Las consultas usan transacciones `REPEATABLE READ READ ONLY`, límites de paginación y timeouts. Se comprobó `transaction_read_only=on` con el login real.
- Se excluyen correos, contraseñas, tokens, mensajes, documentos crudos de investigación y JSON privado de auditoría. Usuarios y destinatarios se muestran mediante identificadores.
- Groq recibe la pregunta y el catálogo permitido; no recibe filas de la base. Las respuestas y los totales se calculan a partir del resultado de PostgreSQL.
- CSV con las mismas columnas y filtros aplicados, protección frente a fórmulas y máximo de 5.000 filas, sin truncamiento silencioso.

El alcance de IA sigue siendo listados y cantidades de una entidad por nombre, estado y fecha de registro. Las relaciones nuevas y cálculos que no están en las vistas requieren reformular la pregunta. El límite de seis preguntas por usuario/minuto es por proceso del runtime LOCAL.

## Verificación final

- **66 tests aprobados sobre la instalación y la fuente integrada:** 45 de backend, API y PostgreSQL; 21 de navegación y regresiones del shell.
- **Groq real en el puerto 8010:** «Mostrame las campañas finalizadas» devolvió **5 registros**. La frase, los filtros, las filas y la consulta manual coincidieron. Se verificó el refinamiento manual posterior conservando la entidad, el estado y las columnas, y la acción Limpiar.
- Navegador por las siete entidades, selección de columnas, descarga CSV, regreso a Administración y recarga; cero errores JavaScript y cero escrituras de negocio. El único error de API del recorrido fue un 503 simulado del proveedor, identificado como tal para probar su presentación.
- **12 capturas de la app instalada**, en claro/oscuro, escritorio 1536×1100 y móvil 390×844. Sin desbordamiento horizontal de la página; la tabla móvil tiene desplazamiento propio. Se inspeccionaron visualmente capturas representativas de ambos temas.
- **PostgreSQL antes/después y después del navegador:** 102 tablas, 19 organizaciones y 17 campañas con los mismos conteos y huellas de filas. Se excluyen únicamente `checked_at` y `synced_at`, actualizados por el worker existente. No se insertaron fixtures ni se alteraron filas de negocio.
- Las vistas leen 19 organizaciones, 17 campañas, 16 destinatarios, 114 marcas, 8 referencias, 10 usuarios y 84 eventos ya existentes.
- Los diez servicios principales conservaron identificadores, imágenes y fechas de inicio. Se conservaron los 44 archivos protegidos de Grafana, workflows, Compose raíz y configuración de producción. Grafana confirma base `ok`; la app responde `ready`, entorno `local`, transporte `mailpit`.
- Se creó un respaldo PostgreSQL custom y se verificó su catálogo con `pg_restore --list`. No se restauraron datos durante la instalación.
- El índice Git permaneció idéntico. No hubo stage, commit, push, despliegue de producción ni envíos de correo.

## Evidencia y recuperación

Directorio privado ignorado por Git: `outputs/system-data-install-local-20261102/`.

- `installation-result.json`: aceptación final PASS, URL, imagen y preservación.
- `prepared.json`, `installed-before/`, `installed-after-sha256.json`: base efectiva y hashes finales.
- `source-before/`, `source-merged/`: integración que conserva diferencias del checkout.
- `postgres-before.json`, `postgres-after.json`, `postgres-after-ui.json`: huellas de datos.
- `postgres-reader-verification.json`, `reader-preflight.json`: rol, permisos, solo lectura y conteos.
- `tests-backend-installed.txt`, `tests-navigation-installed.txt`, `ui-checks.json`, `groq-live-check.json`, `capturas/`: pruebas y capturas del puerto habitual.
- `hooklight_app_before.dump`, `backup-sha256.json`: respaldo y catálogo verificado.
- `before-compose.*.private.json`, `reader.private.json`, `container-before.private.json`: configuración privada para recuperación. Contienen secretos; no deben publicarse.
- `attempt1-concurrent-service-changes.json`: reinicios de QA detectados en el primer intento, que se recuperó automáticamente.

El candidato y su muestra del puerto 8894 se conservan como referencia de revisión. Su estado histórico `PENDING_USER_OK` en archivos de aceptación anteriores no describe la instalación final. Este documento y `installation-result.json` son la evidencia final.
