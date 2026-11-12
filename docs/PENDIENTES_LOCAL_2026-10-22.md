# Pendientes instalado en LOCAL

22/10/2026. Implementación de la vista aprobada por Martina. Destino: `http://127.0.0.1:8010/operator/#/review`.

## Resultado

- Menú, título, breadcrumb y acceso de Inicio: **Pendientes**.
- Descripción: **Todo lo que espera tu revisión. Lo más urgente, primero.**
- Dos cajones combinables: Organizaciones y Campañas. Subchips de alta/nueva simulación y revisión/problema de envío. Búsqueda por empresa/campaña y filtro transversal de corrección pedida.
- Tarjetas compactas, naranja y paletas existentes; estado visible «Pendiente de revisión» y etiqueta «Corrección pedida» cuando corresponde.
- Una ficha por identidad de empresa o campaña, conservando las fuentes y sus decisiones. No se unen empresas por coincidencia de nombre.
- Fecha límite más próxima y espera más antigua de sus asuntos activos para ordenar la ficha. Rojo hasta tres días para vencer; amarillo desde tres días de espera; azul para el resto.
- Paginación de 20 fichas después de completar todas las páginas canónicas, agrupar, ordenar y filtrar. Conteos de Inicio y menú calculados con la misma agrupación. Las lecturas parciales fallidas no producen un total definitivo.
- La revisión de campaña reúne Configuración, Correos y Programación. Muestra, excepciones y revisión individual se abren dentro de la ficha. El contenido de correo conserva iframe aislado y sanitización/CSP existentes.
- Aprobar correos no selecciona ni programa automáticamente. La selección conserva su confirmación explícita, y la programación exige una propuesta vigente y confirmación humana. Ningún control de ejecución se agrega a la revisión.
- La campaña sigue pendiente después de aprobar correos si falta una agenda válida. Una programación válida sin errores no genera otra tarjeta. Los errores/resultados inciertos se presentan como «Envío con problema», sin reintento implícito.

## Datos y permisos

La lista usa `/v1/operator/resources/pending`, sin montar otro inbox. Se añadieron el propósito explícito de renovación/alta y el nombre de campaña a la metadata de lectura. Una solicitud aprobada aún pendiente de admitir/vincular continúa siendo accionable.

La migración nueva `project/sql/schema/063_create_pending_campaign_status.sql` publica únicamente tres hechos de lectura: necesidad de revisar programación, estado de atención y su fecha. Comprueba la autoridad efectiva y el contexto; no concede lectura global de manifiestos, destinatarios, artefactos, entregas ni payloads de ejecución. Se conservan los controles de escritura, versiones e idempotencia existentes.

SHA-256 de 063: `0bbf3f180b844a2b327027efcb3e2be40ce9fb46cbbd24844bf9229c244420ed`.

No se editaron migraciones anteriores. Se aplicó 063 y se registró su hash. Durante esa transacción se compararon los contenidos de **91 tablas de negocio**, que permanecieron iguales. Se conservó un respaldo completo anterior a 063.

## Validación realizada

