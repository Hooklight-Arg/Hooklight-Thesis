# Panel Operador · Bloque A

Implementado en el código y cargado en el servicio LOCAL de `http://127.0.0.1:8010/operator/#/global`. Validación técnica realizada con PostgreSQL de solo lectura y navegador con datos sintéticos. La aceptación visual de Martina sigue pendiente. No se avanzó a B ni C.

Se respaldaron y cargaron únicamente los seis archivos de A en el contenedor existente y se reinició solo `hooklight-ai`. La verificación HTTP confirmó coincidencia exacta de HTML, JavaScript y CSS con el repositorio, y la lectura activa expone `include_requests`. Se conservaron `local_live_test`, el worker efectivamente deshabilitado y el índice Git. La imagen base no se reconstruyó: recrear el contenedor desde esa imagen anterior requiere volver a cargar A o construir una imagen con estos archivos. Evidencia: `outputs/operator-home-a/runtime-verification.json`; respaldo previo: `outputs/operator-home-a/runtime-before/`.

## Antigüedad resuelta sin cambios de base

Alcanza con ajustar la lectura existente `GET /v1/operator/resources/pending`. Devuelve `waiting_since` y `waiting_since_basis` usando evidencia ya persistida:

| Pendiente | Esperando desde |
| --- | --- |
| Solicitud recibida en una organización | `intake_submissions.created_at` |
| Solicitud de organización con corrección solicitada | `operator_reviewed_at` |
| Solicitud del formulario institucional | `institutional_requests.created_at` |
| Solicitud institucional con corrección solicitada | Fecha de su decisión de corrección |
| Contenido nuevo sin decisión | `campaign_email_revisions.captured_at` |
| Contenido con corrección solicitada | `campaign_revision_reviews.reviewed_at` de la última decisión |
| Campaña habilitada que requiere atención | `live_test_runs.armed_at` |
| Campaña reservada | `reserved_at` |
| Resultado incierto o aceptación sin confirmar | `completed_at` |

La fecha significa entrada al estado pendiente actual. Se mantiene qué estados integraban la cola; no se cambian transiciones del pipeline.

La lectura ordena por fecha UTC ascendente **antes de paginar**. Empates: tipo e identificador, siempre de manera estable. No se ordena una muestra previamente truncada por nombre. El cursor queda ligado al actor, contexto, filtros y versión del criterio de orden.

Inicio pide `include_requests=true`, que incorpora las solicitudes institucionales sin organización en esa misma consulta. Esa incorporación solo se habilita para un administrador humano en contexto GLOBAL, bajo las políticas existentes. Los demás consumidores conservan la unión original, sin necesitar la tabla de solicitudes institucionales. No hay nuevos endpoints de negocio.

Una fecha histórica ausente produce un error visible; no se reemplaza por la hora actual, una fecha aproximada ni una prioridad arbitraria. Las consultas de control LOCAL no encontraron fechas faltantes en solicitudes ni estados de atención. No había pendientes actuales para comparar, por lo que la lógica completa se verificó también con casos sintéticos SQL.

## Inicio

- Semáforo compacto junto al título: «Todo tranquilo» en verde discreto; una o más campañas en rojo, con cantidad y enlace al filtro de campañas en curso. Su descripción accesible conserva «ninguna campaña en curso».
- Una lista «Pendientes» que reúne solicitudes, contenido editorial y atención. El más antiguo queda destacado. Las páginas siguientes se incorporan a la misma lista sin repetir identidades. Se quitó la frase explicativa bajo el título.
- Cada fila muestra «Esperando desde» y permite revisar y decidir dentro de Inicio. El contenido muestra el nombre del correo y su versión.
- Antes de aprobar, pedir cambios o rechazar se muestran los datos o el contenido exacto. Se reutiliza el controlador existente de revisiones, incluida la previsualización aislada, hash, versión y clave de idempotencia.
- Los comandos de una organización usan un token autorizado por el endpoint de contexto existente, solo en memoria. La sesión GLOBAL visible se conserva y las respuestas tardías se cancelan o descartan al cambiar de contexto.
- Las campañas ya habilitadas, reservadas o inciertas permiten consultar su estado. No son candidatas a aprobar o activar nuevamente. Inicio no agrega autorizaciones, activaciones ni envíos a esos estados.
- Después de una decisión confirmada se refresca Inicio. Los cambios de estado y conflictos siguen siendo responsabilidad de los endpoints existentes.
- Vacío: «Estás al día ✓», sin botones de pendientes. Los accesos simples a secciones permanecen disponibles.
- Sin tarjetas de inventario, métricas ni buscador dentro de Inicio. Se conservan los buscadores del header y la navegación.
- Una sola acción «+ Nuevo» despliega «Organización» y «Campaña», reutilizando los formularios existentes. El menú requiere el entorno LOCAL explícito y los roles existentes; producción o entorno desconocido lo ocultan. Se cierra con Escape, clic fuera o al elegir una opción.
- Contenedor centrado con máximo de 1200 px y pendientes a todo su ancho. En escritorio, estado y acción se alinean con el título; en móvil, los controles se distribuyen sin desbordar. Este ajuste de maquetación se resolvió en A, sin adoptar todavía la paleta ni las fuentes de B.
- La línea inferior muestra únicamente «Actualizado <fecha, hora>». El estado de inclusión de campañas de ensayo y organizaciones archivadas está dentro del control superior de Filtros.

