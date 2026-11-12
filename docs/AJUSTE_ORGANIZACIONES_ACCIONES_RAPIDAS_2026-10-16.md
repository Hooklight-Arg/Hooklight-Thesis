# Organizaciones: campañas y acciones rápidas

Los indicadores de campañas en preparación, en curso, finalizadas y canceladas abren una ventana compacta con las campañas de esa organización y etapa. Cada campaña muestra nombre, estado y enlace directo. La ventana tiene X, Escape, fondo desenfocado, paginación y reintento; descarta respuestas tardías tras cerrarla o cambiar de contexto. Su endpoint es de solo lectura, conserva el cursor autorizado y RLS existentes, limita resultados y rechaza consultas ajenas al contexto de organización. Las organizaciones en papelera no exponen campañas.

El estado inicial del directorio es Todos, tanto en interfaz como en API. Se migra la preferencia inicial anterior; los filtros elegidos posteriormente siguen recordándose. El servidor ordena disponibles, archivadas y papelera antes de paginar, respetando el orden elegido dentro de cada grupo. Las filas archivadas están atenuadas y sus avatares en escala de grises. Un administrador humano global dispone de Restaurar (verde) y Eliminar (rojo) en cada fila archivada o en papelera.

Eliminar ofrece papelera o eliminación definitiva y luego reutiliza la vista previa, motivo, confirmación explícita, bloqueos e idempotencia existentes. La eliminación definitiva continúa exigiendo papelera previa y ausencia de información de negocio asociada. No se reduce ninguna condición de seguridad. Activar o cambiar la selección conserva los desplazamientos vertical y horizontal de la tabla y de la página.

Se unifica el estado de campaña completada como Finalizada y se resalta Salir en rojo en modo oscuro. No se cambian enums ni recibos históricos.

Validación: 47 pruebas unitarias/API PASS; PostgreSQL con tablas temporales y rollback PASS, incluyendo prioridad de archivadas en todos los órdenes, paginación de etapas y rechazo de papelera. Navegador con datos simulados en 1440 y 390 px PASS: ventana, X y blur, respuestas tardías, navegación canónica, acciones rápidas, reconfirmación y preservación de scroll. También pasan las regresiones de directorio y navegación/perfil. Evidencias en `outputs/operator-organizations-quick-actions/`.

Se respaldaron los cinco archivos activos en `runtime-before/`. API LOCAL activada con reinicio del servicio hooklight-ai únicamente. Verificación autenticada de 20 consultas de solo lectura PASS; cuatro assets servidos coinciden por SHA-256 con el checkout. Worker desactivado e índice Git conservado. Sin migraciones, envíos ni acciones de restauración o eliminación sobre organizaciones reales durante la validación.
