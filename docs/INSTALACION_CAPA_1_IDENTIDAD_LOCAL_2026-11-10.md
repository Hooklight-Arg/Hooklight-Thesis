# Instalación LOCAL · Capa 1, identidad de operadores · 10/11/2026

**INSTALLED_LOCAL_VERIFIED.** Candidato aprobado e instalado a las 19:03 de Argentina. Panel: <http://127.0.0.1:8010/operator/#/administration/users>.

Se aplicó `schema/075_platform_operator_identity.sql` después de 074, sobre el seed existente. **No se volvió a ejecutar el seed ni se borró ninguna organización.** Los 18 eventos de finalización del seed y las 30 filas de organizaciones se conservaron; hay cero eventos de eliminación definitiva.

## Imagen, esquema y preservación

- Imagen `hooklight-local-platform-identity:20261110-reviewed`, ID `sha256:2e474d611621bae4768292e333c4f024df46138e406b3be78a88896ef883993a`.
- Migración 075 registrada con SHA-256 `7bda2bacf56bc1a91bb1d6551a5730251709389318900418b801c919a95f57a8`; la entrada 074 conserva su SHA anterior.
- Los **18 archivos aprobados del manifiesto** se incorporaron exactamente. Se cotejaron los 320 archivos efectivos de la aplicación. Se recreó solo `hooklight-ai`, con su entorno, comando, montajes, puerto y política de reinicio; los otros 91 contenedores conservaron imagen, identidad y estado.
- El contenedor previo queda detenido como `hooklight-ai-before-platform-identity-20261110`. El perfil Compose activo apunta a la imagen nueva. Se incorporó el SQL y se integraron los 18 archivos en el checkout, preservando sus diferencias previas; las resoluciones están en `checkout-resolutions.json`. El índice Git quedó intacto.
- Se verificaron **119 tablas originales** y 15 vistas públicas, con normalización de timestamps ordinarios de login/worker. El prefijo de auditoría hasta el ID 94362 se conservó. El esquema instalado coincide con el ensayado sobre la restauración fresca. Se conservaron todas las membresías, incluidas las `platform_admin`.

## Respaldo y reversa

Antes de 075 y con la API detenida se obtuvo un respaldo fresco en `outputs/platform-identity-install-local-20261110/before-final.dump` (4.528.095 bytes; SHA-256 `15bf56f66f73d78364279137f60be592ed963df680c210ddcc3c66c1720b70a2`). Se restauró en dos bases aisladas, se cotejó con el LOCAL detenido y se ensayó 075 → reversa → 075. La reversa registrada restituyó esquema y datos originales, conservando los anexos de auditoría.

En el primer intento el cotejo comparó una ACL explícita del propietario con el valor por defecto equivalente restaurado por PostgreSQL. Se detuvo antes de 075 y se levantó la API anterior. Se archivó ese respaldo y su diagnóstico en `outputs/platform-identity-install-local-20261110-attempt1/`; se corrigió el cotejo de permisos efectivos y se tomó el respaldo fresco final. No se tocaron organizaciones en ninguno de los intentos.

La reversa preparada es `075.rollback-registered.sql`. Su guard aborta si hubo cambios posteriores de identidad o alcance; después de uso real, la recuperación debe preservar esas operaciones.

## Verificación en LOCAL

| Rol | Login API antes/después | Formulario instalado | RLS al consultar otro cliente |
|---|---|---|---|
| `platform_admin` | 200 / 200 | 200 | 0 filas |
| `campaign_manager` | 200 / 200 | 200 | 0 filas |
| `approver` | 200 / 200 | 200 | 0 filas |
| `analyst` | 200 / 200 | 200 | 0 filas |

Se usaron las mismas cuentas sintéticas existentes, sin crear identidades ni cambiar sus credenciales. `/v1/auth/me` devolvió el rol esperado. Los tres no-admin conservan 403 en Administración y sus alcances previos. El control positivo de RLS devolvió 80 filas al fijar el contexto de la organización correspondiente. El runtime sigue siendo `NOBYPASSRLS` y `NOSUPERUSER`; las políticas, flags RLS y permisos de las 94 tablas protegidas coinciden con el respaldo.

La organización interna conserva su fila y clasificación. Quedó excluida de Inicio, directorio, selector, Equipo Hooklight y vista 069; todos coinciden en **13 clientes actuales**. El inventario sin la interna contiene 29 organizaciones. No se intentó un borrado real.

Las capturas `capturas/equipo-hooklight-local-claro.png` y `capturas/equipo-hooklight-local-oscuro.png` son del puerto 8010, con una Dueña de alcance general y una Aprobadora restringida. No se hicieron escrituras de negocio desde el navegador. Salud y readiness: HTTP 200. No se ejecutó la suite pytest completa en esta instalación.

Evidencia bajo `outputs/platform-identity-install-local-20261110/`: `final-status.json`, `final-backup.json`, `fresh-rollback-checks.json`, `installed-preservation.json`, `login-before-checks.json`, `login-after-checks.json`, `installed-database-checks.json`, `installed-ui-checks.json` y `capturas/`.
