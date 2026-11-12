# Informe final: estructura y presentación

> Esta nota conserva la validación de los ajustes previos. El estado posterior,
> con tres páginas iniciales, gráficos y nuevas consultas, está documentado en
> `INFORME_FINAL_FRONT_MATTER_GRAFICOS_2026-10-20.md`.

Cambios LOCAL en `client_report.py`, la plantilla y sus hojas de estilo. La
única incorporación en la proyección de `final_report.py` es `generated_at`:
la portada usa la fecha de emisión real, convertida a horario de Argentina.
El período autorizado y el cierre siguen en alcance.

- Primera página exclusiva de portada; resumen ejecutivo primero en la siguiente.
- Índice con enlaces solo a las secciones presentes y marcadores PDF desde los h2.
- Secciones continuas; el único salto obligatorio es el posterior a la portada.
  Tarjetas, filas, correos y pasos breves evitan cortes internos. Las tablas
  extensas conservan encabezados repetidos al continuar en otra página.
- Escala junto al anillo y zona actual identificada con texto y borde. Se retira
  la sección independiente. La explicación detallada queda en el glosario.
- Se mantienen los KPIs del resumen y se retira el embudo duplicado.
- Índice de exposición en español; Risk Score aparece una vez en el glosario.
  Se reemplaza roadmap por lenguaje de disponibilidad en español.
- Los segmentos prioritarios se nombran una vez. Recomendaciones y cronograma
  remiten a ellos; el diagnóstico cierra antes de comenzar la propuesta comercial.
- Tres planes para elegir: Básico, Recomendado e Integral. Recomendado suma
  capacitación al diagnóstico de Básico; Integral suma continuidad y Guard
  después de cada simulación. Duración, modalidad, precio y acciones requieren
  acuerdo. No se presentan como pasos o etapas.
- Correo confirmado en los términos y la web del proyecto:
  `hooklightar@gmail.com`. Web: `https://www.hooklight.org`, dominio documentado
  en el repositorio e indicado por la usuaria como web del proyecto. No se
  agrega teléfono. CTA, cierre y pie incluyen contactos; CTA y cierre tienen
  enlaces reales. La disponibilidad pública del dominio no fue confirmada.
- Mediana redondeada a segundos enteros: segundos por debajo de un minuto y
  minutos desde un minuto, con hasta un decimal y marca de aproximación cuando
  corresponde. Ejemplos: 30 s, 1 minuto, 1,5 minutos y 2 minutos. No cambia la métrica.
- Se conservan los cinco íconos distintos y la regla de máximo único por
  dimensión: la etiqueta visible es «más expuesto»; no se marca ningún empate.

Se conservan la referencia externa KnowBe4 con su atribución, la distinción
entre índice propio y tasa de clic, las limitaciones de muestra, la exclusión
de casillas compartidas, el tratamiento de datos faltantes, las aclaraciones
de Guard y las prestaciones en desarrollo. No cambia SQL, denominadores,
permisos, anonimización ni autorización de acciones.

## Evidencia

Contenedor descartable basado en la imagen existente
`hooklight-report-qa:20261019`, WeasyPrint 70.0, sin red; código en solo lectura.
Se reutilizan dependencias Python locales, sin instalar paquetes.

- 97 pruebas aprobadas en `test_client_report.py`, `test_reaction_metrics.py`,
  `test_authority_notifications.py` y la descarga PDF del endpoint.
- 13 pruebas PostgreSQL omitidas: requieren su servidor de pruebas explícito.
  No se validó nuevamente SQL ni se conectó la base de negocio.
- Dos advertencias de deprecación de dependencias existentes.
- Casos sintéticos sin interacciones, cuatro y seis personas con clic: 6 páginas
  con ambos anexos. Caso de 25 segmentos: 7 páginas. La extensión depende del
  contenido real; no se ocultan filas o anexos para imponer cinco páginas.
- Pruebas del PDF real: portada sin contenido del informe, resumen y prioridades
  en la segunda página, fecha de emisión independiente del cierre, destinos
  internos, marcadores y enlaces de correo/web.
- HTML a 1440 y 390 px con Playwright/Edge: sin desbordes ni errores de página;
  cinco íconos distintos. PDF renderizado con Poppler para revisión visual.
- Las listas de más de diez segmentos fluyen por filas en impresión, evitando
  que una columna larga deje casi vacía la página anterior. La regresión
  verifica que la primera fila siga al encabezado y que ninguna fila se parta.

Muestras en `output/pdf/informe-final-20261020/`. Son datos sintéticos de QA,
no resultados de una organización real. La aplicación activa no se reinició
ni se reemplazó su código; esta evidencia corresponde al checkout actualizado.
La revisión visual de la usuaria sigue siendo independiente de estas pruebas.
