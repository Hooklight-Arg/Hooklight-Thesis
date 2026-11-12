# Informe del cliente: decisiones y revisión visual

Se aplicaron los ocho ajustes de lectura acordados con la usuaria. La revisión
visual siguiente describe propuestas posteriores; no representa un nuevo
rediseño implementado ni una aceptación visual de la usuaria.

## Cambios implementados

1. El impacto presenta al click como un primer paso que puede facilitar un
   ataque. Se retiraron las afirmaciones de acceso concedido y de haber abierto
   la puerta a un atacante. Con cero clicks se informa el resultado observado.
2. El resumen comienza con el número de personas o destinatarios que hicieron
   click sobre la población disponible. El índice Hooklight queda debajo de los
   gráficos, como indicador secundario, con aclaración explícita de que no es
   una probabilidad de ataque. Apertura y rebotes pasan al detalle de resultados.
3. La referencia de KnowBe4 se rotula como general externa y se identifica con
   la edición 2025. Se usa el 33,1% que publica su fuente, no una cifra atribuida
   al rubro del cliente. Se retiran los objetivos fijos inferiores al 10% y la
   frase que podía sugerir una reducción garantizada al 4%.
4. Las tres recomendaciones incluyen acción, decisión de la empresa,
   coordinación propuesta, momento por acordar y forma de revisión. La nueva
   simulación requiere alcance y autorización; las 6–8 semanas son una propuesta
   posterior a la capacitación. No se generan responsables ni fechas ficticias.
5. La continuidad ofrece capacitar, capacitar y volver a medir, o acompañar de
   forma continua. Se retiran el catálogo completo, Partner y las prestaciones
   futuras. Ya no se propone comprar un diagnóstico inicial que acaba de entregarse.
6. Las filas de segmentos muestran numerador y denominador. Un único grupo es
   descriptivo y no se prioriza automáticamente. Los grupos empatados sin
   diferencias tampoco se presentan como una prioridad comparativa. Los buenos
   resultados invitan a investigar prácticas; no se inventan hábitos observados.
7. La lectura temporal se adapta a la proporción acreditada de clicks en la
   primera hora. La curva acumulada se conserva cuando tiene respaldo. El
   gráfico sin segunda medición se reemplaza por una explicación breve de lo
   que se propone comparar, bajo un alcance y dificultad semejantes.
8. El índice tiene folios de destino calculados por WeasyPrint y una guía de
   lectura rápida. Se simplifica la retención y el glosario. Se conservan la
   portada, las fechas sin hora, la numeración continua desde el índice, los
   porcentajes prolijos, el correo filtrado y la nota ética única al final.

