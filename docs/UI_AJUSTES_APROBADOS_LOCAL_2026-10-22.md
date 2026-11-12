# Ajustes aprobados del Operator — LOCAL

Estado: **aprobados e instalados en LOCAL el 22/10/2026**. Operator: `http://127.0.0.1:8010/operator/`. Grafana permanece activo como respaldo en 3000.

La aprobación corresponde a la galería `prototypes/ui-review-20261022`. Se integraron las transformaciones sobre los archivos actuales, conservando las mejoras concurrentes de Pendientes, búsqueda y campañas. No se reemplazó el frontend por la copia congelada del prototipo.

- Métricas: filtros principales en fila y secundarios en Más filtros; contexto corto con tooltip; comparación global plegable; tarjetas, embudo y tablas compactos; mapa centrado sobre los puntos, también con una sola sede. Grafana se actualiza con la organización elegida y aparece una sola vez. Período completo se presenta sin mostrar la fecha técnica de inicio. Cohortes y cálculos conservados.
- Actividad: sin Tipo de acción; Organización, Desde/Hasta y Buscador; Campaña visible únicamente con una organización de 2+ campañas. Se recorre todo el historial antes de filtrar y paginar. Filas compactas y referencias exactas a solicitudes, organizaciones, campañas y correos disponibles. Se conserva el texto de eventos sin detalle disponible.
- Organizaciones: filtro Ubicación plegable en cascada, sin columna Empleados. Orden por participantes/destinatarios cargados, incluyendo casillas, antes de paginar. Los valores antiguos `employees_asc/desc` también usan el roster. Las cantidades se consultan con RLS dentro de cada contexto autorizado y se restaura el contexto original.
- Apariencia: paleta clara solicitada, Salir en rojo #d23a2c, acento naranja y modo oscuro; encabezados e iconos coherentes; Inicio + Nuevo y botones de creación sin LOCAL.

Los ajustes de estilo se agruparon en `static/operator-ui.css` para preservar el trabajo concurrente en `operator.css`. Su ruta de lectura se agregó a `main.py`; `operator.html` carga el archivo y actualiza las versiones de los módulos modificados. La proyección de Actividad resuelve las solicitudes mediante su ID exacto y organización, bajo las políticas existentes, sin exponer payloads privados en las filas.

## Verificación

- 19 pruebas Node y 93 pruebas Python aprobadas. Seis pruebas SQL opcionales de métricas quedaron omitidas; no se modificaron las fórmulas.
- Lecturas reales: 19 organizaciones, historial de 84 eventos y seis referencias exactas de solicitudes; orden completo antes de paginar; aislamiento del directorio por organización; participantes inaccesibles en contexto global; restauración del contexto transaccional.
- UI instalada: escritorio 1440 px y móvil 390/320 px, claro y oscuro, sin errores JavaScript, escrituras de negocio ni desbordes horizontales. Se comprobaron filtros dependientes, búsqueda, navegación a detalle, colores calculados y zoom de sede única.
- Ocho archivos verificados por hash dentro del contenedor; los assets públicos también por HTTP. Se reinició solamente `hooklight-ai`. Entorno, montajes y configuración conservados: `local_safe`, `mailpit`, worker `false`. Grafana conserva su contenedor y sigue activo.

Evidencia y respaldos: `outputs/ui-refinements-approved-20261022/`, incluidos `sync.json`, `backend-validation.json`, `ui-validation.json`, capturas y copias previas del runtime.
