# Métricas propias del operador — revisión LOCAL

Estado: implementado en LOCAL para revisión manual. **Grafana permanece encendido y sin modificaciones por este trabajo.** La retirada de Grafana no está autorizada ni realizada.

## Pantalla y acceso

- Vista: `http://127.0.0.1:8010/operator/#/metrics`, dentro de la sesión existente del operador. También se usa en el monitoreo de una organización.
- Embudo con tres tramos trapezoidales que se afinan: Enviados → Abrieron → Clickearon. Cantidad y porcentaje sobre enviados en cada tramo; apertura y clic permanecen al costado. La forma es esquemática, no una escala de área.
- Efectividad C/A, ranking de campañas, evolución cronológica por campaña y tabla con nombres completos, estado y calidad.
- Comparación global por organización y referencia contextual del 33,1% ya usada en el informe.
- Filtros autorizados antes de contar. Facetas con dos o más opciones reales; no se cuenta “Todos”. Los rangos disponibles son últimos 90 días, período completo y personalizado. El restablecimiento permite salir de una selección que quedó sin opciones.
- Ranking y evolución solamente con dos o más campañas; filtro/resultados por sede solamente con dos o más sedes. El mapa sigue visible con una sede.
- Detalle técnico y segmentos empiezan colapsados. País/navegador usan la normalización existente de `event_facts`. Área es `participants.area`, no el departamento geográfico.
- Claro/oscuro con tokens Hooklight; Chart.js 4.5.1 y Leaflet 1.9.4 servidos localmente, licencias incluidas. Sin React.
- Leaflet + tiles OSM HTTPS, atribución visible, sin API key ni geocodificación. Puntos con coordenadas y precisión existentes; sedes sin ubicar separadas. Radio según raíz de destinatarios con envío; no se inventan ubicaciones. El ciclo de vida cancela animación/cierra popup antes de retirar el mapa.

## Cálculo y autorización

`operator_metrics.py` usa `canonical_reads.read_cursor()` (READ ONLY, REPEATABLE READ, `hooklight_rls_runtime`, autoridad revalidada). La vista global requiere administrador humano y admite organizaciones por inventario autorizado; recorre sus datos dentro del contexto RLS de cada organización. No se agregaron policies, roles ni permisos globales sobre participantes/eventos.

`metric_cohort.py` parametriza la plantilla canónica de `project/grafana/queries/cohort.sql`. La copia empaquetada en `api/app/metric_queries/cohort.sql` es idéntica byte por byte; una prueba exige esa igualdad porque el contexto Docker de la API no incluye `project/grafana`. Si se cambia la fuente de Grafana, debe actualizarse esa copia antes de empaquetar; el adaptador falla si cambia una sección que necesita extender. No se ejecutó el generador ni se reescribieron dashboards de Grafana.

Se agregan solamente dimensiones de área/participante y predicados parametrizados. El envío se acredita por sent_at o evento sent dentro del período; apertura es unión open/click dentro de esa población. Los conteos se deduplican por campaña y destinatario. El denominador usa destinatarios, no reenvíos. El global suma bases enteras, divide una vez y redondea con `campaign_metrics.metric_percent()`, que también usa el agregado canónico existente. Sin denominador devuelve null y se presenta N/D.

Una casilla compartida cuenta un destinatario. El contexto de personas cuenta participantes individuales distintos dentro de cada organización y se diferencia de las exposiciones entre campañas; no estima lectores de casillas. Las respuestas no contienen claves de destinatarios, emails, IP, user agents, nombres o IDs de personas.

Los endpoints GET `/v1/operator/metrics` y `/v1/operator/metrics/details` usan el mismo contrato y filtros, con `Cache-Control: no-store`. Un fallo no produce ceros ni deja resultados viejos presentados como actuales. Se ignoran respuestas obsoletas al navegar o cambiar contexto.

## Resultado numérico observado

Datos ya existentes en LOCAL, que incluyen campañas de laboratorio y QA. No son datos nuevos simulados para la presentación ni resultados de producción.

| Alcance | Enviados | Abrieron | Clics | Apertura | Clic | Efectividad |
|---|---:|---:|---:|---:|---:|---:|
| Plataforma, 90 días y período completo | 8 | 7 | 7 | 87,5% | 87,5% | 100% |
| Laboratorio ficticio Faro, completo | 4 | 4 | 4 | 100% | 100% | 100% |
| Informe “Ensayo validado ficticio Mailpit”, campaña completa | 2 | 2 | 2 | 100% | 100% | 100% |

