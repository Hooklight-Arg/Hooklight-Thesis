# Prompt A · UI instalada en LOCAL · 23/10/2026

Panel: http://127.0.0.1:8010/operator/#/metrics
Galería: `outputs/prompt-a-local-20261023/capturas.html`.

## Resultado

Los arreglos de `ui-candidate-20261023` ya estaban instalados. Se verificó igualdad con el candidato, normalizando únicamente los finales de línea y quitando su aviso exclusivo de revisión. Se conservaron buscadores en vivo de Actividad y Pendientes, ancho de Actividad de 1200 px, ícono y paginación 15/25/50 de Pendientes, retorno a la lista de origen con filtros/página y legibilidad claro/oscuro.

Se instalaron cuatro assets de UI: `operator-navigation.js`, `operator-metrics.js`, `operator-metrics.css` y `operator.html`. El banner muestra exactamente `MODO: ENVÍOS A MAILPIT` o `MODO: ENVÍOS REALES A MAILGUN`, según `email_transport` de `/health/ready`; la consulta y la presentación no cambian el transporte. Ante respuesta desconocida conserva la advertencia de transporte sin confirmar.

Métricas integra las tres tarjetas del mockup recibido: etapas azul/ámbar/rojo, tarjetas de apertura y clic, dona con porcentaje rojo dentro del aro y explicación lateral, ranking con track oscuro redondeado de 150 × 22 px, relleno de color y porcentaje a la derecha, tooltips y líneas en humano. Conserva filtros, cohortes, tablas, mapa y detalle técnico. Los colores del ranking siguen los ejemplos del HTML como recurso visual, sin definir nuevos umbrales normativos. Su escala visual sigue el mockup, se amplía cuando la selección supera 50%, se explicita en el subtítulo y conserva una marca mínima para 0%. Las tasas provienen de la API; 56% es el ejemplo del mockup. En la cohorte actual hay 8 enviados, 7 abiertos y 7 clics: apertura/clic 87,5%, efectividad 100%.

Los estilos se integraron en `operator-metrics.css`, ya servido por la API. No se agregó una ruta backend. El primer intento de servir un CSS separado recibió 404 y revirtió sus cambios; se eliminó el archivo no servido antes de completar la instalación. Los avisos y el bootstrap del prototipo no se instalaron.

## Persistencia y preservación

Imagen sin descargas ni red: `hooklight-local-ui-prompt-a:20261023`. Se actualizaron únicamente `image` y `build` en los perfiles privados `mailpit`, `mailgun` y `active`, preservando todas sus demás propiedades. Los assets se copiaron al contenedor actual sin reiniciarlo. La nueva imagen conserva los archivos actuales de la API y se seleccionará al recrear el servicio.

Se verificaron 253 archivos de la aplicación instalada contra el contexto de la imagen. Solo difieren del respaldo los cuatro assets indicados. SHA-256 coincide entre checkout, HTTP y contexto de imagen. Los IDs, fechas de inicio, configuración y montajes de todos los servicios permanecen iguales; también los archivos de Grafana, Compose, `.env` y el índice de Git. Los respaldos privados quedan en `outputs/prompt-a-local-20261023/before/`.

## Validación

- 24 pruebas unitarias de navegación, cola y métricas aprobadas. El test de porcentajes se ajustó al formato visual del mockup, sin ceros decimales forzados.
- Seis recorridos de retorno: las cinco listas y Actividad → solicitud → organización; conserva historial, filtros y página.
- Búsquedas incrementales y limpieza inmediata; ancho, ícono y selector de paginación comprobados.
- Porcentajes reconciliados con API; número dentro del aro; colores de etapa; track y porcentaje a la derecha; tooltip de detalle.
- 26 capturas de escritorio y móvil 390/320, claro/oscuro; sin desborde horizontal.
- Banner Mailpit comprobado con transporte real LOCAL; banner Mailgun con respuesta simulada exclusivamente en navegador. La prueba de estado desconocido y recuperación a Mailpit pasó. No se cambió el transporte para probar.
- Sin errores JavaScript ni escrituras de negocio durante QA. Sin reinicios, envíos externos ni acciones de producción. Grafana sin cambios.

Evidencia: `installation.json`, `qa/installed-validation.json`, `qa/metrics-verification.json`, `qa/banner-verification.json` y `final-preservation.json` dentro de `outputs/prompt-a-local-20261023/`.
