# Configuración instalada y verificada en LOCAL

Instalación autorizada y completada el **05/11/2026**. Resultado final: **PASS**.

- App habitual: <http://127.0.0.1:8010/operator/#/administration/configuration>.
- Muestra interactiva aislada: <http://127.0.0.1:18917/revision/open>.
- Galería: <http://127.0.0.1:18917/revision/>. Incluye **16 capturas del servicio instalado** y **20 de la muestra**, en claro/oscuro, escritorio y móvil.
- Imagen persistente: `hooklight-local-configuration:20261105`.

## Integración sobre la versión instalada más reciente

Se extrajeron los 299 archivos efectivos de `hooklight-local-visual-hub:20261104`, que incorporaba ocho cambios posteriores al candidato original. Se fusionó el delta de Configuración conservando el Hub, login, navegación, Auditoría, Notificaciones y centrado de Organizaciones instalados el 4/11. El único conflicto del runtime fue el orden/versiones de assets del HTML; se mantuvieron los assets recientes y se sumaron los dos nuevos de Configuración.

La imagen final tiene **303 archivos**: conserva 272 archivos existentes idénticos, modifica 27 y agrega cuatro. Se construyó desde una etiqueta local fijada al ID de la imagen efectiva, sin descargar dependencias. La prueba QA utilizó la imagen exacta construida, sin un bind que sustituyera su código. Los entrypoints de revisión y las rutas `/revision/*` no están en el servicio instalado; sus URLs devuelven 404 en 8010.

La integración del checkout conservó diferencias previas en `main.py` y `search_provider.py` mediante fusión de tres vías. Se comprobaron las versiones HTTP de los assets nuevos y sus hashes. Se corrigió el selector del botón Salir al completar el cambio de contraseña y se verificó su funcionamiento completo desde el navegador.

Solo se recreó la app habitual. Los **25 servicios ajenos a la app y a esta muestra** conservaron ID, imagen y fecha de inicio. La muestra QA propia se recreó intencionalmente y se agregó un Mailpit QA interno. Se mantuvieron exactamente el entorno y los montajes de la app habitual. Los tres perfiles persistentes recibieron únicamente la imagen nueva. Se preservaron 53 archivos protegidos de Grafana, workflows, Compose y scripts de arranque; el índice Git quedó igual. No hubo stage, commit ni push.

## Contraseña, toggles y transporte

La sección exige `platform_admin` humano con autoridad vigente. La edición persiste en PostgreSQL y los consumidores usan el valor efectivo sin editar código, variables del proceso ni `.ps1` desde la UI.

En el **puerto 8010** se probó el cambio de contraseña mediante el formulario completo. Cerró su sesión, devolvió 401 a una segunda sesión emitida antes del cambio, rechazó la clave anterior y permitió login con la nueva. Se usó una sola identidad temporal identificada como «Verificación temporal de Configuración». Después se retiró del listado operativo, se desactivaron su identidad y membresía, se eliminó su hash y se comprobó que su token nuevo también fuese rechazado. Su historial permanece atribuido a la prueba y el retiro se auditó como una operación técnica. **Las cuentas y hashes de contraseñas originales se conservaron.**

También en el navegador instalado se guardaron y verificaron ambos sentidos de Groq/Ninguno, IA de refuerzo y notificaciones administrativas. Se restauraron los valores efectivos originales: **Mailpit, Groq, refuerzo apagado, notificaciones administrativas activadas**, con las reglas iniciales y la lista de destinatarios existente. La tabla nueva quedó en versión 7 por los seis cambios de prueba confirmados; guardar los valores originales no reprogramó campañas.

**Mailpit:** una captura SMTP mediante el endpoint real se verificó en un buzón QA independiente. Además, el servicio instalado abrió y comprobó su Mailpit habitual mediante SMTP NOOP, sin enviar un mensaje a ese buzón.

