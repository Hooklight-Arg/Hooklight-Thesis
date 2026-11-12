# Ajuste de navegación del panel operativo

Corrección solicitada por Martina el 15 de octubre de 2026. Actualiza la presentación de Inicio y la navegación descritas en `PANEL_OPERADOR_BLOQUE_A_2026-10-15.md`; conserva ese documento y su evidencia histórica. La aceptación visual final sigue siendo de Martina.

- La barra lateral es la única navegación general. Se quitaron del HTML el menú superior, su buscador, el botón ☰ y el fondo del menú desplegable. La cabecera conserva identidad de producto, notificaciones, cuenta y salida.
- La lateral muestra enlaces planos, con íconos SVG del mismo tamaño y trazo. La navegación entre organización, campaña, correo y versión continúa desde las colecciones, las rutas, Volver y las pestañas del recurso. No se repiten enlaces contextuales ni un árbol dentro del menú.
- Hay un único acceso a Buscar, dentro de la lateral. Conserva las sugerencias y las rutas canónicas, el descarte de respuestas anteriores y el alcance del usuario.
- Los nombres son «Pruebas de envío», «Destinatarios autorizados» e «Historial de pruebas». Los títulos y las tarjetas de esas secciones usan los mismos nombres. Autorizar una dirección sigue siendo una operación diferente de ejecutar un envío.
- Inicio muestra un título sin ícono ni borde de foco, «+ Nuevo» y Pendientes. No muestra la raíz Hooklight de los breadcrumbs, filtros, accesos inferiores ni «Todo tranquilo». Cuando hay campañas activas muestra su cantidad mediante un enlace compacto; cuando no las hay, omite ese estado.
- Sin pendientes, muestra «No hay pendientes por revisar.» como texto breve. Conserva la fecha de actualización. La cola, su orden temporal, paginación, revisión exacta y comandos autorizados por organización mantienen su funcionamiento.
- Inicio usa el alcance habitual sin ensayos ni archivadas, sin heredar filtros ocultos elegidos en otras colecciones. Los filtros permanecen disponibles en esas colecciones.
- En escritorio, la lateral permanece a la izquierda. En móvil, la misma navegación se presenta en dos columnas encima del contenido, sin un segundo menú, modal ni bloqueo de foco. Se conserva el acceso «Saltar al contenido».

## Validación LOCAL

`api/tests/operator_post_manual_ui.cjs --home-only` valida Inicio con datos sintéticos en 1920, 1440 y 390 px: navegación única, un buscador, íconos uniformes, nombres, título, estado vacío compacto, pendientes mezclados, paginación, decisiones con contexto autorizado, estados inciertos y respuestas tardías. El mismo script sin esa opción valida búsqueda, edición de nombres, contenido e historial, creación explícita y roles en 1440 y 390 px. También pasaron las 13 pruebas de sesión y rutas.

Evidencia: `outputs/operator-sidebar-cleanup/home-final/` y `outputs/operator-sidebar-cleanup/regression/`. Las pruebas de navegador interceptan los endpoints y usan únicamente datos sintéticos; no generan operaciones reales ni envíos.

Solo se actualizan `operator.html`, `operator.css`, `operator.js` y `operator-navigation.js` en el servicio LOCAL existente. Las copias anteriores están en `outputs/operator-sidebar-cleanup/runtime-before/`. No se reconstruye la imagen ni se reinicia la API. Al recrear desde una imagen anterior habrá que construir con el código actualizado o volver a cargar los archivos. La comprobación HTTP de los archivos activos queda en `outputs/operator-sidebar-cleanup/runtime-verification.json`.

Para revisar: abrir `http://127.0.0.1:8010/operator/#/global`, recargar con Ctrl+F5 y comprobar la lateral, Buscar, Inicio y una campaña. No hay cambios de backend, base de datos, modo, permisos, worker, Guard, autorizaciones de ejecución ni envíos. Se conserva el índice Git, sin stage, commit ni push.
