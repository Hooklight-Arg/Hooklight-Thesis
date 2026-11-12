# Informe final para la empresa - validación LOCAL

Nota histórica: esta implementación se reemplazó posteriormente por la plantilla
aprobada con Jinja2 y WeasyPrint. La configuración y evidencia vigentes están en
[INFORME_WEASYPRINT_2026-10-19.md](INFORME_WEASYPRINT_2026-10-19.md).

El informe usa una plantilla HTML propia (`client_report.py` y `client_report.css`).
El PDF se obtiene de ese mismo HTML con ReportLab, ya instalado en el proyecto.
La conversión admite únicamente la estructura que produce la plantilla; no carga
imágenes, páginas, scripts ni fuentes externas. La descarga del panel y el PDF
preparado para la autoridad usan esta presentación común.

## Contenido y datos

- Primera página: destinatario institucional, autor, índice cuando existe,
  tres cantidades disponibles, contexto y recomendación prioritaria.
- El índice `hooklight_risk_score` sigue la fórmula de `human_risk_score`:
  se consolidan las cantidades por área y se aplica una vez la fórmula de la
  vista. No se promedian índices redondeados ni se sustituye por la tasa de clic.
  Sin envíos registrados o con cantidades inconsistentes se omite el índice.
  Los intervalos de lectura del informe están documentados en el anexo.
- Las tasas principales conservan la población y el período del agregado
  canónico `accepted / unique_recipients`. Cuando existe ese agregado pero no
  hay denominador válido, no se recurre a otro denominador.
- Los segmentos leen `anonymized_area_metrics` y `anonymized_age_metrics`.
  Se muestra el tamaño del grupo y, por separado, cuántas personas hicieron clic.
  Se omiten grupos vacíos, desconocidos o inconsistentes. La base histórica de
  esos segmentos y del índice se explica en el anexo.
- La vista de tiempo existente contiene una mediana de apertura a primer clic,
  no un tiempo desde el envío hasta el primer clic de la campaña. Se conserva
  esa distinción y se omiten valores nulos o con estado insuficiente.
- La referencia externa de 33% y el valor aproximado de 4% tras un año se
  separan de la tasa propia. Se mantiene la edición 2025 solicitada. Fuente
  primaria consultada: [comunicado de KnowBe4 del 13/05/2025](https://www.knowbe4.com/press/knowbe4-report-reveals-security-training-reduces-global-phishing-click-rates-by-86).
- El contexto de primera medición es condicional: los clics no permiten afirmar
  que la empresa nunca recibió capacitación.
- Diagnóstico y recomendaciones no incluyen productos ni precios. La propuesta
  agrupa Simulator, Verify, Guard, Academy y Partner y aclara el uso de Guard
  después de la simulación. Solo existen cinco productos: no se inventa una sexta
  tarjeta. Tampoco se crean paquetes, contactos, plazos ni prestaciones ausentes.
- El detalle técnico y las referencias de investigaciones permanecen en el
  anexo de la descarga autenticada. La salida para la autoridad mantiene una
  proyección explícita de agregados y no exporta nombres de campañas/correos,
  identidades de destinatarios, notas libres ni el contenido de investigaciones.

## Evidencia

- 74 pruebas aprobadas: contenido, ausencia de datos, score, cohortes, segmentos,
  privacidad, tiempos, descarga PDF y notificaciones. Las 13 pruebas que requieren
  una base PostgreSQL descartable permanecieron omitidas; no se modificó una
  base real para esta revisión.
- Playwright con Chrome instalado, 1440 y 390 px: sin desborde horizontal,
  tarjetas recortadas ni errores de página. Saltos de impresión comprobados.
- PDF renderizado con Poppler y revisión visual de todas las páginas de una
  muestra histórica y una prueba sintética con las secciones opcionales.
- La prueba de paginación comprueba que el resumen queda en una página y que
  25 segmentos se reparten conservando el último grupo y el anexo.

Las muestras son pruebas de presentación y no resultados de una empresa real.
El generador de muestra conserva sus datos existentes y escribe HTML y PDF en
`output/pdf/`. El trabajo no requiere enviar correos ni activar campañas.
