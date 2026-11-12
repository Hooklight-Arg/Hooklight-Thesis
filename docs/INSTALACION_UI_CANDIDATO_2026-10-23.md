# Candidato UI instalado en LOCAL — 23/10/2026

Se instaló `ui-candidate-20261023` tras la autorización explícita del usuario. Panel: http://127.0.0.1:8010/operator/.

## Alcance

- Se integraron los tres archivos del candidato: `operator-navigation.js`, `operator-metrics.js` y `operator-ui.css`, sin el cartel ni el bootstrap de sesión del prototipo.
- `operator.html` conserva su contenido y actualiza únicamente las tres referencias de caché a `20261023-approved`.
- Los cuatro assets coinciden por SHA-256 entre el checkout, la imagen preparada y lo servido por HTTP.
- Los archivos se actualizaron en el contenedor existente: no se reinició la API ni otro servicio.
- Se construyó sin red ni descargas la imagen LOCAL `hooklight-local-ui-candidate:20261023`, preservando los archivos actuales de la API y sustituyendo únicamente esos cuatro assets. Los perfiles instalados `mailpit`, `mailgun` y `active` apuntan a esa imagen y a su contexto de construcción, para conservar la UI en futuros arranques. Sus variables de entorno y otras opciones permanecen intactas. El contenedor actual conserva su imagen base y sirve los assets actualizados; la imagen nueva se utilizará cuando se recree.
- Grafana mantiene archivos, contenedor, configuración y fecha de inicio. No se realizaron acciones de producción ni cambios de workflows o datos de negocio. Correo: `local_safe` + `mailpit`; worker de entregas deshabilitado.

## Validación sobre el panel instalado

- Búsquedas incrementales en Actividad y Pendientes, y limpieza inmediata.
- Actividad con contenedor de 1200 px; Pendientes con icono y selector 15/25/50.
- Tooltip, títulos y tasas de Métricas; detalle del ranking y enlace de respaldo Grafana.
- Volver, Atrás y Adelante desde Organizaciones, Campañas, Pendientes, Actividad y Métricas, preservando filtros y página. También Actividad → solicitud → organización → Volver.
- Veinte capturas en claro/oscuro, escritorio y móviles de 390/320 px, sin desborde horizontal. Sin errores JavaScript ni escrituras de negocio durante la verificación.

Evidencia: `outputs/ui-candidate-install-20261023/installation.json`, `qa/installed-validation.json` y `capturas.html`. Respaldos originales: `before/`. Esos respaldos incluyen configuración privada y deben permanecer en LOCAL.
