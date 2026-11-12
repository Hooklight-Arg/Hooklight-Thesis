# Informe del cliente: diseño editorial y portada de referencia

Se implementaron los doce ajustes visuales aprobados y la nueva referencia de
portada adjunta por la usuaria. Se conserva el contenido de negocio de la
iteración anterior, sin anexos técnicos ni KPI duplicado de click.

## Portada

- Degradé de 160 grados `#1b3350` a `#223f63`, texto blanco y franja naranja
  de 18 px al borde izquierdo, a toda altura. Sin logo superior ni folio.
- Se reproduce la composición de la referencia: kicker y línea naranja en la
  zona superior, nombre centrado, subtítulo debajo y metadatos centrados al pie.
- La silueta blanca del original se mantiene intacta. Su encuadre cambia al
  aprobado en la imagen: empieza por debajo del título, ocupa la parte inferior
  y desborda los bordes. Posición: top 24%, left 56%, alto 86%, opacidad 5%.
  Este encuadre reemplaza el anterior de 124% de alto y top negativo.
- Para nombres de hasta 24 caracteres se usa un título de 54 px; los nombres
  largos y muy largos se ajustan a 48 y 38 px. Se verifican tres longitudes
  sin invadir el subtítulo ni los metadatos.
- El período se presenta en español compacto: `08–15 oct 2026`. Cambios de mes
  y año conservan ambos extremos y la conversión a fecha argentina existente.
  Los datos siguen viniendo de la autorización; el formato no cambia el período.

## Ajustes del interior

1. Índice con puntos livianos y folios de destino en negrita, generados por
   WeasyPrint; se conserva la guía de lectura rápida y los enlaces.
2. Dos radios de referencia, 6 y 12 px; bordes y subrayados más finos. Se
   retiran contornos que no ayudaban a distinguir contenidos.
3. Cuerpo principal de 13,5 px, equivalente a 10,125 pt en el PDF. Etiquetas de
   recomendaciones de 11,5 px, 8,625 pt; pie de página de 10,667 px, 8 pt.
4. Texto secundario más oscuro. Paleta: texto `#20344c`, secundarios `#475b70`,
   fondo auxiliar `#f3f6fa`. La jerarquía usa tamaño, peso y espacio.
5. Opciones de continuidad con separación real de 24 px, cabeceras reservadas,
   títulos alineados y alturas equivalentes. La etiqueta de la opción sugerida
   no desplaza únicamente su título.
6. Nombres de segmentos encima de las barras y cantidades en una columna propia.
   Los grupos únicos se muestran en una ficha descriptiva, sin barra comparativa.
   La etiqueta «más expuesto» no se corta entre palabras.
7. Tipografía y trazos de gráficos consistentes. Naranja para click/interacción;
   los colores de la escala quedan asociados al nivel del índice. Se conservan
   los datos, el orden y las condiciones de omisión de cada gráfico.
8. Correo con cabecera diferenciada y asunto más visible. Se retira el título
   redundante de ejemplo. Se mantienen contenido filtrado, señales existentes,
   garantía metodológica, destinos inactivos y consejos breves.
9. Recomendaciones numeradas 1–2–3; los datos de coordinación, plazo y revisión
   ocupan una franja secundaria discreta, conservando las tres acciones completas.
10. Resultados temporales y curva se distribuyen en columnas. La explicación de
    próxima medición queda debajo y no se divide. Se elimina el contacto
    duplicado junto al glosario: sigue disponible en la CTA y el pie de página.
11. Eje editorial común de 52 px para títulos, textos, bloques y CTA. El número
    de sección acompaña a la etiqueta, sin desplazar el título principal.
12. Interior más sobrio: tipografía y espacio organizan la lectura. La portada
    sigue siendo el elemento de mayor presencia institucional.

Las hojas CSS se consolidan en una base editorial y una capa de impresión,
retirando reglas históricas superpuestas. No se agregan fuentes ni recursos de red.

## Verificación LOCAL

- **149 pruebas aprobadas**, sin omitidas en la selección: informe, métricas,
  notificaciones y descarga PDF. Dos deprecaciones existentes de dependencias.
- Pruebas nuevas para el formato de períodos, tres longitudes de empresa,
  tamaños efectivos de letra en puntos, alineación de títulos, separación de
  tarjetas y ausencia de barra en un grupo descriptivo.
- **WeasyPrint 70.0**, en contenedor descartable sin red y checkout de solo lectura:
  sin interacciones, menos de cinco clicks, completa y Empresa Demo: 8 páginas
  físicas cada una; muestra de 25 segmentos: 10 páginas.
- Las cuatro muestras de QA validan productor, contenido, portada sin folio,
  índice = 1, numeración continua, fechas sin hora, ausencia de anexos y nota
  ética única. Empresa Demo usa datos ficticios que permiten revisar la portada
  con el mismo nombre y esquema de fechas/autorización de la referencia.
- Poppler e inspección visual de las ocho páginas de Empresa Demo, la portada
  con nombre largo y las páginas extensas de segmentos y correo: sin recortes
  ni superposiciones observados. Se revisan también los cambios finales en
  etiquetas, alturas de tarjetas y ejes de la curva.
- Edge/Playwright, 1440 y 390 px: sin desbordes horizontales, tarjetas recortadas
  ni errores de página. Las tres opciones y la ausencia del catálogo se conservan.
- SHA-256 sin cambios para `final_report.py`, `report_email_projection.py`,
  `report_charts.py`, `click_timeline.sql`, el logo original y la silueta blanca.
  El cambio Python se limita al formato del período de portada.

Salidas en `output/pdf/informe-cliente-editorial-20261020/`: cinco PDF de
muestra, sus HTML y PNG de portada y vista general. Son datos ficticios de QA.
Los archivos anteriores y el staging se preservan. No se actualizó ni reinició
la aplicación activa; no hubo acceso a la base de negocio, envíos ni cambios
de modo, autorización o servicios externos.
