# Inicio del operador: tipografía, tarjetas y actividad

Implementación de las cuatro tandas solicitadas el 15/10/2026 sobre `operator.html`, `operator.css` y `operator-navigation.js`.

- Inter desde Google Fonts, con `display=swap`, alternativas locales y cuerpo de 16 px. Tokens de tipografía, espaciado y radios.
- Tarjetas blancas parejas en grilla `auto-fit`, borde, sombra, hover y foco existente. Organizaciones y campañas activas muestran primero el número de 34 px, peso 800 y cifras tabulares; el cero usa un color atenuado. Solicitudes, Métricas y Destinatarios conservan sus descripciones: las lecturas disponibles no proporcionan totales equivalentes para esos atajos.
- Título Inicio de 24 px, tira de resumen calculada con las lecturas existentes y vacío de Pendientes con borde punteado y tilde verde. La tira distingue pendientes de ausencia de pendientes.
- Indicador lateral activo con `var(--orange)`. En Inicio, contadores laterales de organizaciones, campañas totales y pendientes. Los pendientes muestran `+` mientras queda una página sin leer; los contadores se limpian al reconstruir la navegación para evitar arrastrar datos entre contextos.
- Actividad reciente consulta `/v1/operator/resources/activity` con el alcance habitual de Inicio, sin ensayos ni archivadas y límite de cinco registros. Tiene enlace al historial, vacío, carga, error y reintento; una respuesta tardía no cambia la nueva pantalla. Los íconos usan verde para creaciones, azul para otras operaciones y amarillo para decisiones sobre contenido.

## Validación

- 14 pruebas de rutas y sesión: PASS.
- Inicio en 1920, 1440 y 390 px: PASS. Incluye cifras reales de las fixtures, ceros, orden, contadores parciales, pendientes con revisión, actividad, enlaces, vacío, respuesta inválida con reintento y respuestas tardías. Capturas revisadas en escritorio y móvil; sin desborde horizontal.
- Regresión en 1440 y 390 px: PASS. Búsqueda, navegación, directorio de organizaciones, contenido e historial, decisiones por versión, creación explícita y roles. Se actualizó el arnés existente para el directorio actual y se corrigió una espera que consultaba un nodo durante su reemplazo.
- Los navegadores usan datos sintéticos e interceptan Google Fonts con una hoja vacía: verifican layout y alternativas locales, no la descarga real de Inter. La apariencia final con Inter requiere revisión visual LOCAL.
- Sintaxis JavaScript y `git diff --check`: PASS. Índice Git preservado: `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`.

Evidencia: `outputs/operator-home-type/home-final/`, `outputs/operator-home-type/regression-final/` y `outputs/operator-home-type/runtime-verification.json`.

Se respaldaron los tres assets activos en `outputs/operator-home-type/runtime-before-*` y se copiaron al contenedor LOCAL existente. Sus respuestas HTTP coinciden por SHA-256 con el workspace. El HTML se sirve en `/operator/`; CSS y JavaScript en `/operator/operator.css` y `/operator/operator-navigation.js`. No se reiniciaron servicios ni se modificaron backend, base, permisos o modos. Sin stage, commit ni push.

Revisión manual: `http://127.0.0.1:8010/operator/#/global`, con Ctrl+F5. La validación sintética no sustituye la aceptación visual de Martina.

## Corrección según capturas: oscuro y opción clara

La referencia enviada después de la primera implementación reemplaza la grilla de cinco columnas: ahora se presentan dos columnas, con tarjetas de 142 px, cifras de 44 px, eyebrow Inicio, saludo y descripción. Resumen debajo de las tarjetas, título de Pendientes con subtítulo y línea, vacío explicativo y actividad integrada en un solo panel con separadores, fechas relativas y enlace inferior.

Oscuro por defecto; botón pequeño sol/luna en el header. El inicio de `operator-navigation.js`, cargado en el head, aplica la preferencia antes de la hoja de estilos y la conserva en `localStorage`; sincroniza otras pestañas y funciona si el almacenamiento no está disponible. Reutiliza un asset que la API ya sirve. El tema es independiente de identidad y permisos. Los menús, formularios, tablas y directorio comparten la paleta oscura; los documentos de correo en iframe conservan su propia apariencia.

Solicitudes muestra el conteo de solicitudes institucionales e intakes en los pendientes recibidos. Mientras queda paginación se muestra un mínimo confirmado con `+`, o `—` si todavía no se confirmó ninguna. No se usa un cero como total de una página parcial. Campañas muestra campañas activas tanto en el atajo como en el contador lateral.

El saludo usa el nombre personal si el objeto de sesión lo aporta; el contrato actual solamente incluye correo, organización, rol y capacidad de análisis, por lo que su alternativa es «Buen día». No se inventa un nombre a partir del correo. La última prueba no muestra una hora relativa porque el endpoint actual de pruebas no incluye fechas. Los nombres, cantidades y eventos de las imágenes son ejemplos visuales, no datos para copiar al producto.

### Ajuste de densidad, alertas y claridad de actividad

La última distribución reemplaza las dos columnas: tres indicadores compactos en la primera fila y dos accesos en la segunda, llenando todo el ancho sin una tarjeta aislada. Se conservan los tamaños pequeños y los temas claro/oscuro. Se retiró la explicación larga del vacío de Pendientes.

El resumen permanece oculto si no hay pendientes; muestra advertencia amarilla para revisión o reserva pendiente y roja para envíos con resultado incierto (`failed_or_uncertain` o `accepted_unconfirmed`). La alerta enlaza a Pendientes y no repite los contadores de organizaciones y campañas.

Actividad reciente traduce los eventos reales, incluyendo generación, edición, aprobación, rechazo, destinatarios, selección y programación. Cada fila muestra acción, recurso, empresa y versión o campaña cuando están disponibles. Los íconos corresponden a la acción. El texto se basa en la acción auditada, no en el estado actual del recurso, y no presenta autorización, selección o activación como entrega completada. No se agregó información al backend ni se expusieron identidades de actores. Se verificaron los nombres de acciones existentes mediante una consulta agregada de solo lectura a la base LOCAL.

Validación: 17 pruebas de rutas, sesión y semántica de eventos PASS; navegador con datos sintéticos en 1920, 1440 y 390 px PASS, incluyendo grilla, alerta amarilla, alerta roja, ausencia de alerta, actividad explicada, íconos, enlaces, estados vacíos, errores, paginación y descarte de respuestas tardías. Evidencia: `outputs/operator-home-density/home-final/`. Los tres assets previos se respaldan en `outputs/operator-home-density/runtime-before-*`; la verificación HTTP se conserva en `runtime-verification.json`. Índice Git preservado.

Validación de la corrección: 14 pruebas unitarias PASS; Inicio en 1920, 1440 y 390 px PASS, con alternancia, iconos, persistencia después de recargar y ausencia de operaciones de dominio por cambio de tema; regresión completa de navegación, revisión y roles en 1440 y 390 px PASS. Datos sintéticos, fuentes externas interceptadas; revisadas capturas claras y oscuras. Evidencia en `outputs/operator-home-reference/home-final/` y `outputs/operator-home-reference/regression/`. El índice Git mantiene el mismo hash. Se respaldaron los assets activos y se actualizaron los tres archivos de presentación en LOCAL.
