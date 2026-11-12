# Informe final: pulido visual

La presentación de anexos descrita aquí fue reemplazada por
[Informe final sin anexos](INFORME_FINAL_SIN_ANEXOS_2026-10-20.md).

Cambios de presentación en `client_report.py`, `final_report.html` y CSS.
No cambia el cálculo de métricas, la consulta temporal, la selección del correo,
los denominadores, las condiciones de omisión ni los datos de origen.

- Portada navy uniforme, logo transparente nítido y acento naranja fino.
  Organización protagonista en el tercio superior-medio. Franja inferior con
  fecha de emisión, período y autorización en tres columnas; debajo, una línea
  de autoría y confidencialidad. Los campos usan los valores existentes.
- Todas las páginas tienen folio físico `Página N de total`, incluidas portada,
  índice y resumen. La numeración de secciones del cuerpo sigue comenzando en 01.
- Cómo leer el informe pasa a blanco. Las mismas explicaciones se separan en
  puntos cortos; el glosario alinea término y definición en columnas.
- Anexos A/B identifican destinatario y finalidad técnica. Las fichas usan el
  mismo esquema y orden de campos, con fuentes y huellas etiquetadas. `—` marca
  campos sin información. Las tablas tienen encabezado claro, zebra y números
  alineados a la derecha.
- Porcentajes con hasta un decimal, sin ceros innecesarios: 50%, 83,3%.
  Se conserva el valor de origen. El resumen oculta la tarjeta duplicada de tasa
  de click; quedan dos apariciones visibles de ese porcentaje como máximo.
- El eje de evolución reserva margen suficiente para 100%; también se amplía
  el margen de los valores acumulados de la curva temporal. Solo cambia geometría.

## Logo

Activo usado: `project/hooklight-ai/api/app/report_templates/assets/hooklogo-transparent.png`.
PNG RGBA, 400 × 267 px, 105.763 bytes, con canal alfa real. La versión para navy
usa HOOK en tono claro y LIGHT en naranja. El original de la web permanece intacto.

Se editó con la herramienta integrada de imágenes, en modo extracción de fondo,
y se optimizó el tamaño conservando el canal alfa. Se revisó sobre el navy real
del PDF: sin recuadro gris. No se incorpora una marca de agua detrás del título.

Prompt final utilizado sobre la primera extracción:

> Edit this logo cutout. Remove every diffuse orange glow, gray haze, background bloom, shadows and soft lighting OUTSIDE the solid outlines of the icon, lettering and underline. All space between and around the actual logo shapes must have alpha 0. No visible backdrop of any kind. Keep the same fish/hook/light geometry and exact HOOKLIGHT word, silver/ivory HOOK and orange LIGHT; retain solid original outlines and contained highlights inside the logo shapes only. Clean professional sharp transparent brand asset for an entirely flat navy page. Do not paint black, checkerboard, gray, navy or orange behind the logo. Genuine transparency. Center the complete unclipped logo with a little clear padding.

## Verificación LOCAL

- WeasyPrint 70.0: cuatro muestras sintéticas. La completa tiene 8 páginas,
  incluidas las tres iniciales y ambos anexos. Con 25 segmentos: 9 páginas.
  Render con Poppler e inspección visual de las páginas finales.
- 108 pruebas aprobadas; 13 pruebas PostgreSQL omitidas porque este bloque no
  consulta ni modifica una base de datos. Dos advertencias de deprecación de
  dependencias existentes. Se actualizaron expectativas de texto a 50%/75%.
- Playwright/Edge, 1440 y 390 px: sin desbordes ni errores. Los cinco íconos
  siguen siendo distintos; los enlaces del índice y los marcadores se conservan.
- Se verifican folios de todas las páginas, alfa del logo, máximo de dos
  apariciones del porcentaje de click y formato de porcentajes.
- SHA-256 antes/después idéntico para `final_report.py`,
  `report_email_projection.py`, `report_charts.py` y
  `report_queries/click_timeline.sql`: lecturas y cálculos fuera de esta capa
  permanecen sin cambios. En `client_report.py` solo cambia la presentación.

Salida en `output/pdf/informe-final-20261020/`. Datos sintéticos de QA,
no resultados de una organización real. No se reinició ni actualizó el código
de la aplicación activa; no se hicieron envíos ni cambios de modo o autorización.
