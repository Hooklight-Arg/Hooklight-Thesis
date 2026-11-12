# Instalación LOCAL · eliminación definitiva con auditoría · 10/11/2026

**INSTALLED_LOCAL_VERIFIED.** Instalación autorizada por el usuario, después de revisar el candidato. **No se eliminó ninguna organización en LOCAL.**

Panel instalado: <http://127.0.0.1:8010/operator/>. Galería: <http://127.0.0.1:18937/review/>.

## Instalación confirmada

- Imagen: `hooklight-local-organization-deletion:20261110-reviewed` (`sha256:90ac4b7c344c52a9a532cac312ea43fa30183091a91e18d9659325fc2264912c`). Solo se sustituyó `hooklight-ai`; se conservaron entorno, comando, montajes, puertos y política de reinicio. Contenedor anterior conservado detenido: `hooklight-ai-before-organization-deletion-20261110`.
- Nueve archivos del manifiesto aprobado incorporados exactamente en la imagen. Se verificaron los 320 archivos efectivos de la aplicación. Los nueve cambios también se integraron al checkout preservando diferencias previas; el índice Git quedó intacto. Las resoluciones de diferencias del checkout están en la carpeta privada de preparación; la imagen instalada usa los archivos exactos del candidato.
- Migración `schema/074_create_organization_permanent_deletion.sql` aplicada y registrada en PostgreSQL con SHA-256 `3bcc3815ce27a44ceae8b1aac3996777c17484b550fdaeb7cc66a3e8e6018061`. Archivo incorporado al checkout: `project/sql/schema/074_create_organization_permanent_deletion.sql`.
- Se aplicó después del seed existente. El contador de eventos y la fecha del seed se mantuvieron; **no se volvió a ejecutar el seed**. No se invocaron scripts de arranque que vuelvan a cargarlo.
- Salud y readiness: HTTP 200.

## Login y roles verificados en LOCAL

Se usaron las credenciales existentes de cuentas sintéticas del seed, sin crear cuentas ni cambiar contraseñas. Se comprobó el login real por HTTP y por formulario de navegador en el puerto 8010, no mediante tokens fabricados.

| Rol | Login API | Login por formulario | Auditoría de plataforma | Preparación de eliminación |
|---|---:|---:|---:|---|
| platform_admin | 200 | 200 | 200 | Botón visible y confirmación disponible |
| campaign_manager | 200 | 200 | 403 | 403; botón ausente |
| approver | 200 | 200 | 403 | 403; botón ausente |
| analyst | 200 | 200 | 403 | 403; botón ausente |

## RLS y protecciones

- Verificación directa contra PostgreSQL LOCAL bajo `hooklight_rls_runtime`: `NOBYPASSRLS` y `NOSUPERUSER`; RLS habilitado y forzado en las 31 tablas con snapshot. Cada rol operativo solo puede leer su organización; forzar contexto global desde esas identidades no concede acceso. El administrador conserva la lectura global.
- Snapshots históricos poblados para las auditorías asociadas a organizaciones existentes; FK de auditoría nullable con `ON DELETE SET NULL` comprobadas en el catálogo de PostgreSQL.
- La organización interna `5241b34f-8cf7-5b66-8066-86ea741e0280` conserva su fila y rechaza la preparación de eliminación en LOCAL con HTTP 409.
- La protección de la organización interna, del último administrador activo y del último ámbito de administración del actor se comprobó de nuevo en una **restauración fresca aislada**, mediante transacciones revertidas. No se alteraron administradores ni membresías LOCAL para simular esas condiciones.
- Las líneas huérfanas se probaron en esa restauración con una organización creada exclusivamente para el test y eliminada dentro de una transacción luego revertida: administrador puede leerlas y operador de otro cliente no. Ninguna de las 30 organizaciones copiadas se borró en ese ensayo. La estructura instalada se comparó con la estructura ensayada.

## Preservación y captura

Se verificó que los payloads originales de las 117 tablas previas permanecen iguales respecto del respaldo fresco, con normalización únicamente de timestamps ordinarios de login y del worker. Se conserva el prefijo original de Auditoría hasta el ID 91499; los eventos nuevos de instalación y login se agregan y no se borran. Las 30 organizaciones siguen presentes y no hay ninguna acción `organization_permanently_deleted` en LOCAL.

La prueba visual del flujo abrió Más acciones → Eliminar definitivamente, comprobó la casilla y canceló una pulsación breve. **Cero solicitudes DELETE**, con bloqueo adicional de escrituras de negocio en el navegador de verificación. Ocho capturas LOCAL de menú, confirmación y auditoría en claro/oscuro, incluida confirmación móvil. Sin errores JS/API ni desborde horizontal. La auditoría LOCAL muestra organizaciones existentes; no se simula una organización borrada en la captura instalada.

Los otros 87 contenedores mantienen identidad, imagen y estado. Mailpit conserva 7 mensajes. No se enviaron correos de prueba ni se activó ningún borrado pendiente.

## Respaldo fresco y recuperación

Respaldo final tomado con el servicio detenido inmediatamente antes de aplicar 074:

- Archivo: `outputs/organization-deletion-install-local-20261110/before-final.dump` (4208019 bytes).
- SHA-256: `62c83fe5dff7b561f94ce61adeea26c6d0c07d3229ad9887738b9b574fade6e6`.
- Restaurado y cotejado en PostgreSQL aislado antes de aplicar a LOCAL; las 117 tablas y el esquema coincidieron.
- También se preservaron esquema, configuración privada del contenedor, perfil Compose, planilla y originales de los nueve archivos.
- La migración de ida y vuelta se ensayó sobre otra restauración fresca y restituyó esquema y datos. Antes de cualquier borrado confirmado se dispone de `074.rollback-registered.sql` y del contenedor anterior. Después de un borrado, la inversa aborta: la recuperación requiere un respaldo y la preservación de la auditoría posterior.

El primer intento se revirtió automáticamente por una comparación que consideraba el orden de las claves JSON del manifiesto. Los hashes de contenido coincidían en los 320 archivos. Se corrigió el verificador, se preservó ese intento en `outputs/organization-deletion-install-local-20261110-attempt1/`, se tomó otro respaldo fresco y se completó esta instalación. No se borraron organizaciones ni se reejecutó el seed en ninguno de los intentos.

## Evidencia

- `outputs/organization-deletion-install-local-20261110/final-status.json`
- `installed-login-checks.json`: login real de los cuatro roles, sin credenciales.
- `installed-ui-checks.json`: login por formulario y flujo visual en LOCAL.
- `installed-database-checks.json`: RLS, FK, snapshots, seed y organizaciones.
- `fresh-protection-checks.json`: protecciones ensayadas en restauración aislada.
- `installed-preservation.json`: datos, esquema, archivos y contenedores.
- `final-backup.json`, `fresh-reversal-checks.json` y `capturas/`.

Las verificaciones fueron focalizadas sobre PostgreSQL, HTTP y navegador reales. No se ejecutó la suite Python completa durante esta instalación.
