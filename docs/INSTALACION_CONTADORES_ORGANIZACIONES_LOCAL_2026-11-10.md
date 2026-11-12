# Instalación LOCAL · contadores de Organizaciones · 10/11/2026

**INSTALLED_LOCAL_VERIFIED.** Instalación autorizada por el usuario después de revisar el candidato.

Imagen activa: `hooklight-local-organization-counts:20261110-reviewed` (`sha256:382a16f33bcaa7081744a412e2ba5ddbedd700479216003f02e06f913d865082`). API e interfaz verificadas directamente en <http://127.0.0.1:8010/operator/#/organizations>.

## Resultado confirmado en LOCAL

- 14 resultados, 14 filas disponibles y 14 en la insignia de Organizaciones, coherentes con Inicio.
- 15 por página: «Mostrando 1–14 de 14 resultados», «Página 1 de 1», Anterior/Siguiente deshabilitados.
- 10 por página: 10 filas en la primera página y 4 en la segunda, sin tercera página.
- Papelera: 16 filas recuperables; Archivadas: 0, con respuesta válida y estado vacío. Los 16 seed están en Papelera, como antes de esta instalación. Seleccionar los tres estados muestra 30; la insignia permanece en 14.
- Búsqueda sin resultados, limpiar filtros y recuperación de la página 2 guardada por la versión anterior: PASS.
- Capturas claro/oscuro de Organizaciones, barra lateral y Papelera en escritorio, más Organizaciones en móvil. Sin errores JS/API ni desborde horizontal del documento.
- Campañas visibles: 26, en el directorio y en la insignia.

## Instalación y preservación

Se construyó la imagen sobre la imagen LOCAL vigente, incorporando exactamente los seis archivos aprobados. Se verificaron los 319 archivos efectivos de la aplicación frente al candidato. Solo se recreó `hooklight-ai`; entorno, comando, volúmenes, puertos y configuración del servicio se conservaron. El perfil Compose activo se actualizó únicamente en imagen/contexto de build.

Los seis archivos se promovieron también al checkout. En `static/operator-navigation.js` se integró solo el cambio de URL del contador para preservar las diferencias previas del checkout. El índice Git quedó intacto.

No se ejecutaron migraciones ni operaciones de archivo/restauración/eliminación. Se verificó la igualdad de las 117 tablas y del esquema, funciones, triggers y RLS respecto del respaldo restaurado en una base QA separada. La comparación normaliza las marcas `checked_at`/`synced_at` del worker y verifica el prefijo original de Auditoría; los eventos automáticos nuevos no se eliminan. Metadatos de archivo y campañas intactos. Los otros 84 contenedores, incluidos los detenidos, conservaron identidad, imagen y estado. Mailpit conserva 7 mensajes.

Respaldo previo: `outputs/organization-counts-install-local-20261110/before.dump`, restaurado y verificado en QA. SHA-256: `0937ecb1aab536e7d63423d3d8b8782d11655a111f8e164cdfaaa5273dd182cd`. También se preservaron esquema, planilla, configuración privada y archivos originales. El contenedor anterior se conserva detenido como `hooklight-ai-before-organization-counts-20261110` para recuperación.

## Evidencia

- `outputs/organization-counts-install-local-20261110/final-status.json`
- `outputs/organization-counts-install-local-20261110/installed-api-checks.json`
- `outputs/organization-counts-install-local-20261110/installed-ui-checks.json`
- `outputs/organization-counts-install-local-20261110/installed-preservation.json`
- `outputs/organization-counts-install-local-20261110/capturas/`

Estas son comprobaciones focalizadas de la API, navegador y preservación; no se ejecutó la suite Python completa durante la instalación. La muestra QA de <http://127.0.0.1:18936/review/> sigue separada del servicio LOCAL.
