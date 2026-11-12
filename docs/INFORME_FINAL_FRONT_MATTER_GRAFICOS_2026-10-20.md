# Informe final: páginas iniciales, gráficos y ejemplo representativo

> Esta nota conserva la implementación y validación de ese bloque. Los últimos
> cambios de presentación se documentan en `INFORME_FINAL_PULIDO_VISUAL_2026-10-20.md`.

Implementación LOCAL sobre la versión existente, conservando el índice de
exposición y sus bandas, KnowBe4 como referencia externa, los planes
Básico/Recomendado/Integral, los cinco íconos, Guard a pedido y sin campaña
activa, la muestra mínima y la descripción de prestaciones en desarrollo.

## Presentación

- Portada, índice y resumen ocupan una página cada uno, sin numeración.
  El cuerpo comienza con sección 01 y folio Página 1; los h2 generan marcadores.
- Portada blanca, organización como h1 protagonista y título secundario.
  Logo real de `project/web/hooklogo.png`, conservando el original: copia de
  400 × 267 px y 100.338 bytes en `report_templates/assets/hooklogo.png`.
  Se embebe como data URI. El fetcher solo admite los bytes de ese logo;
  otras imágenes, red y archivos externos siguen bloqueados.
- Fecha de emisión desde `generated_at`, convertida a Argentina y sin hora.
  Sin fecha o autorización no se inventa un valor ni se imprime No disponible.
  Autoría, autorización y confidencialidad quedan al pie de la portada.
- Todos los gráficos son SVG inline, sin JavaScript: anillo del índice y
  mini-escala, dona de clicks, comparación con sector y objetivo propuesto,
  embudo, segmentos ordenados, curva temporal y punto de partida.
- La comparación del sector conserva la fuente KnowBe4 2025. El objetivo
  menor a 10% se identifica como propuesto, sin prometer un resultado.
- La evolución tiene un solo punto real y un espacio pendiente para la próxima
  medición. La línea temporal punteada no une valores ni proyecta tendencias.
- Una sola sección Cómo seguimos: tres planes, próximos pasos según el plan,
  contacto y catálogo pequeño al final. El cronograma no es una oferta adicional.
- Vocabulario propio del informe: click/clicks. Las citas de contenido realmente
  enviado conservan su texto filtrado, sin reescribir los datos originales.

## Datos y omisiones

El resumen incorpora `sent_deliveries` y `participant_count`. Solo llama personas
a una población acreditada como individual, sin casillas compartidas. El texto
no afirma que todos recibieron un correo si el grupo de envíos acreditados
difiere del alcance de la campaña. Las tasas mantienen su denominador original.
La dona solo aparece con población individual y conteos compatibles con la tasa;
se omite ante bases distintas. El embudo usa los conteos únicos del grupo
acreditado y dice envío registrado, sin inventar confirmación de entrega.

Correos que no llegaron aparece únicamente con fallos reales > 0; incluye la
explicación de su denominador histórico. Cero no genera tarjeta ni mención en
Eventos medidos. Datos ausentes no se sustituyen por gráficos o porcentajes.

### Curva temporal

`report_charts.py` ejecuta `report_queries/click_timeline.sql` dentro de la
lectura existente, con aislamiento REPEATABLE READ, rol RLS y transacción de
solo lectura. No hay migración ni cambios de datos.

SQL usa `events.event_time` (UTC), primer envío y primer click por persona,
filtra la organización y el cierre, excluye casillas compartidas, destinatarios
nulos/inconsistentes y clicks repetidos. Devuelve solo horas, acumulado y tamaño
de muestra. Exige al menos cinco personas con click y envío anterior válido para
todas; ante tiempos faltantes/invertidos se omite la curva entera. La proyección
HTML vuelve a validar muestra y acumulados. No exporta identidades ni tiempos
individuales. La curva no impone una forma de subida o aplanamiento.

### Ejemplo de correo

`load_sent_report_emails` conserva la validación de evidencia inmutable y el
filtro de privacidad. Una consulta agrupada calcula personas con click por
correo/versión ejecutada hasta el cierre. Se devuelve un solo ejemplo de una
variante con máximo conteo; los empates eligen una de ellas de forma estable.
Se informa el número de variantes, no de destinatarios ni de envíos repetidos.
Sin evidencia para acreditar la elección se omite el ejemplo; no se sustituye
por una variante de menor interacción. No se imprimen identificadores ni
Revisión N. Los anexos nombran variantes con numeración de presentación.

## Validación

- **125 pruebas aprobadas, ninguna omitida.** Informe, endpoint PDF,
  notificaciones, reacción, nuevas consultas temporales y selección del correo.
  Dos advertencias de deprecación de dependencias existentes.
- PostgreSQL 15 descartable, almacenamiento tmpfs, sin puertos publicados ni
  acceso a la base de negocio. Las pruebas reales incluyen minuto 60, duplicados,
  muestra insuficiente, tiempos faltantes/invertidos, cierre, casillas compartidas,
  otra organización y selección de variante con más clicks. Su contenedor se
  elimina al terminar la validación.
- WeasyPrint 70.0 en contenedor de pruebas, código en solo lectura. PDF real
  verifica las tres páginas iniciales, folios desde el cuerpo, destinos internos,
  marcadores, bloques sin cortes y enlaces de contacto.
- Playwright/Edge a 1440 y 390 px; Poppler para revisión visual de las ocho
  páginas de la muestra completa. Gráficos ausentes cuando falta evidencia,
  cero fallos omitido, único máximo destacado y veinte variantes reducidas a una.
- Muestras sintéticas en `output/pdf/informe-final-20261020/`: sin interacciones,
  cuatro y seis personas con click, 8 páginas con las tres iniciales y ambos
  anexos. La de seis incluye curva temporal. Caso de 25 segmentos: 9 páginas.
  La longitud depende de los datos, sin ocultar filas para imponer un total.

La aplicación activa no se reinició ni recibió una copia del código. Esta
evidencia corresponde al checkout y a los contenedores de prueba; no prueba
despliegue ni aceptación visual manual de la usuaria. Sin envíos externos,
cambios de modo, Guard, workers o autorización de ejecución.
