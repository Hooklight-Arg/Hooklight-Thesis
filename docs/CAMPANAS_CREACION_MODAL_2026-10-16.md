# Campañas: encabezados centrados y creación en un único modal

Los títulos de todas las columnas de las tablas de Campañas se centran. Las celdas de datos conservan su alineación.

«Nueva campaña» reutiliza el formato visual de «Nueva organización»: modal de 600 px máximo, campos con asterisco, controles compactos, estado de completitud y acciones al pie. El usuario busca y elige una organización; ese mismo recuadro muestra la organización seleccionada, el nombre de campaña y la autorización institucional. «Cambiar» permite volver a elegir la organización dentro del modal. El período, dificultad, objetivo y sistemas de la autorización se presentan como contexto, sin convertirlos en campos editables que puedan alterar el consentimiento.

No cambia la ruta al seleccionar organización. La navegación al detalle ocurre únicamente después de la respuesta exitosa de «Crear campaña». Al entrar desde una organización, esta aparece preseleccionada en el mismo modal; el formulario inline anterior deja de abrirse para estos accesos.

La creación consume el contrato B03 existente: `name`, `authorization_id`, `idempotency_key`. El borrador permanece desactivado; no se genera contenido, aprueba, selecciona, programa ni envía. La autorización se elige expresamente. Sin autorización vigente, Crear está deshabilitado. Los endpoints y permisos del backend permanecen sin cambios.

Para consultar opciones y crear desde el listado global se obtiene un token de organización mediante el endpoint existente y se usa como `authorizationToken` exclusivamente dentro del modal. No reemplaza el token ni el contexto de la sesión principal. Se comprueba que el contexto y las opciones correspondan a la organización elegida. Los tokens temporales se conservan solo en memoria y se descartan al cerrar.

Se conserva la clave de operación pendiente por usuario/organización, compatible con el alta previa. Ante respuesta incierta se bloquean cambios en nombre/autorización y se permite reintentar la misma creación, incluso después de cerrar o recargar. Los rechazos definitivos permiten editar. Respuestas tardías de otra organización o sesión no sobrescriben el formulario. El modal no se puede cancelar mientras la petición de creación está en curso.

## Validación LOCAL

- 31 pruebas Python del contrato contextual y permisos PASS; 12 pruebas Node de navegación PASS.
- Prueba UI nueva con shell real y API sintética: PASS en 1440/390 px, claro/oscuro. Verifica títulos centrados, selección y formulario en el mismo modal, token principal intacto, campos requeridos, paso al detalle después de crear, organización sin consentimiento, carga fallida y reintento, autorización revocada, respuesta perdida y recuperación sin duplicados, descarte de respuesta tardía y acceso desde organización preseleccionada. No se crean campañas reales.
- Regresión del directorio de Campañas PASS en ambos anchos: apertura automática por filtros, grupos, scroll/paginación independientes, selección/exportación, encabezados sticky y enlaces.
- Capturas del modal revisadas, sin desbordamiento horizontal: `outputs/campaign-create-dialog/ui/{1440,390}-{dark,light}-form.png`. Las fuentes remotas se sustituyen en la prueba. La aceptación manual del usuario queda pendiente.
- Se sincronizaron cinco assets (HTML, CSS, `campaign-create.js`, `operator-navigation.js`, `operator.js`) en el contenedor LOCAL, con respaldo en `/tmp/hooklight-campaign-create-dialog-backup`. Sus hashes por HTTP coinciden con el checkout. Sin reinicio de API, escrituras de datos, cambios de modo/worker/Guard ni acciones de proveedor.
- Índice Git preservado: SHA-256 `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`. Sin stage, commit ni push.
