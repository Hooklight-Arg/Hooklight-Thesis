# Aperturas registradas o inferidas por clic

Se corrige el caso observado de 100% de clics y 0% de aperturas. La tasa de apertura usa la unión de evidencia `open` o `click`, antes de deduplicar por entrega/destinatario. Dentro de la misma cohorte y período, el numerador de aperturas contiene siempre al de clics: aperturas ≥ clics. No se usa el máximo entre dos porcentajes ni se suman sus numeradores; ambos producirían resultados incorrectos cuando los grupos se solapan o son distintos.

La regla se aplica en la lista de Campañas, las tasas canónicas B11 de campaña/correo/revisión/legacy y los informes finales. Las vistas de métricas únicas de campaña, destinatarios, área y Human Risk Score usan el mismo criterio de apertura; los pesos del score y las fórmulas de clics no cambian. El resumen histórico de destinatarios del PDF también une `open` y `click`. Las cohortes, períodos, permisos y atribución operacional se conservan. Un clic fuera del período, sin entrega correlacionable o de una entrega fuera de la población no se convierte en una apertura dentro de esa tasa.

No se crean eventos `open` ficticios ni se reescribe la tabla de eventos. Los contadores brutos siguen contando eventos efectivamente registrados: varios clics no necesitan varios píxeles. En monitoreo el contador bruto de `open` se identifica como «Aperturas registradas (píxel)». La ayuda de la tabla, las notas de las métricas y la metodología del PDF explican que la apertura única puede estar registrada o inferida por clic. La interpretación no pretende acreditar una lectura humana independiente del clic.

## Evidencia LOCAL

- 83 pruebas Python PASS en la selección de métricas, lecturas, campañas y API (`-k 'not provider'`); se cubren clic sin `open`, deduplicación, grupos distintos/solapados, casillas compartidas, total/correo/revisión/legacy, cohortes accepted/delivered y ventanas temporales.
- Consulta SQL de producción con relaciones sintéticas, sin escrituras de datos: un destinatario con dos clics y ningún `open` da 100%/100%. Los casos previos de período y aceptación permanecen válidos.
- Comparación real antes/después sobre los mismos datos: 15 campañas, una contradicción antes y cero después; el caso 100%/0% pasa a 100%/100%. Todas las tasas de clics permanecen iguales.
- Cinco poblaciones de informes finales reales verificadas: destinatarios con apertura ≥ destinatarios con clic. No se sobrescriben PDFs históricos.
- Verificación HTTP de la API LOCAL: paridad entre lista y métricas canónicas, tres membresías limitadas a su organización y ocho órdenes. Assets servidos iguales a los instalados.
- Regresión del shell real con API sintética a 1440 y 390 px: PASS en claro/oscuro, filtros, búsqueda, orden, paginación, selección/exportación, sticky, enlaces y respuestas tardías.
- Cantidades y hashes de las 77 tablas comprobadas conservados. Se excluyen del snapshot la sincronización periódica del workbook y el registro de migraciones. Los cuatro objetos actualizados son vistas de lectura y conservan `security_invoker=true`. No se agregan permisos globales ni tablas.
- Modo `local_live_test` y worker `false` conservados. Se reinició únicamente la API. Índice Git sin cambios: SHA-256 `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`. Sin commit/push, envío, cambio de Guard ni activación de workflows.

Fuentes: `campaign_metrics.py`, `campaign_directory.py`, `final_report.py`, vistas SQL 002/007/008/009 y textos de ayuda del operador. Instalación reproducible: `scripts/apply_opening_inference_local.py`; comprobaciones: `scripts/verify_campaign_directory_runtime.py` y `scripts/verify_opening_inference_effect.py`. Respaldo de fuentes y definiciones anteriores: `/tmp/hooklight-opening-inference-backup` dentro del contenedor actual. Evidencia agregada sin nombres/direcciones: `outputs/opening-inference/effect.json`; regresión UI: `outputs/opening-inference/ui/`.
