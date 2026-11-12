# Campañas: grupos colapsables y pie explicativo

Los tres grupos permanecen visibles con su contador, incluso sin resultados. El encabezado completo se tiñe de verde (En curso), ámbar (En preparación) o gris (Cerradas), con fondo suave, borde lateral y chevron. Los colores se derivan de los tokens existentes en claro y oscuro.

Sin filtros, al entrar o recargar solo En curso está abierto. Al buscar o aplicar/quitar un filtro de organización/estado, se abren automáticamente todas las etapas con coincidencias y se cierran las que tienen cero resultados; sus contadores siguen visibles. También se aplica al restaurar filtros guardados. Si no hay resultados, quedan los tres grupos cerrados y se muestra un mensaje general. Al limpiar todos los filtros vuelve a abrirse únicamente En curso. El scroll interno se reinicia para mostrar el comienzo de las coincidencias, conservando el foco del buscador.

Cada grupo se abre o cierra manualmente mediante clic, Enter o Espacio; se pueden abrir varios a la vez. Cambiar el orden, el tamaño de página o la página de una etapa respeta la elección manual de apertura. La selección de filas y el scroll se conservan al cerrar y reabrir un grupo.

Cada etapa tiene tabla y scroll vertical/horizontal propios, con encabezados de columnas sticky dentro de su región. La altura máxima es `min(52dvh,430px)`. Cada grupo pagina de forma independiente: «Filas por grupo» fija un tamaño común (15 inicial, opciones 10/15/30/50), y Anterior/Siguiente solo aparece cuando ese grupo supera el tamaño elegido. Cambiar la página de una etapa no desplaza los resultados de otra. Se conservan selección y exportación entre grupos y páginas.

La consulta inicial obtiene los contadores y las filas de En curso. Las demás etapas cargan al abrirse, usando los filtros y permisos del endpoint existente. No se modifican API, métricas, eventos ni base de datos. Esto sustituye la paginación general de la versión anterior, que podía dejar etapas fuera de la página visible.

«Resultados: clics y aperturas sobre envíos confirmados ⓘ» queda debajo del conjunto completo como pie explicativo, con la explicación de aperturas inferidas por clic en su ayuda.

Validación sintética dentro del shell real: PASS en 1440/390 px, claro/oscuro; estado inicial, teclado, apertura independiente, carga/paginación por etapa, scroll real independiente, sticky, selección tras cerrar/reabrir, filtros, orden, búsqueda, CSV y descarte de respuesta tardía. Sin errores de JavaScript ni desbordamiento horizontal de página. Capturas revisadas en `outputs/campaigns-accordion/ui/`; sus fuentes remotas se sustituyen en la prueba. La revisión manual del usuario sigue pendiente.

Se respaldaron los tres assets previos en `/tmp/hooklight-campaign-accordion-backup` del contenedor activo y se sincronizaron HTML/CSS/JS sin reiniciar la API. Sus hashes SHA-256 por HTTP coinciden con el checkout. Índice Git preservado: `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`.

Ajuste posterior de apertura automática validado con la prueba UI sintética ampliada a 1440 y 390 px: organización con una sola campaña en preparación, filtro por Terminada, búsqueda de una campaña específica, restauración del filtro al recargar, cierre manual conservado al ordenar, limpieza y búsqueda sin coincidencias. PASS, junto con la regresión anterior. Evidencia en `outputs/campaigns-filter-reveal/ui/`, incluida la captura `1440-single-preparation.png`. Respaldo de los dos assets anteriores en `/tmp/hooklight-campaign-filter-reveal-backup`; HTML/JS publicados por HTTP coinciden con el checkout. Sin reinicio, cambios de datos ni del índice Git.
