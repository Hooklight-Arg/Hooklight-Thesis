# Organizaciones: directorio, filtros y acciones

Implementado en LOCAL por pedido de Martina: tarjetas compactas alineadas con Inicio, filtros combinables y selección individual, por página o de todos los resultados del filtro. La aceptación visual final sigue pendiente de su revisión.

## Presentación y búsqueda

- Cabecera compacta con título y «+ Nueva organización», sin icono grande ni elementos de navegación duplicados.
- Tarjetas con nombre, tipo registrado, sector, provincia, cantidad de campañas, cantidad activa, estado y fecha de creación. Los datos ausentes no se deducen del nombre ni del orden de los registros.
- Búsqueda por nombre; tipo, sector, provincia, campañas activas y estado (disponibles, archivadas, papelera o todos); orden A–Z, más recientes o más antiguas. «Borrar filtros» restablece la consulta y limpia la selección.
- 25 resultados por página por defecto; opciones 10, 25, 50 y 100. Se muestran coincidencias, total accesible al usuario, rango visible y número de página. El total incluye disponibles, archivadas y papelera; excluye las retiradas definitivamente del panel.
- La selección se conserva entre páginas de la misma consulta. Después de seleccionar todos los resultados, se pueden desmarcar tarjetas o páginas sin perder las demás selecciones: las exclusiones también se resuelven en el servidor. Al cambiar filtros se limpia para evitar aplicar acciones sobre una consulta anterior. Las acciones aparecen cuando hay selección.

## Acciones y significado de Eliminar

- Archivar conserva la organización y su información; restaurar vuelve a dejarla disponible.
- Mover a papelera es recuperable y conserva campañas, participantes y evidencia histórica.
- «Eliminar definitivamente del panel» requiere que ya esté en papelera y no tenga dependencias de negocio (incluidos usuarios vinculados, campañas, solicitudes o participantes). La organización deja de estar disponible y no admite restauración desde el panel. **No es un DELETE físico ni un borrado de auditoría:** la identidad técnica, los recibos de creación y los registros de auditoría/clasificación se conservan.
- Las acciones que retiran organizaciones se bloquean si tienen campañas activas, campañas en ejecución o pruebas habilitadas/reservadas/inciertas que requieren atención. No equivalen a cancelar campañas ni a autorizar envíos.
- La vista previa lista los nombres y bloqueos, y exige motivo y confirmación. Un bloqueo impide aplicar todo el lote; no hay resultados parciales silenciosos.
- «Seleccionar todos los resultados» resuelve la consulta en el servidor y congela identidades, nombres y versiones. Máximo 1000 por operación; se debe acotar la consulta si excede ese límite.
- La vista previa firmada dura cinco minutos y queda ligada al administrador humano. Al ejecutar se revalidan autoridad, versiones, nombres, estados y dependencias, con una transacción atómica. Un reintento conserva la clave de idempotencia y no duplica cambios; el recibo se consulta antes de rechazar una repetición por vencimiento.

## Backend y datos

Migración incremental `050_create_organization_directory_actions.sql`: agrega únicamente `deleted_at` y `purged_at` al estado lateral de clasificación y una tabla de recibos con FORCE RLS y sin permisos directos del runtime. Las funciones privilegiadas fijan search_path y validan actor, contexto GLOBAL y token humano. No se modifica ninguna FK ni se agrega cascada de eliminación.

`organization_directory.py` implementa lecturas con el alcance existente de RLS y comandos explícitos. La lectura canónica oculta organizaciones en papelera o retiradas del panel. Los comandos requieren administrador humano en GLOBAL; los demás roles conservan el directorio de su organización sin selección ni acciones administrativas.

La migración LOCAL comparó las columnas originales de las **78 tablas existentes** antes y después: no hubo cambios de datos. No se archivó, eliminó ni restauró ninguna organización real durante la implementación. La comprobación instalada fue de solo lectura.

## Verificación

- 107 pruebas de API, autenticación, lecturas canónicas y seguridad aprobadas.
- Base descartable con esquema LOCAL y solo datos sintéticos: filtros, total, paginación, roles, bloqueo por actividad, papelera, restauración, retiro definitivo del panel, conservación de evidencia, reintentos, versión vencida y campaña activada después de la vista previa. La base descartable se elimina al terminar.
- Navegador en 1440 y 390 px: filtros combinados, antigüedad, tamaños de página, selección entre páginas y de todos los resultados, confirmaciones, bloqueos, respuesta perdida y reintento con la misma clave; usuarios de solo lectura sin acciones administrativas. Fuentes externas simuladas, sin tráfico externo ni operaciones reales.
- Regresión de búsqueda, Inicio, campañas, correos, revisiones, creación explícita y roles en escritorio y móvil.
- Endpoint LOCAL verificado por HTTP con lecturas autorizadas; no se guardan ni imprimen tokens. Evidencia en `outputs/organization-directory/`: `migration-verification.json`, `runtime-verification.json`, `ui-final/` y `regression/`.

Los archivos se cargaron selectivamente en el contenedor LOCAL y se reinició solo la API. No se reconstruyó la imagen. Se conservaron los cambios recientes de tipografía, el modo, el worker deshabilitado, la sesión de 20 minutos y el índice Git, sin stage, commit ni push. Recrear desde una imagen anterior requiere construir con estos archivos o volver a cargarlos.

Para revisar: `http://127.0.0.1:8010/operator/#/organizations`, Ctrl+F5. La funcionalidad queda disponible; las acciones requieren selección y confirmación explícitas dentro del panel.
