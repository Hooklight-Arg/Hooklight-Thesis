# Actividad: fechas, filtros y paginación LOCAL

Se mejoró la sección Actividad en `operator-navigation.js`, con estilos acotados en `operator.css`.

- Eventos agrupados por día calendario del navegador: Hoy, Ayer, Hace N días hasta 14 días y fecha completa para los anteriores. El encabezado tiene la fecha completa en hover.
- Cada fila conserva ícono, verbo con color, nombre neutro y enlace al recurso. Muestra fecha y hora exactas con segundos, formato de 24 horas y zona horaria; se eliminó el relativo repetido del historial. Inicio conserva su presentación relativa.
- Filtros combinables por acción, organización y fechas Desde/Hasta inclusivas. Aplicar filtros valida el rango y Limpiar restablece los valores.
- Contador de resultados y paginación Anterior/Siguiente con 15, 30 o 50 eventos por página, rango visible y número de página. El contador sigue visible cuando hay una sola página o ningún resultado.

No se modificaron API, SQL, permisos, contratos ni eventos. La interfaz recorre los cursores existentes del endpoint canónico de Actividad en lotes de 100 antes de aplicar filtros y contar. Así se incluyen coincidencias de páginas posteriores. Los filtros y el cambio de página se resuelven sobre esa lectura y no hacen consultas adicionales. La carga inicial crece con el historial autorizado; muestra el progreso, descarta respuestas de rutas anteriores y permite reintentar si falla. No se presenta un resultado parcial como total. Se respetan los controles existentes de organizaciones de ensayo y archivadas.

## Validación

- 14 pruebas Node de navegación y presentación: PASS, incluidos días calendario alrededor de medianoche, combinación de filtros y límites de fecha inclusivos sin modificar eventos.
- Navegador con assets reales y 123 eventos sintéticos en dos páginas API: PASS en 1440, 390 y 320 px, temas claro y oscuro, sin errores JavaScript ni desborde horizontal. Se verificaron paginación, filtros sobre la segunda página, rango inválido, limpieza, cero resultados, fallo/reintento y respuesta tardía al cambiar de sección.
- Evidencia reproducible en `outputs/activity-history/validate-ui.cjs`, `browser-results.json` y capturas PNG. Son fixtures aislados; la aceptación visual manual de Martina es independiente.
- Endpoint LOCAL: comprobación de solo lectura PASS (5 eventos recientes y 84 históricos), sin cambiar datos. Worker observado deshabilitado; no se alteraron modo ni configuración.
- Se sincronizaron únicamente los assets JS/CSS del servicio LOCAL, sin reiniciarlo. SHA-256 de ambos assets servidos coincide con el checkout.

Se preservaron los cambios preexistentes del checkout y no se ejecutaron comandos de staging, commit o push.