- Conciliadas 15 campañas con el agregado canónico y los conteos del historial servido por Grafana.
- El embudo de Grafana se consultó a través de su API de datasource, en 90 días y período completo; sus conteos coinciden con el endpoint HTTP nuevo.
- Los valores del ranking/evolución/tabla provienen de esas mismas filas por campaña. La evolución nueva es por campaña; la serie diaria de Grafana es otra granularidad y no se sumó ni comparó como si fuera el mismo eje.
- Conciliados cinco informes finales de cuatro organizaciones, con sus períodos completos y población accepted/unique_recipients. Se generó una copia de revisión del informe de Faro con el motor existente.
- Comparado por sede contra el SQL del dashboard de organización actualmente servido por Grafana, para las organizaciones con envíos.
- Verificados 33 casos de filtros reales y 12 controles de autoridad/aislamiento; los tests adicionales cubren deduplicación, clic sin open, cero denominador, límites de período, tipos, área y dos sedes mediante CTEs SELECT.

Durante esta comprobación apareció un error previo del informe: `authorization` se usaba como alias SQL, aunque es palabra reservada de PostgreSQL. Se renombró a `consent_record` en la consulta de `final_report.py`; no se cambió ninguna fórmula, contenido, plantilla, autorización ni dato para obtener coincidencia.

## Evidencias y límites

En `outputs/operator-metrics-review/`:

- `alignment.json`: conciliación y casos pendientes; `real-data.json`: respuestas agregadas verificadas.
- `ui.json`: capturas reales en ambos temas y 1440/390/320 px, estados de campaña única/sin envíos, error controlado y navegación con respuesta tardía. Sin errores JavaScript ni escrituras de negocio durante la revisión final.
- `real-general-funnel-dark.png`: embudo global con datos actuales; `real-organization-dark.png`, `real-organization-light.png`, `real-mobile-390.png`, `real-mobile-320.png`, `real-single-campaign.png`, `real-no-sends.png`, `real-details-light.png` y `real-map.png`.
- `faro-report-review.pdf`: copia adicional del informe generado para comparar, sin sobrescribir PDFs históricos.
- `inspection-before.json` / `inspection-current.json`: conteos y hashes de tablas; `sync.json` / `final-validation.json`: respaldo, configuración y hashes del código/HTTP.

La verificación de UI usa una credencial breve del administrador activo existente, mantenida solo en memoria del proceso. No crea usuarios ni persiste nuevas sesiones en la base. La aceptación manual de Martina sigue separada de estas pruebas.

**Pendiente:** la base contiene 19 organizaciones con una sede cada una; no existe un caso real con dos o más sedes. Se verificó ese comportamiento con fixtures SQL sin crear registros de negocio, pero no se declara aceptado el caso real multisede.

**Pendiente:** revisión visual y numérica de Martina antes de fijar la pantalla o considerar el retiro de Grafana.

## Cambios y ejecución

Nuevos: módulo/CSS `operator-metrics`, router/servicio agregado, adaptador/copia del cohort, vendor con licencias, pruebas Python/Node y scripts de inspección/sincronización/conciliación/UI/verificación final. Integración mínima en `main.py`, `operator.html`, `operator-navigation.js`; extracción de helper de porcentaje en `campaign_metrics.py`; corrección del alias SQL en `final_report.py`.

La sincronización realizó respaldo de los archivos existentes bajo `/tmp/hooklight-metrics-backup-*` del contenedor y reinició solo `hooklight-ai` cuando cambió Python. Las actualizaciones finales de assets no reiniciaron servicios. Se preservaron entorno, modo, montajes, worker y notificaciones deshabilitados. Grafana no se reinició. No hubo migraciones, escrituras de negocio, envíos, cambios de workflows, producción, commit ni push.

Al cerrar se detectaron ediciones simultáneas de otro trabajo de revisión de organizaciones en los archivos compartidos `main.py`, `operator.html` y `operator-navigation.js`. Se conservan sin desplegarlas con Métricas. La verificación final guarda sus diffs y comprueba los puntos de integración de Métricas en checkout y runtime; no afirma igualdad completa de estos wrappers mientras el trabajo simultáneo continúa. Los módulos propios y demás archivos del manifiesto se verifican por hash, y sus assets públicos también por HTTP.

Las regresiones PDF se ejecutaron sin red en un contenedor descartable, usando dependencias existentes y archivos montados solo lectura; no se instalaron paquetes ni se alteraron dependencias de la API activa. Los casos PostgreSQL se ejecutan aparte con SELECT/CTEs contra LOCAL.
