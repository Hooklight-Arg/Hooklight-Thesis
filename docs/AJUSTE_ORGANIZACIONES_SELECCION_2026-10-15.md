# Organizaciones: selección explícita y presentación compacta

Ajuste solicitado: seis organizaciones por página, dos columnas en escritorio y una en móvil. El último resultado impar ocupa su fila completa. Las opciones de tamaño de página son 6, 12, 24 y 48. Se retiró la cifra adicional «organizaciones en total»; se conserva el conteo de resultados y la paginación.

El botón «Seleccionar» activa y desactiva las casillas, los controles de selección y las acciones existentes. Al salir se limpia la selección; cambiar de página conserva la selección mientras el modo siga activo. En ese modo se puede seleccionar desde toda la tarjeta. Fuera del modo, la tarjeta abre su organización. Los roles sin administración no reciben controles de selección. Se conservan las vistas previas, bloqueos y confirmaciones de las acciones existentes.

Hover y foco resaltan toda la tarjeta en ambos temas, corrigiendo la regla del tema oscuro que sobrescribía el borde. Las tarjetas no muestran la fecha de creación. Esta se consulta al expandir «Información de la organización» en su detalle, mediante el directorio autorizado existente, verificando el identificador resuelto y descartando respuestas de una sesión o ruta anterior. No se modifican backend, contratos, base de datos, permisos ni servicios.

Validación: 17 pruebas de rutas y sesión PASS; directorio en 1440 y 390 px PASS, incluyendo hover claro/oscuro, selección explícita, selección entre páginas, exclusiones, filtros, acciones con vista previa, reintento con la misma clave y roles de lectura. Regresión de navegación y detalle en ambos tamaños PASS, incluida la fecha consultada solo al abrir la información. Los navegadores usan endpoints interceptados y datos sintéticos; no se realizaron acciones de negocio reales.

Evidencia: `outputs/operator-organizations-compact/directory-final/` y `regression/`. Respaldo de los cuatro assets activos en `runtime-before-*`. Verificación de las respuestas HTTP en `runtime-verification.json`. Índice Git preservado, sin stage, commit ni push.

## Densidad y filtros progresivos

La corrección posterior reemplaza las dos columnas: seis tarjetas en dos filas de tres en escritorio; con más resultados y ancho suficiente se presentan cuatro por fila. Las filas incompletas distribuyen el ancho entre sus tarjetas. En móvil se muestran dos, y una en pantallas muy estrechas. Logo, nombre, sector, ubicación y contadores quedan centrados; se retiran de las tarjetas la clasificación y la etiqueta «Disponible». Los estados Archivada y En papelera siguen siendo visibles cuando corresponden. Se mantiene la selección explícita, los permisos, la fecha solo en la información y la paginación predeterminada de seis.

Título Organizaciones de 24 px y acción de creación compacta. El filtro inicial ocupa una fila con búsqueda, orden y botón Filtros. Los cinco criterios secundarios se despliegan a pedido. El botón indica su cantidad activa y las etiquetas permiten quitar uno sin borrar los demás; Limpiar aparece si hay cambios. El estado abierto se conserva al aplicar criterios, pero se cierra al cambiar de pantalla.

Validación con datos sintéticos: directorio en 1440 y 390 px, hover en ambos temas, tarjetas sin etiquetas retiradas, encabezado compacto, filtros inicialmente cerrados, aplicación y retiro individual de criterios, selección y vistas previas: PASS. Regresión de navegación y detalle en ambos tamaños: PASS. Evidencia en `outputs/operator-organizations-density/directory/` y `regression/`; respaldo de assets y comparación HTTP en esa misma carpeta. Sin cambios de backend ni operaciones de negocio reales.

## Presentación final como tabla

La referencia posterior reemplaza las tarjetas por una tabla con Organización, Sector, Campañas, Activas y Estado. Nombre y provincia se agrupan junto al logo; si no hay logo se conservan iniciales con un color estable. Las campañas activas se destacan en naranja y los ceros se atenúan. Disponible se muestra en la columna Estado, junto a Archivada o En papelera cuando corresponda; la clasificación y la fecha no se agregan a la tabla.

Se mantienen seis filas por página, filtros progresivos y selección explícita. Las casillas aparecen al activar Seleccionar, y las filas seleccionadas cambian de fondo. El nombre abre la organización; en modo selección, el nombre o la fila seleccionan su casilla. Se incluyen encabezados y nombre accesible de tabla. En móvil, el desplazamiento horizontal queda dentro de la tabla y permite conservar todas las columnas sin desbordar la página.

Validación con datos sintéticos en 1440 y 390 px: tabla, hover claro/oscuro, selección entre páginas, filtros, exclusiones, vistas previas, reintentos y roles de lectura PASS. Regresión de navegación, revisión y detalle PASS. Evidencia: `outputs/operator-organizations-table/directory-final/` y `regression/`; respaldos de los tres assets y comparación HTTP en la misma carpeta. Índice Git preservado. Sin cambios de backend, base, permisos ni operaciones reales de negocio.

## Distribución horizontal y apertura por fila

Columnas con proporciones estables: Organización 34 %, Sector 22 %, Campañas y Activas 12 % cada una, Estado 14 % y apertura 6 %. Al seleccionar, las casillas reciben 4,5 % del espacio de Organización. Contadores y estados se alinean con sus encabezados; cada fila termina con una flecha pequeña hacia la derecha, accesible por teclado, que abre su organización incluso en modo selección. Se conservan las filas compactas y el desplazamiento interno en móvil.

Validación con datos sintéticos: directorio y regresión de navegación en 1440 y 390 px PASS; flechas con destino correcto, apertura efectiva del detalle, columnas completas en escritorio, hover claro/oscuro, filtros y selección. Evidencia en `outputs/operator-organizations-table-alignment/directory/` y `regression/`; respaldo de los tres assets en `runtime-before/`. Sin operaciones reales de negocio.

## Orden y filtros en los encabezados

Se agregan Nombre Z–A y Campañas: mayor/menor cantidad, conservando A–Z y los órdenes por fecha. Sector, Activas y Estado se filtran desde un ícono pequeño junto a su encabezado. La nueva columna Terminadas cuenta únicamente campañas con `status='completed'`, y permite elegir con/sin terminadas. Los menús se dibujan sobre la tabla, admiten teclado y Escape, y permanecen dentro de la pantalla en móvil. Los criterios activos se destacan en naranja y como etiquetas removibles. Cada menú tiene Limpiar este filtro; Limpiar todo restablece búsqueda, orden y filtros. Arriba quedan Tipo y Provincia en el desplegable Filtros.

Los nuevos órdenes, conteos y filtros se calculan en el directorio autorizado antes de paginar, con desempate estable y el mismo alcance por rol. También se conservan en la selección de todos los resultados para la vista previa existente. No se agregan migraciones ni escrituras de negocio. Los encabezados permanecen accesibles cuando no hay coincidencias, para poder corregir el filtro desde allí.

Validación: 29 pruebas de API PASS, consultas PostgreSQL con tablas temporales y rollback PASS (incluyen borradores y canceladas excluidos de Terminadas, combinaciones y orden previo a paginación), directorio con datos sintéticos en 1440/390 px PASS y regresión de navegación PASS. Evidencia: `outputs/operator-organizations-column-filters/`; respaldo de los cuatro archivos activos en `runtime-before/`. Se reinició únicamente la API LOCAL, manteniendo modo, transporte, configuración de envíos y worker. Doce consultas HTTP autenticadas de solo lectura PASS; los tres assets servidos coinciden con sus fuentes. Índice Git preservado.