**Mailgun:** en la app instalada se abrió la confirmación y se intentó activar con la frase exacta; el servidor devolvió el bloqueo esperado por requisitos de infraestructura pendientes y el modo continuó en Mailpit. El camino positivo, incluido el cambio de la configuración efectiva de ejecución a Mailgun y el retorno a Mailpit, se verificó sobre la imagen exacta en QA con requisitos sintéticos y sin acceso a proveedores. **No se presenta como validación de entrega Mailgun real ni de DNS y no hubo envíos externos.** El dominio mostrado es `mg.hooklight.org`; las credenciales, el tracking y los webhooks siguen siendo configuración del servidor.

## PostgreSQL y recuperación

La migración `project/sql/schema/071_create_platform_configuration.sql` se aplicó transaccionalmente. La base pasa de **109 a 110 tablas**. Se agrega `platform_configuration`, la duración de resultados por campaña y los validadores para la política guardada en cada agenda. La unicidad diaria fija se reemplaza por admisión serializada por frecuencia; siguen presentes las identidades únicas de artefacto, secuencia e instante y las demás barreras de aprobación y ejecución.

Los conteos y hashes se tomaron en transacciones `REPEATABLE READ READ ONLY`. Se normalizaron únicamente `checked_at`/`synced_at`, `last_login_at` de usuarios y la columna nueva de duración al comparar campañas con la versión anterior. Al excluir la identidad temporal y sus dos registros vinculados de la prueba, **todos los registros de negocio originales coinciden**. Permanecen las **19 organizaciones y 17 campañas**, con 72 horas en las campañas anteriores. La lista blanca y sus eventos quedaron iguales. Los hashes de credenciales y las marcas de cambio de contraseña de los usuarios originales forman parte de esta comparación y coinciden.

Las **37.423 filas originales de Auditoría** se comprobaron por conteo y hash y permanecen íntegras. Se admitieron únicamente los nuevos registros de usuarios/membresías/retiro de la prueba, configuración y la sincronización habitual de la planilla. Se registró por separado el actor de prueba y no se atribuyeron esas operaciones a Martina o Giani.

La repetición de la migración en QA conservó los valores, la versión y la auditoría sin duplicación. Para recuperación se guardaron las tres definiciones originales de funciones, la restricción afectada, la imagen y los perfiles anteriores. **No se hizo un dump de filas:** la revisión automática rechazó esa copia por duplicar datos sensibles y se completó la alternativa de recuperación DDL limitada al cambio. No se restauraron ni reemplazaron datos de la base habitual.

## Pruebas y evidencia

- **55 comprobaciones HTTP/PostgreSQL** y **12 SQL** sobre la imagen final en QA, incluyendo 40 planes con distintas semillas, roles, persistencia, concurrencia, rollback de Auditoría, contraseña y revocación, frecuencia, ventanas de resultados y lista blanca.
- **24/24 tests de navegación** con el comportamiento actual del Hub, repetidos sobre el checkout integrado.
- **8 comprobaciones de navegador QA** para toggles y contraseña/restauración; **10 sobre el navegador instalado**, con contraseña nueva, revocación, toggles y rechazo Mailgun.
- **36 capturas** y comprobación de desbordamiento horizontal y errores JavaScript. En la app instalada no hubo respuestas 5xx. La muestra tiene readiness 503 por su aislamiento deliberado y se registra por separado.
- Compilación sintáctica de los **114 módulos Python** del checkout integrado. No se ejecutó la suite Python completa de la aplicación.

Evidencia privada ignorada por Git en `outputs/configuration-install-local-20261105/`: `installation-result.json`, `prepared.json`, `switch-result.json`, `ui-checks.json`, `password-toggles-ui.json`, `qa-evidence/`, `postgres-*.json`, `recovery-sha256.json`, `rollback.sql`, `capturas/`, `review/capturas/`, `galeria.html`, fuentes efectivas previas y merge del checkout. Los archivos `.private.json` contienen configuración o sesiones de verificación y no deben publicarse. La identidad temporal y sus credenciales de la prueba ya fueron revocadas.
