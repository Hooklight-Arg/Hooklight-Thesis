# Logos opcionales de organizaciones — LOCAL

El formulario institucional permite cargar PNG, JPG o WebP de hasta 2 MiB, con vista previa y botón Quitar logo. No exige logo para completar la solicitud. La revisión previa conserva la miniatura al recargar y al volver a editar.

El servidor comprueba el contenido real, el formato, el tamaño, la cantidad de píxeles y la ausencia de animación. Convierte a PNG de hasta 128 × 128 px y descarta comentarios, perfiles y EXIF. No acepta SVG ni imágenes externas por URL. Pillow queda fijado en requirements.

La miniatura se guarda en el documento inmutable de la solicitud. Recibir una solicitud no crea ni modifica una organización. Al aprobar y resolver explícitamente, el logo pasa a la empresa dentro de la misma transacción que vincula los datos institucionales. Al vincular una organización que ya tiene logo, conserva el existente; esto se informa en la revisión. La auditoría registra si el logo fue incorporado. Los reintentos conservan la misma resolución; las solicitudes sin logo mantienen el hash del contrato previo.

El directorio devuelve el logo mediante la lectura autenticada existente, bajo RLS y el alcance autorizado. Las tarjetas muestran logo o iniciales; no existe un endpoint público para descargar logos por identificador. Se conserva el fondo blanco del logo en ambos temas para respetar sus colores. No se cambiaron métricas, correos, campañas, permisos, Guard ni worker.

Migración aditiva: `project/sql/schema/051_add_optional_organization_logos.sql`. Agrega una columna opcional y una función acotada al administrador humano global que resuelve una solicitud. No modifica migraciones anteriores ni carga logos ficticios en la base real.

Validación:

- Pruebas de imágenes válidas, formato incorrecto, SVG/URL, tamaño/píxeles excesivos, animación y eliminación de metadatos.
- Base descartable: migración repetible, solicitud pendiente sin creación de organización, aprobación y vinculación, reintentos, conservación de logo existente, compatibilidad sin logo, aislamiento entre organizaciones y rechazo de actor técnico/sin autoridad.
- Playwright con identidades sintéticas: carga, rechazo, miniatura, quitar, revisión, recarga, edición, envío con/sin logo, escritorio 1440 px y móvil 390 px. También se verifican filtros, paginación y selección masiva del directorio. Las solicitudes se interceptan; no se envían datos a servicios externos.
- Migración LOCAL aplicada verificando que se preservan los datos originales de 79 tablas. Los logos existentes permanecen vacíos hasta una carga autorizada.
- Verificación HTTP de solo lectura de los recursos instalados y del contrato del directorio; worker desactivado.

Evidencia: `outputs/organization-logos/`. No sustituye la revisión visual de Martina.
