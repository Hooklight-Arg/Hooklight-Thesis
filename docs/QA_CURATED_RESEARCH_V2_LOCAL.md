# Investigación documentada v2 y generación con marca — LOCAL

Implementado el 27/10/2026. La instalación conserva las revisiones, aprobaciones,
entregas y eventos previos. No activa workers, workflows ni transporte externo.

La muestra está en `outputs/curated-research-20261027/index.html` y se sirve
temporalmente en `http://127.0.0.1:8791/`. Usa datos ficticios y generación real
con Groq. No representa aceptación manual ni aprobación de fuentes o correos.

## Comportamiento

- La marca se resuelve por el ID persistido y por la autorización de campaña.
- El selector común sólo usa referencias v2 con decisión humana vigente,
  `verification=human_reviewed`, caso concreto y canal email. Para marcas locales
  exige Argentina; las internacionales admiten patrones exteriores.
- Sin caso elegible, usa `generic_educational` con el logo cacheado y un pretexto
  acorde con la función pública de la marca. Rubro, área y cargo adaptan la tarea.
- La composición predeterminada es original. Los controles de copia comparan
  huellas de secuencias normalizadas de ocho palabras, sin conservar el texto
  fuente. No equivalen a una prueba universal de originalidad.
- La alternativa literal requiere selección explícita de un caso ya aprobado,
  texto/asunto/CTA aportados y coincidencia de huellas. No cambia los controles
  de seguridad ni de contexto argentino. Se registra como `manual_verbatim`,
  sin atribuir una llamada al proveedor.
- Las imágenes permitidas son únicamente el píxel y PNGs del manifiesto local
  cuya huella coincida. No se incrustan HTML ni imágenes de las publicaciones.
  Se usan fuentes del sistema y respaldos compatibles con correo, sin distribuir
  fuentes propietarias. La composición visual es propia, con logo y paleta.
- Se bloquean credenciales, datos sensibles, mecanismos activos, supuestos
  adjuntos, descargas, contexto extranjero y plazos/importes no autorizados.
- Las adaptaciones indican rasgos recreados, neutralizados y omitidos. Se
  conserva el contexto adaptado, identidad visual, proveedor, plantilla y hashes.
- Generar no aprueba. Cada versión requiere revisión editorial y conserva
  separadas la aprobación, selección, programación y ejecución.

## Fuentes y revisión

Se cargaron ocho referencias pendientes, sin ningún revisor ni aprobación:

| Marca | Evidencia inicial |
|---|---|
| ARCA | Caso argentino histórico de AFIP, ESET, 2017 |
| Banco Galicia | Caso argentino de validación de seguridad, UFECI, 2022 |
| BBVA Argentina | Caso argentino, ESET, 30/03/2022 |
| Microsoft 365 | Patrón internacional documentado por Microsoft, 08/10/2024 |
| Mercado Pago | Guía argentina de seguridad; no acredita un caso concreto |
| EDEMSA | Alerta provincial sobre suplantación por otros canales |
| Personal | Alerta oficial argentina sobre SMS de falso canje de puntos |
| Movistar Argentina | Publicación provincial sobre fraude; no acredita phishing por correo |

Las últimas cuatro fuentes no pueden aprobarse como casos de correo ni ser
seleccionadas para `documented_case`. Se mantienen para investigación adicional.
Todas las marcas siguen disponibles con identidad visual y patrón genérico.

La recuperación asistida de Microsoft y Movistar conserva huellas de selecciones
de publicaciones verificadas mediante lectura web. `hash_basis` distingue esa
huella del hash del cuerpo HTTP completo. No conserva los pasajes originales.
Fechas desconocidas permanecen sin afirmar, para revisión en la publicación.

El descubrimiento acepta URLs de emisores admitidos y verifica el destino final.
Incluye bibliografía curada, feeds públicos admitidos sin clave y búsqueda Brave
cuando ya esté configurada. Los resultados del buscador son candidatos, nunca
evidencia. No se activó una tarea recurrente. No se modificó configuración de
credenciales ni de búsqueda externa general.

En Operator: campaña → correo → generación → referencias para revisión humana.
Una persona con rol de revisión puede aprobar, rechazar o retirar una referencia.
La decisión se registra por hash y con observaciones, sin aprobar el correo.

## Persistencia y compatibilidad

Migración aditiva `064_create_curated_research_v2.sql`: conserva v1 inmutable,
amplía versiones permitidas y agrega candidatos, decisiones humanas y controles
de vinculación. Los documentos nuevos guardan paráfrasis, localizadores, hashes
y metadatos de fuente; las correcciones y decisiones producen nuevos registros.
Las referencias históricas v1 permanecen legibles y no entran al selector v2.

## Evidencia de verificación

- Tests de contratos, generador, contexto, fuentes, revisiones y permisos.
- PostgreSQL real en una base descartable: RLS, inmutabilidad, idempotencia,
  bloqueo de pendientes, aprobación ficticia, retirada y vínculo por artefacto.
- Proveedor online con tres fixtures ficticias en memoria: cambiar el caso cambia
  el patrón; cambiar área/cargo cambia el contexto manteniendo el patrón.
  Ninguna referencia real se aprueba durante esas pruebas.
- Panel y muestra a 1440 y 390 px: logos cargados, sin desbordamiento horizontal
  ni solicitudes de imágenes a terceros.
- `installation.json`, `postgres-v2.json`, `online-pattern-proof.json`,
  `sample-audit.json` y `ui/` contienen la evidencia reproducible de esta entrega.

Pendiente: revisión manual de Martina de los correos, la presentación y las
referencias. No se da por aceptado el resultado hasta esa revisión.