Fuente de la referencia: [KnowBe4, publicación del 13 de mayo de 2025](https://www.knowbe4.com/press/knowbe4-report-reveals-security-training-reduces-global-phishing-click-rates-by-86).
La edición histórica se mantiene identificada; no se presenta como una medición
de este cliente ni como una publicación nueva de 2026.

## Verificación LOCAL

- **140 pruebas aprobadas**, sin omitidas en la selección ejecutada: informe,
  métricas, notificaciones y endpoint de descarga. Dos avisos de deprecación
  preexistentes de dependencias.
- **WeasyPrint 70.0**, contenedor descartable sin red y checkout de solo lectura.
  Cuatro muestras ficticias: sin interacciones, 7 páginas físicas; menos de
  cinco clicks y completa, 8; 25 segmentos, 9. Cada muestra valida portada sin
  folio, índice = 1 y continuidad hasta el final.
- Poppler: revisión visual de las ocho páginas de la muestra completa y de las
  dos páginas de segmentos extensos. Se corrigió el encabezado de recomendaciones
  que quedaba separado de la primera acción. No se observaron recortes de texto,
  superposiciones ni saltos de numeración en la salida final.
- Edge/Playwright: 1440 y 390 px, sin desborde horizontal, tarjetas recortadas ni
  errores de página. La prueba verifica las tres opciones y la ausencia del catálogo.
- SHA-256 idéntico al inicio para `final_report.py`, `report_email_projection.py`,
  `report_charts.py`, `click_timeline.sql`, el logo original y la silueta blanca.
  No cambian lecturas, fórmulas, privacidad del correo ni fuentes de datos.
- Los archivos históricos y el staging se preservan. No se actualiza ni reinicia
  la aplicación activa y no se consulta la base de negocio ni se envían correos.

Salidas: `output/pdf/informe-cliente-decisiones-20261020/`. Incluye PDF/HTML de
las cuatro muestras y PNG de portada y vista general. Son resultados ficticios
para verificar la presentación.

## Revisión visual posterior: de detalle a composición general

Las páginas indicadas son los folios impresos, con índice = 1; la portada queda
fuera de esa numeración. Son propuestas para una siguiente iteración estética.

### Detalles pequeños

- **Puntos del índice (p. 1):** tienen mucho peso y forman líneas oscuras casi
  continuas. Usar un trazado más liviano y reservar la negrita para el folio.
- **Radios y bordes:** se acumulan varias curvaturas, subrayados, contornos y
  franjas. Consolidar dos radios y un grosor de borde de referencia.
- **Subrayados del correo (p. 4):** el naranja destaca las señales; un grosor
  algo menor permitiría leer el texto con más naturalidad.
- **Gráficos:** igualar el tratamiento de leyendas, trazos, ejes y números. Usar
  cifras de ancho constante donde deben compararse porcentajes y cantidades.

### Tipografía y contraste

- **Lectura impresa:** parte del texto principal usa 11,5 px, equivalentes a
  aproximadamente 8,6 pt; los metadatos de recomendaciones usan 10,5 px, unos
  7,9 pt; el pie de página usa 8 px, 6 pt. Se comprobó la transformación de
  escala 0,75 en el PDF, además de la inspección visual. Ensayar cuerpo de
  10–11 pt, secundarios de 8,5–9 pt y pies cercanos a 8 pt, ajustando la composición.
- **Contraste secundario:** reforzar el gris de notas, cantidades de personas,
  metadatos y pie. Mantener la diferencia de jerarquía mediante tamaño y peso.
- **Jerarquía de títulos:** ampliar ligeramente la diferencia entre título de
  sección, título de bloque y etiqueta en mayúsculas. En p. 6, «Cómo seguimos»
  se repite en etiqueta y título: dar al título una función distinta.
- **Índice Hooklight (p. 2):** el nivel actual queda identificado, pero los cuatro
  intervalos necesitan más espacio y letra para impresión. Reducir decoración
  antes de comprimir las etiquetas.

### Alineación y bloques

- **Opciones de continuidad (p. 6):** sus bordes están contiguos. Incorporar un
  espacio entre tarjetas y reservar el mismo alto de cabecera para todas, de
  modo que la etiqueta «Continuidad sugerida» no desplace solo el título central.
- **Segmentos (p. 4):** los nombres de área tienen una columna estrecha y se
  parten pronto. Ampliar el espacio o colocar la etiqueta encima de la barra.
  Con un solo rango de edad, considerar un bloque descriptivo compacto, evitando
  una gráfica que visualmente sugiera una comparación inexistente.
- **Correo (p. 4):** el marco funciona y mantiene privacidad. Puede acercarse al
  aspecto de una lectura de correo mediante mejor jerarquía de remitente/asunto
  y mayor separación entre cabecera y mensaje, conservando contenido filtrado y
  enlaces inactivos. El texto de QA no permite juzgar por sí solo la fidelidad
  visual de un correo real; debe usarse un ejemplo ficticio representativo.
- **Recomendaciones (p. 5):** las tres fichas son claras, aunque sus cabeceras
  y metadatos repetidos pesan mucho. Una numeración 1–2–3 y una franja secundaria
  más discreta facilitarían el escaneo conservando toda la información.

### Composición y dirección visual

- **Equilibrio entre páginas:** p. 3 y el glosario concentran información;
  p. 6 deja una gran superficie inferior vacía. Repartir mejor la carga antes
  de aumentar tipografía. El espacio libre puede servir para jerarquizar y
  separar, sin inflar tarjetas para completar la hoja.
- **Malla de alineación:** hacer que títulos, gráficos, avisos y tarjetas
  compartan ejes constantes. Actualmente los títulos se desplazan para alojar
  el número de sección y algunos gráficos usan sangrías distintas.
- **Uso del color:** reservar el naranja para acción/interacción y el rojo
  para nivel de exposición. Mantener significado constante entre barras,
  indicadores, etiquetas y recomendaciones.
- **Lenguaje editorial:** la portada establece un tono institucional fuerte.
  Extender esa sobriedad al interior, con menos recuadros y mayor apoyo en
  tipografía, alineación y espacio, puede darle una identidad más propia.
- **Portada:** conservar navy, franja lateral, ausencia de logo superior y
  silueta gigante solicitados. Ensayar únicamente ajustes ópticos del recorte
  y verificar nombres muy cortos o largos. Para una futura versión de imprenta,
  contar con un original vectorial oficial mejoraría el contorno a gran tamaño.

Prioridad sugerida para una próxima iteración: tamaño de letra y contraste,
separación/alineación de las opciones, y distribución del contenido entre páginas.