- 5 pruebas Node específicas de identidad, consolidación, fuentes conservadas, prioridad, filtros y rutas.
- 100 casos Python de lecturas canónicas, revisiones editoriales, agenda y revisión administrativa aprobados.
- 12 comprobaciones de PostgreSQL sobre una base descartable: paginación real, renovación, nombre de campaña, corrección, aprobación editorial pendiente de programación, exclusión de agenda correcta, errores, aislamiento entre organizaciones, revocación y denegación de alcance global técnico. Los fixtures de lectura se sembraron únicamente en esa base; no reemplazan pruebas de validación de comandos.
- Interfaz con assets reales y API aislada a 1440, 1024, 390 y 320 px en claro/oscuro. Chips combinados, subfiltros, URL/recarga, búsqueda, corrección, páginas, contadores, fallo de página intermedia, muestras y excepciones, revisión individual dentro de campaña, selección/programación separadas. Aprobaciones de prueba simuladas; ninguna escritura de negocio real.
- Comprobación explícita del contenido visible dentro del iframe de muestra y de la revisión individual, además de su atributo sandbox. Sin errores JavaScript, rutas inesperadas ni desbordamiento horizontal.
- GET autenticados contra la API LOCAL instalada: **20 recursos canónicos en 7 páginas; 20 fichas agrupadas: 19 organizaciones y 1 envío con problema**. Todas las fuentes se conservaron. No había una campaña pendiente de programación para probar su detalle con datos actuales; ese caso se verificó con PostgreSQL descartable y fixtures de UI.
- Historial real de decisiones administrativas: 0 filas al verificar. No se registraron decisiones durante esta instalación.
- Los cuatro assets HTTP del alcance coinciden por SHA-256 con el checkout final. El ajuste final de enlaces hacia la revisión individual se sincronizó como un único JS después de comprobar que no había cambios concurrentes en ese recurso; no necesitó otro reinicio.

La suite general de navegación tiene **un fallo previo**, ajeno a Pendientes: `activity identifies targets, counts and historical outcomes without inventing delivery`. La copia anterior a este trabajo ya contiene `campaign_started`, `campaign_completed` y `campaign_automatically_prepared` sin una parte `action` enfatizada. No se cambió la presentación de Actividad para resolverlo dentro de este alcance. Las otras 15 pruebas de esa suite pasaron.

## Entorno y preservación

- Se reinició únicamente `hooklight-ai`.
- Entorno efectivo completo conservado: LOCAL, `local_safe`, Mailpit; worker de entregas deshabilitado.
- Grafana conserva ID de contenedor, fecha de inicio, configuración y hashes de todos sus archivos del checkout desde el respaldo inicial de instalación. No se reinició ni apagó.
- Producción intacta: no se hicieron conexiones ni operaciones remotas.
- No se activaron workflows ni se enviaron correos. No hubo stage, commit ni push; índice Git conservado.
- Se conservaron los cambios previos y los archivos concurrentes de la instalación de campañas, sin incorporarlos ni atribuirlos a Pendientes.

La validación automatizada acredita funcionamiento técnico. La aprobación visual de referencia fue dada por Martina antes de instalar; las capturas con fixtures no se presentan como una nueva aceptación manual.

## Evidencia privada

Directorio: `C:/Users/marti/.codex/visualizations/2026/10/22/01a16421-6dad-7df3-9855-9206663762ba/local-install/`.

Incluye `checkout-before/`, `runtime/runtime-before/`, `runtime/database-before-063.sql`, `runtime/backend.json`, `runtime/runtime-check.json`, `runtime/grouped-counts.json`, `runtime/served.json`, `ui/evidence.json`, capturas y comparación del índice. El respaldo y las lecturas privadas permanecen fuera del repositorio.

## Ajuste del buscador

El campo usa `type="search"`, `name="buscar-pendientes"` y `autocomplete="off"`. Escritura (`input`), cambio (`change`) y limpieza nativa (`search`) ejecutan el filtrado de la lista canónica completa, actualizan el contador y vuelven a la primera página. La URL del script de navegación se versionó para solicitar el recurso actualizado.

La prueba de teclado verifica tarjetas visibles por nombre de empresa y campaña, limpieza, restauración del filtro desde la URL y atributos del campo a 1440, 1024, 390 y 320 px, en ambos temas. Además, una prueba de navegador sobre el panel LOCAL instalado, con lecturas autenticadas, pasó de 20 resultados a 1 al escribir una empresa y volvió a 20 al borrar; sin errores JavaScript ni escrituras de negocio. Los dos assets sincronizados coinciden con el checkout, sin reiniciar la API, cambiar su configuración ni modificar Grafana. Evidencia privada: `../pending-search-fix/` respecto del directorio de instalación indicado arriba.
