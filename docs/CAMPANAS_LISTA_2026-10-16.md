# Campañas: lista agrupada por etapa

Actualización posterior: `CAMPANAS_GRUPOS_COLAPSABLES_2026-10-16.md` sustituye la tabla única y paginación general descritas abajo por tres grupos colapsables, con scroll/paginación independientes y explicación al pie. Al entrar, solo En curso está abierto.

Se reemplaza la colección de tarjetas de la ruta principal `#/campaigns` por una tabla con la misma escala de título, barra y controles de Organizaciones. El detalle de cada campaña conserva su ruta. La lista muestra Campaña (nombre, organización y sector), Participantes, Resultados, Estado y Fecha; incluye selección, acceso al detalle desde la fila y flecha, y encabezado fijo dentro del contenedor desplazable.

Orden de grupos permanente: En curso (`running`), En preparación (`draft`, `approved`, `scheduled`) y Cerradas (`completed`, `cancelled`). Los contadores muestran el total filtrado de cada etapa; cada página presenta los grupos que contiene. El orden se aplica dentro de cada etapa, antes de paginar. Más recientes y Más antiguas usan la fecha contextual que muestra la fila. Resultados permite ordenar por clics desde su encabezado y por aperturas desde el selector superior; al elegir aperturas, el encabezado invierte ese mismo orden. Participantes y Fecha también alternan ascendente/descendente desde el encabezado.

## Datos

- Participantes cuenta identidades individuales distintas, nunca correos, entregas, versiones ni usuarios estimados de casillas compartidas. En campañas con entregas y estado en curso/cerrado se usa la población de esas entregas. En preparación se usa la unión del conjunto de destinatarios más reciente de cada Email; si no existe ningún conjunto, se usa la nómina individual con consentimiento de la autorización vinculada. Un conjunto explícitamente vacío sigue siendo vacío. Las casillas compartidas quedan fuera de este número.
- Las tasas usan la misma población `accepted`, unidad `unique_recipients` y ventana temporal que las métricas canónicas B11 del detalle. Aperturas es la unión de evidencia `open` o `click` atribuible a esas entregas; clics conserva su propio numerador. Así aperturas ≥ clics sin duplicar destinatarios ni crear eventos. Repeticiones no inflan las tasas; clics de entregas sin aceptación, eventos fuera de período y eventos sin vínculo consistente no se agregan al numerador. Incluyen casillas compartidas como direcciones, según ese contrato; el texto de ayuda lo aclara. Véase `CORRECCION_APERTURAS_POR_CLIC_2026-10-16.md`.
- Sin denominador verificable, en preparación o cancelada, Resultados muestra `—`. Un 0% con denominador confirmado sí se muestra. No se presenta una tasa de reportes.
- Severidad visual de clics: menos de 10% verde, desde 10% hasta menos de 20% amarillo, desde 20% rojo. Es una escala de presentación; no modifica modelos ni métricas.
- Fecha: primer envío confirmado para En curso; si no existe, inicio registrado con etiqueta «iniciada», o `—` si tampoco existe. Programada usa inicio programado; Terminada usa cierre de resultados/finalización registrado; Cancelada usa desactivación registrada. Borrador/Aprobada y cancelaciones sin fecha de desactivación muestran creación con etiqueta «creada». No se inventan fechas de ejecución o cancelación. Formato visual en hora argentina.

## Filtros e interacción

Buscador por nombre/organización/sector y selector de Organización arriba; filtro múltiple de Estado mediante embudo en su encabezado, naranja al estar activo. Chips individuales y Borrar filtros. Quince filas por página inicialmente, opciones 10/15/30/50. Se conservan búsqueda, filtros, orden y paginación en la sesión de la pestaña, separados por identidad, rol y organización. La selección no se guarda y se limpia al cambiar filtros/orden/contexto; puede abarcar varias páginas. Su barra solo aparece con filas seleccionadas y permite exportar la selección en CSV y deseleccionar. Seleccionar/exportar no aprueba, programa ni activa campañas.

Inter y cifras tabulares; superficie, borde, sombra, hover, severidades y chips se resuelven con tokens en claro y oscuro. La tabla conserva desplazamiento horizontal en pantallas estrechas. Los enlaces y controles tienen etiquetas accesibles; el orden se comunica mediante `aria-sort`.

## Consulta y permisos

`GET /v1/operator/campaign-directory` es de solo lectura. Parte del inventario visible bajo RLS y la autoridad autenticada; para consultar evidencia cambia el contexto transaccional solo a organizaciones resueltas en ese inventario. No agrega políticas globales de destinatarios/eventos/entregas, tablas, migraciones ni permisos. La respuesta contiene agregados; no devuelve direcciones, destinatarios individuales, cuerpos ni secretos. Los filtros y órdenes admitidos se validan en FastAPI. Se descartan respuestas tardías al cambiar ruta/sesión.

## Validación LOCAL

- 50 pruebas Python PASS: nuevo contrato, lecturas canónicas y métricas B11; 12 pruebas de navegación Node PASS.
- Prueba UI sintética dentro del shell real, 1440 y 390 px, claro/oscuro: agrupación, seis estados, tasas/nulos/0% real, filtros múltiples, chips y borrado, búsqueda, organización, orden, paginación, selección entre páginas, CSV, preferencias, encabezado fijo tras scroll real, fila al detalle, hover, apertura/cierre del embudo y descarte de respuesta tardía. PASS, sin errores de JavaScript ni desbordamiento de página. Las fuentes remotas se sustituyen en esta prueba, por lo que las capturas usan la fuente de respaldo.
- SQL de producción ejercitado con relaciones sintéticas en una consulta de lectura: deduplicación entre entregas, casillas compartidas, clic sin aceptación, ventana temporal, conjunto vigente y cancelación. PASS, sin insertar datos.
- PostgreSQL/HTTP reales: las 15 campañas existentes coinciden con las tasas canónicas B11; tres membresías reales se mantienen dentro de su organización y rechazan alcance global. Los ocho órdenes responden. PASS.
- Las 77 tablas de negocio comprobadas conservan cantidad y hash de todas sus filas. Se excluyen la sincronización periódica del workbook y el registro de migraciones del control. No se aplicó ninguna migración.
- Se respaldaron los cuatro archivos existentes del runtime en `/tmp/hooklight-campaign-directory-backup`, se sincronizaron los seis archivos necesarios y se reinició únicamente `hooklight-ai`. El `main.py` previo coincidía con el checkout salvo las tres incorporaciones de esta tarea. HTML/CSS/JS servidos por HTTP coinciden byte a byte con las fuentes instaladas.
- Modo efectivo conservado: `local_live_test`; worker `false`. Sin acciones de envío, cambios de Guard ni operaciones de campaña. Checkout previo preservado; siguen siendo 95 archivos staged. No se realizó commit/push.

Evidencias: `outputs/operator-campaign-directory/{1440,390}-{dark,light}.png` y `result.json`. Reproducción: `api/tests/campaign_directory_ui.cjs`, `api/tests/test_campaign_directory.py` y `scripts/verify_campaign_directory_runtime.py`. Las capturas son sintéticas; la consulta real se verificó por HTTP. La aceptación visual manual de Martina queda pendiente.
