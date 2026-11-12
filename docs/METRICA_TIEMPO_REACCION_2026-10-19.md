# Tiempo de reacción por campaña

Implementado e instalado en LOCAL el 19/10/2026. Fuente única: vista PostgreSQL `campaign_reaction_metrics`, creada por `project/sql/schema/059_create_campaign_reaction_metrics.sql`. No se alteran eventos, destinatarios, entregas ni informes históricos.

## Cálculo

- Solo `participants.recipient_type = 'individual'`, con organización coincidente con la campaña. Se excluyen casillas compartidas, usuarios nulos y relaciones inconsistentes entre organizaciones.
- Se toma el menor `event_time` de cada tipo (`sent`, `open`, `click`) por campaña y destinatario, incluso si hubo varias entregas. Las filas sin timestamp no acreditan un primer evento.
- Apertura efectiva: la menor entre primera apertura registrada y primer clic. Un clic sin apertura anterior acredita apertura inferida en ese mismo instante: intervalo **0 segundos**. Esto también cubre píxeles registrados después del clic. No demuestra una lectura previa independiente.
- Mediana: `percentile_cont(0.5)` de los segundos entre apertura efectiva y primer clic. Para muestras pares interpola los dos valores centrales. No se utiliza el promedio.
- Primera hora: porcentaje de todos los clickers individuales cuyo primer clic está entre su primer `sent` y 60 minutos después, ambos extremos incluidos. No se usa el total de destinatarios ni el de eventos como denominador.
- Con menos de **5 clickers individuales con timestamp**, ambos valores son `NULL`, estado `insufficient_sample` / «Muestra insuficiente».
- Si se alcanza el mínimo pero algún clicker no tiene `sent` anterior o simultáneo, el porcentaje es `NULL`, estado `insufficient_timestamps`. Se evita contabilizar evidencia desconocida como una reacción tardía o cambiar silenciosamente el denominador. La mediana conserva su cálculo independiente.

## Contrato de lectura

La vista devuelve una fila por campaña, incluso si no tiene eventos. No expone nombres, direcciones, identificadores de destinatarios ni timestamps individuales. Las agrupaciones por destinatario son CTE internas de la consulta, sin vista auxiliar pública ni almacenamiento individual nuevo.

| Campo | Contenido |
| --- | --- |
| `organization_id`, `campaign_id` | Alcance de la campaña |
| `individual_clickers` | Tamaño de muestra deduplicado |
| `inferred_open_clickers` | Clickers sin apertura registrada anterior |
| `clickers_with_valid_send` | Clickers con timestamp de envío válido |
| `minimum_clickers` | 5 |
| `median_open_to_click_seconds` | Mediana en segundos, o nulo |
| `first_hour_click_percent` | Porcentaje 0–100, o nulo |
| `median_status`, `first_hour_status` | `available`, `insufficient_sample` o `insufficient_timestamps` según corresponda |

La vista ejecuta con `security_invoker=true` y mantiene los permisos/RLS existentes. Se otorga SELECT a `hooklight_rls_runtime`; no se agrega bypass ni autoridad de escritura.

`campaign_metrics.load_metrics()` incorpora el resultado en **`metrics.reaction_time`**, disponible en monitoring y detalles canónicos con `metrics=true`. Incluye `scope=campaign` y `event_scope=all_recorded_events`: el agregado abarca todos los eventos registrados de la campaña y no se recorta por los filtros de correo/revisión ni por la ventana de las otras tasas B11.

El PDF agrega «Tiempo de reacción» con ambos indicadores, tamaño de muestra y metodología. Grafana agrega el panel tabla **«Tiempo de reacción por campaña»**, una fila por campaña: usa la misma vista, conserva nulos como N/D y muestra el estado en texto. El panel usa el selector Campaña; su descripción aclara que el rango temporal y los filtros de país/navegador/departamento no recortan estos agregados completos. No se promedian ni suman medianas entre campañas. No se agregó desglose por área.

Una vista ordinaria ejecuta el cálculo al consultarla; la lógica SQL queda centralizada, sin duplicarla en Python, PDF o Grafana y sin requerir un job de actualización.

## Validación LOCAL

- 74 casos distintos cubiertos: 61 pruebas de API/PDF/métricas en el entorno local y 13 pruebas SQL adicionales en una base PostgreSQL descartable. La suite aislada ejecutó 17 pruebas en total, incluyendo 4 comprobaciones de API/PDF repetidas; todas pasaron. Los casos PostgreSQL se omiten en la ejecución de unitarias sin habilitación explícita.
- Casos: sin eventos; aperturas sin clic; clic sin apertura; apertura posterior al clic; 0/1/4/5 clickers; varios eventos fuera de orden; mediana par; valor atípico; minuto 60 exacto; más de 60 minutos; envío ausente/invertido; casillas compartidas; usuario nulo; organización inconsistente; RLS con/sin contexto; zona horaria; ausencia de datos personales en la proyección.
- La migración se ejecutó dos veces en la base descartable para verificar idempotencia. Esa base se eliminó al finalizar.
- En el runtime instalado: paridad SQL/API HTTP en 15 campañas con organización autorizada y paridad con los datos de 5 informes finales. Las 15 campañas actuales tienen muestra insuficiente: ambos valores nulos. Dos registros históricos sin organización no forman parte del recurso canónico autorizado.
- Panel aprovisionado verificado mediante API Grafana y consulta real por su datasource: 15 filas, sin errores. No se evalúa la mediana de una campaña real con muestra suficiente porque los datos actuales no la tienen; ese caso se comprobó con fixtures SQL sintéticos.
- Dos PDFs sintéticos (valores disponibles / muestra insuficiente), ambos de dos páginas, renderizados e inspeccionados visualmente. No se sobrescribieron PDFs históricos.
- Durante la instalación, cantidades y hashes de las **84 tablas** existentes se conservaron; solo se agregó la entrada de la migración. Tras reiniciar la API, 83 tablas conservaron sus hashes y solo cambió `simulation_workbook_sync`, por su sondeo periódico independiente.
- API `/health/ready`: ready. Modo `local_live_test` y worker `false` conservados. No se enviaron correos ni se activaron workflows. Sin despliegue externo, stage, commit o push.
- Índice Git SHA-256 anterior y posterior: `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`.

Pruebas: `project/hooklight-ai/api/tests/test_reaction_metrics.py` (SQL con `HOOKLIGHT_REACTION_TEST_POSTGRES=1`, usando base descartable). Instalador acotado: `project/hooklight-ai/scripts/install_reaction_metrics_local.py`; verificadores: `verify_reaction_metrics_runtime.py` y `verify_reaction_metrics_grafana.py`. El migrador LOCAL habitual también descubre automáticamente la nueva migración 059.

Evidencia agregada sin datos personales: `outputs/reaction-time/runtime-verification.json`, `grafana-verification.json` y muestras PDF/PNG. Fuentes previas del checkout: `outputs/reaction-time/backups/`. Respaldo de instalación en el contenedor: `/tmp/hooklight-reaction-backup-20261019T172626676237Z`.
