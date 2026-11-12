# Informe para la empresa: portada y lectura ejecutiva

Este ajuste reemplaza la portada y la numeración descritas en los documentos de
presentación anteriores. Conserva la ausencia de anexos técnicos, los gráficos,
los segmentos ordenados por exposición, los porcentajes con hasta un decimal
y el resumen sin una tarjeta duplicada de tasa de click.

- Portada A4 completa: degradé de 160 grados `#1b3350` a `#223f63`, barra
  naranja de 14 px al borde izquierdo, sin logo superior ni número de página.
  Contenido centrado en la zona superior-media, con el subtítulo solicitado y
  los tres campos institucionales centrados al pie.
- Marca de agua blanca al 5%, de 124% del alto de la hoja, centrada y recortada
  por sus bordes. Se genera exclusivamente del alfa del original
  `project/web/hooklogo.png`: recorte `(500, 165, 1060, 605)` de la parte superior,
  ajustado al contorno transparente, sin letras ni fondo gris. El activo resultante
  es `hook-icon-watermark.png`, de 529 × 421 px. Se puede reproducir con
  `project/hooklight-ai/scripts/build_report_watermark.py`; no requiere IA ni red.
- Un único contador de folios: índice = 1, resumen = 2, cuerpo y glosario
  continúan sin reiniciarse. La portada no incrementa ese contador.
- Impacto expresado en consecuencias de negocio y adaptado a los conteos
  disponibles. La frase «La mitad del equipo» solo se usa cuando exactamente la
  mitad de una población individual acreditada hizo click; no se aplica a
  casillas compartidas ni a otra proporción. Con cero clicks se destaca ese
  resultado. El alcance de lo que demuestra un click se explica al final.
- Una sola recomendación genérica en el resumen, sin segmentos ni viñetas.
  Las tres recomendaciones desarrolladas se mantienen en la sección 04, donde
  se nombran los grupos priorizados que ya se mostraron en el detalle.
- El área con menor tasa recibe un refuerzo positivo cuando hay diferencias
  observadas. Cero clicks se distingue de una tasa baja pero no nula.
- Junto al correo queda una sola frase de prevención y el recuadro breve
  «Mientras tanto», con doble factor y cautela ante la urgencia. Se conservan
  las marcas del correo y su nota de metodología; se retiran las fichas que
  desarrollaban cada señal de engaño.
- Las salvedades se reúnen en seis notas bajo «Sobre las tasas», «Sobre el
  tiempo» y «Sobre la retención». La única nota ética aparece después del
  glosario. Todas las fechas del informe omiten la hora.
- Se amplían los espacios entre secciones y bloques. Los consejos del correo
  y el bloque final se mantienen juntos; las listas largas de segmentos
  continúan por filas sin separar el encabezado de las primeras filas.

## Verificación LOCAL

- **133 pruebas aprobadas**, sin omitidas en la selección ejecutada: informe,
  métricas, notificaciones y descarga PDF. Dos avisos de deprecación existentes
  en dependencias. Las pruebas cubren también alfa del original, restricciones
  de carga de activos, ausencia de nombres de segmentos en el resumen, refuerzo
  positivo, contenido agrupado y folios continuos.
- Cuatro muestras sintéticas generadas con **WeasyPrint 70.0** en un contenedor
  descartable sin red: sin interacciones, menos de cinco clicks y completa,
  de 8 páginas físicas cada una; 25 segmentos, de 9 páginas. Se comprueba en
  todas que la portada no tiene folio y que el índice inicia en 1.
- Render Poppler e inspección visual de las ocho páginas de la muestra completa
  y de las páginas de segmentos extensos: portada, fechas, gráficos, consejos,
  recomendaciones y glosario sin recortes ni superposiciones observados.
- HTML en Edge/Playwright a 1440 y 390 px: sin desborde horizontal, tarjetas
  recortadas ni errores de página. Se conservan índice, marcadores y enlaces.
- SHA-256 sin cambios respecto del comienzo del trabajo para `final_report.py`,
  `report_email_projection.py`, `report_charts.py` y `click_timeline.sql`.
  Se preservan las lecturas, los cálculos, las poblaciones y la selección del
  correo enviado, junto con el checkout y el staging preexistentes.

Salidas en `output/pdf/informe-cliente-20261020/`, con PDF/HTML sintéticos y
vista general. No son resultados de una empresa real. No se actualizó ni
reinició la aplicación activa; no hubo consultas a la base de negocio,
envíos, cambios de modo ni modificaciones de autorizaciones.
