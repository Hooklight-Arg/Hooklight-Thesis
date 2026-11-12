# Consistencia y navegación del Panel Operador — 20/10/2026

Implementación LOCAL de presentación. No se modificaron endpoints, SQL, autorizaciones, lógica de envío ni contratos de datos. El checkout ya contenía cambios staged y sin stage; se conservaron y no se hizo commit ni push.

## Navegación y revisión

- Una sección **Revisión**, con filtros de Organizaciones / Campañas / Solicitudes y estado. Reúne lecturas existentes de pendientes, organizaciones sin clasificar y solicitudes, elimina duplicados por tipo e identidad y pagina la presentación. Las fuentes se leen completas antes de mostrar un total exacto; una lectura fallida no se presenta como una bandeja vacía.
- Los enlaces anteriores a Pendientes y Solicitudes redirigen a Revisión conservando el filtro pertinente. Inicio y el contador lateral enlazan a esa sección. La revisión de una organización abre directamente el formulario existente de clasificación, con motivo y versión.
- Administración permite elegir empresa, consultar Guard, abrir los controles de productos y gestionar los estados comerciales de clientes Partner. Conserva el catálogo de marcas como herramienta auxiliar.
- Pruebas de envío es un grupo desplegable: Destinatarios autorizados e Historial. La antigua ruta de landing abre Destinatarios autorizados. Ambas pantallas conservan una tarjeta legible de servicios y diagnóstico LOCAL.
- La creación visible de organizaciones y campañas está rotulada como prueba LOCAL.

## Indicador de modo

Barra fija por encima de todas las pantallas, incluido el acceso. Consulta `/health/ready` cada 30 segundos y al recuperar foco. Lee el JSON incluso si readiness devuelve 503: el estado de readiness no se confunde con el modo. Un error de lectura muestra modo sin confirmar, sin conservar un indicador de Mailpit potencialmente obsoleto.

- `local_live_test`: rojo, **ENVÍO REAL — Mailgun**.
- `local_safe`: gris oscuro, **Modo prueba — captura en Mailpit, no se envían correos reales**.
- No contiene controles ni cambia el modo.

## Administración: alcance del contrato existente

No existe un endpoint general para activar/desactivar cada producto por organización. Se muestran los controles reales disponibles, sin simular permisos:

- **Simulator:** gestión operativa de campañas; estado comercial del cliente en Partner.
- **Guard:** lectura de permiso y bloqueo, y acceso a su autorización operativa existente por organización.
- **Academy:** formación por organización; estado comercial del cliente en Partner.
- **Verify Plus:** el contrato actual identifica un visitante, no una empresa. El formulario conserva esa identidad, la referencia comercial y la confirmación requeridas por el endpoint existente.
- **Partner:** edición explícita de estados comerciales de los cuatro productos; acceso a su gestión existente de clientes, equipo y autorizaciones. Esos estados no se presentan como permisos operativos.

Por ello, la activación operativa uniforme de los cuatro productos por empresa no queda implementada: requiere una ampliación del contrato de backend, fuera de la restricción de este pedido.

## Métricas

Se incrusta el dashboard existente de Grafana, UID `dashboard`, usando el servicio LOCAL en el puerto 3000. No se crearon gráficos ni consultas nuevas. Se habilitó `GF_SECURITY_ALLOW_EMBEDDING` en `docker-compose.yml` y se recreó únicamente Grafana. La autenticación anónima permanece deshabilitada y su datasource mantiene `hooklight_app`.

El acceso desde Operador se limita a administración de plataforma: el dashboard existente no implementa el aislamiento por organización del panel. Grafana conserva su propia sesión; hay enlace para ingresar y botón para volver a cargar el iframe. La integración con una URL pública distinta requiere configurar esa ubicación al preparar un despliegue; no se desplegó nada fuera de LOCAL.

## Presentación

- Filas de recursos y tablas existentes comparten contadores, chips, separación y estados de foco. Se conservaron las columnas, filtros, selección y acciones de los directorios.
- El contador general se movió fuera del contenedor de paginación, para que también sea visible cuando hay una sola página.
- En autorizaciones: una línea esencial arriba; ayuda junto a Autorizar, Desactivar y Reactivar; historial con nombre/email si existe o **Operador**, sin UUID.
- Avatares con iniciales, incluso sin nombre o ante error de imagen.
- Un único empty-state específico por vista y filtros. Revisión no monta las dos bandejas anteriores.

## Evidencia

- `node --test project/hooklight-ai/api/tests/operator_navigation.test.cjs`: **14 pruebas pasadas**.
- `operator_consistency_ui.cjs`: **PASS en 1440, 390 y 320 px**, filtros, paginación, deduplicación, revisión de organización, Inicio, historial, microcopy, modo real/prueba/desconocido, roles, iframe y ausencia de overflow. API y datos ficticios aislados; cero escrituras de negocio reales.
- `organization_directory_ui.cjs`: **PASS en 1440 y 390 px**, incluidos selección, cambios sintéticos, filtros, estado, sticky y roles.
- `campaign_directory_ui.cjs`: **PASS en 1440 y 390 px**, incluidos grupos, selección, filtros, orden, exportación y respuestas tardías.
- `verify_operator_consistency_runtime.cjs`: **PASS**, los siete assets servidos por `127.0.0.1:8010` coinciden por SHA-256 con el checkout; login de Grafana responde 200 y permite iframe. Se verificó `HOOKLIGHT_DB=hooklight_app`, embedding habilitado y autenticación anónima deshabilitada.
- Modo observado al cierre: **local_live_test**. No se cambió el modo ni se enviaron correos.
- Capturas y resultados: `output/operator-consistency-qa/`.

Las comprobaciones visuales automatizadas usan datos ficticios. No equivalen a aceptación manual de Martina ni a una revisión autenticada de todos los paneles de Grafana con datos reales.