## Archivos de implementación

- `project/hooklight-ai/api/app/canonical_reads.py`: proyección de fechas, orden y unión opcional de solicitudes; nombre del correo en la lectura de versiones.
- `project/hooklight-ai/api/app/canonical_api.py`: parámetro opcional de la lectura existente.
- `project/hooklight-ai/api/app/static/operator-navigation.js`: Inicio, filas, acciones y actualización local de la vista.
- `project/hooklight-ai/api/app/static/operator.js`: token autorizado por organización para una operación, sin sustituir la sesión GLOBAL.
- `project/hooklight-ai/api/app/static/operator.css`: estilos limitados al Inicio; sin adoptar todavía el kit visual de B.
- `project/hooklight-ai/api/app/static/operator.html`: versiones de assets y texto de filtros.

No se cambiaron migraciones, tablas, políticas RLS, pipeline, endpoints de negocio ni Grafana. Se preservó el trabajo previo y el índice Git, sin stage, commit ni push.

## Validación y revisión manual

- 41 pruebas existentes de API y autorización aprobadas.
- `scripts/validate_operator_home_reads.py`: casos SQL sintéticos mediante CTEs y transacción de solo lectura, sin DDL ni INSERT. Verifica tipos mezclados, fecha de cada estado, correcciones, empates, paginación, filtros y fallo explícito si falta evidencia temporal.
- `api/tests/operator_post_manual_ui.cjs --home-only`: A en 1440 px y 390 px, con todos los endpoints interceptados. Verifica semáforo, cola, paginación, acciones de solicitudes y versiones, permisos, sesión GLOBAL, estados inciertos, vacío, entorno desconocido/producción, respuesta tardía y error por fecha ausente. Cero activaciones, generaciones, ejecuciones, envíos o tráfico externo.
- El mismo script sin `--home-only` conserva la regresión de búsqueda, jerarquía, contenido, historial, creación explícita, renombres y roles.

Capturas y resultados: `outputs/operator-home-a/acceptance/` y `outputs/operator-home-a/regression/`.

Los seis ajustes posteriores de Inicio se verificaron en 1920, 1440 y 390 px: chip compacto y alineado, nombre «Pendientes», frase eliminada, menú «+ Nuevo» con teclado/clic exterior, filtros y fecha separados, centrado y ancho completo de la lista. También pasó nuevamente la regresión de navegación y formularios en escritorio y móvil. Evidencia actualizada: `outputs/operator-home-a/layout-2/` y `outputs/operator-home-a/layout-2-regression/`.

Se cargaron únicamente `operator.html`, `operator-navigation.js` y `operator.css` en el servicio LOCAL, sin reiniciarlo. Las versiones de assets usan `20261015-home-a-layout-2`. La verificación HTTP confirmó coincidencia exacta con los archivos del repositorio: `outputs/operator-home-a/layout-2-runtime-verification.json`. El índice Git mantuvo su hash original.

Para revisar A visualmente, comparar las capturas `1440-cola-unificada.png`, `390-cola-unificada.png`, `*-al-dia.png` y `*-atencion-sin-reenvio.png`. Entrar como operador administrador en la URL LOCAL y recargar con Ctrl+F5. Revisar Inicio: orden por fecha, primer pendiente, filtros y revisión desplegada en la misma fila. Confirmar decisiones únicamente sobre datos sintéticos preparados para esa revisión. Las capturas sintéticas se generaron directamente con los archivos editados; la verificación HTTP posterior confirmó que el servicio LOCAL sirve esos mismos archivos.
