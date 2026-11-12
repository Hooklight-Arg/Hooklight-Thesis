## Docker: pruebas, instalación y limpieza

### Pruebas
- Todos los contenedores nuevos de prueba se crean con Docker Compose dentro del proyecto hooklight-pruebas: docker compose -p hooklight-pruebas.
- Los servicios de prueba llevan el nombre del cambio adelante (por ejemplo exportar-cerebro), para que dos pruebas no se pisen. Nunca usar --remove-orphans.
- Los contenedores de prueba llevan nombres en español: hooklight-prueba-<cambio>-pantalla, -cerebro, -puerta y -base.
- El Compose de pruebas contiene únicamente servicios de prueba. Nunca incluir en hooklight-pruebas servicios, contenedores ni volúmenes del Hooklight real o del kit de defensa.
- Las pruebas usan su propia base y sus propios volúmenes. Para armar la base de prueba se puede leer postgres (pg_dump o SQL de solo lectura). Nunca ejecutar tests ni seeds contra postgres, ni usar phishing-simulation_postgres_data para pruebas.
- Para tareas sueltas: docker compose -p hooklight-pruebas run --rm <servicio>.
- Los contenedores de hooklight-pruebas se pueden detener libremente.

### Instalar un cambio (solo con OK explícito de Martina)
1. Backup de la base: pg_dump de hooklight_app a ./backup/, verificado con pg_restore --list.
2. Guardar el respaldo como IMAGEN, no como contenedor: etiquetar la imagen actual de hooklight-ai como `hooklight-respaldo-antes-de-<cambio en español>` y guardar su docker inspect en `tesis\respaldos\` dentro de la carpeta del backup de Docker: buscá la carpeta que contiene el archivo BACKUP-DOCKER.txt dentro de C:\Users\marti y en la unidad de Google Drive. Si aparece una copia en Google Drive y otra fuera de Google Drive, usá la que está fuera de Google Drive (la de Drive es solo el respaldo en la nube). Preguntale a Martina solo si hay más de una fuera de Google Drive. Si no encontrás el marcador, frená antes de guardar nada. No dejar contenedores viejos con las etiquetas de Compose del servicio hooklight-ai, porque Compose los borra al recrear el servicio.
3. Si el cambio necesita migraciones, aplicarlas sobre postgres en este paso. Nunca seeds.
4. Reemplazar hooklight-ai con la imagen nueva. postgres nunca se detiene ni se recrea.
5. Verificar con SQL de solo lectura que siga aplicado defense-seed-20261106-v1 y estén las 25 campañas de defensa.

### Limpieza después de instalar
- Mostrarle a Martina lo que sobró: contenedores de prueba de ese cambio, su base y volumen, la imagen candidate y los respaldos anteriores.
- Conservar siempre las dos imágenes hooklight-respaldo-* más recientes. Las más viejas se borran solas, sin pedir OK, por ID y sin -f, salvo que las use algún contenedor. Avisarle a Martina en el resumen final cuáles se borraron.
- Borrar únicamente por nombre o ID explícito, sin forzar.
- Prohibidos docker system, container, image, volume y network prune, docker compose down (con o sin volúmenes) y --remove-orphans. La caché de build se limpia solo con docker builder prune y con OK de Martina.
- Durante una limpieza, si un comando falla o aparecen contenedores que no creó esta misma tarea, frenar y avisarle a Martina.
- Después de una limpieza, verificar con SQL de solo lectura el seed de la defensa (25 campañas).

### Actualizar el auxilio

Cuando Martina confirme que un cambio instalado anda bien, actualizá el grupo hooklight-auxilio. La imagen de aplicación del auxilio se llama `hooklight-auxilio:<fecha>`.

1. Hacé un dump verificado de hooklight_app del postgres principal.
2. Restauralo en un volumen nuevo llamado hooklight-auxilio-base-datos-<fecha> para hooklight-auxilio-base. Conservá el volumen anterior durante la prueba.
3. Etiquetá la imagen nueva como `hooklight-auxilio:<fecha>` y apuntá `hooklight-auxilio-cerebro` a esa imagen en el Compose.
4. Configurá n8n y la redirección del operador igual que en el Hooklight principal. Prendé el kit, comprobá que `/health/ready` responda HTTP 200 y verificá que la base tenga el seed y las 25 campañas. Apagá el kit al terminar la prueba. Si `/health/ready` no devuelve 200, no des la actualización por terminada y avisale a Martina.
5. Recién ahí borrá el volumen anterior del auxilio, por ID y sin -f.
6. Actualizá tesis\auxilio\README.md con la fecha de la versión.

Si algo falla, volvé a dejar el volumen y la imagen anteriores y avisale a Martina. Nunca actualizar el auxilio sin esa confirmación de Martina.

### Nunca
- Tocar el grupo hooklight-auxilio ni sus volúmenes sin OK de Martina, salvo en la sección Actualizar el auxilio.
- Borrar las dos imágenes hooklight-respaldo-* más recientes.
- Borrar ni recrear postgres, phishing-simulation_postgres_data, el kit hooklight-auxilio-* ni la imagen instalada actual.
- Detener o recrear contenedores del Hooklight real, salvo el reemplazo de hooklight-ai al instalar un cambio aprobado.
- Renombrar contenedores existentes ni recrearlos para cambiarles el grupo.
