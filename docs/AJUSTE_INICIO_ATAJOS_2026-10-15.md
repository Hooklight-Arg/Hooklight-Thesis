# Inicio: buscador, atajos y fecha de actualización

Ajuste solicitado por Martina después de la simplificación de la barra lateral. Actualiza la presentación descrita en `AJUSTE_NAVEGACION_PANEL_2026-10-15.md`, conservando su evidencia anterior.

- Buscador único, visible y ancho en el centro del header. El header mide 56 px en escritorio; en móvil el campo ocupa una segunda fila para conservar un tamaño legible. La página de resultados reutiliza este campo.
- Inicio es el primer enlace lateral, antes de Gestión. La fecha de la última lectura correcta de Inicio se muestra al pie de la lateral, en hora de Buenos Aires. No aparece debajo de Pendientes ni se reemplaza por la hora del navegador.
- Título Inicio y acción «+ Nuevo» alineados, con menos espacio y tamaños ajustados. Se quitó la flecha; el menú conserva sus opciones y controles de teclado.
- Cinco tarjetas antes de Pendientes: Organizaciones, Campañas, Solicitudes, Métricas y Destinatarios. Tienen flecha discreta, hover y foco de teclado. En móvil se distribuyen en dos columnas.
- Organizaciones muestra `summary.counts.organization`; Campañas muestra `summary.campaign_states.active`. Los valores proceden de la lectura canónica existente, con el alcance habitual de Inicio, sin ensayos ni archivadas. No se cuentan páginas ni se inventa un cero si falta un contador válido.
- Métricas (`#/metrics`) presenta las campañas accesibles con enlaces a sus resultados e informe; Destinatarios (`#/recipients`) presenta las organizaciones accesibles con enlaces a sus participantes. Son selectores de lectura que reutilizan las colecciones y rutas existentes. No agregan métricas globales ni mezclan destinatarios de organizaciones distintas. La vista de destinatarios conserva el requisito de rol interno.

Solo se modifican tres assets: `operator.html`, `operator.css` y `operator-navigation.js`. No se cambia el backend, la base, los permisos, la sesión, el modo ni la ejecución de correos.

Validación: Inicio en 1920, 1440 y 390 px; header, posición de la fecha, orden lateral, cinco tarjetas, hover, contadores, destinos, menú Nuevo, pendientes, revisión autorizada y respuestas tardías. Regresión en 1440 y 390 px de búsqueda y resultados con un campo único, nombres, revisiones, historial, creación explícita y roles. Pasaron 14 pruebas unitarias de rutas y sesión. Los navegadores usan endpoints interceptados y datos sintéticos.

Evidencia: `outputs/operator-home-shortcuts/home/`, `outputs/operator-home-shortcuts/regression-final/` y `outputs/operator-home-shortcuts/runtime-verification.json`. Respaldo de los tres archivos activos previos: `outputs/operator-home-shortcuts/runtime-before/`. La validación técnica no reemplaza la revisión visual de Martina.

Los assets se cargan en el contenedor LOCAL existente sin reiniciar la API ni reconstruir la imagen. Recrear el contenedor desde una imagen anterior requiere construir con el código actualizado o volver a cargar los assets. Se preserva el índice Git, sin stage, commit ni push.

Para revisar: abrir `http://127.0.0.1:8010/operator/#/global` y recargar con Ctrl+F5.
