# Instalación LOCAL del orden del panel · 05/11/2026

**Instalado y verificado tras el OK del usuario.** Panel: <http://127.0.0.1:8010/operator/>. La galería de la muestra QA permanece en <http://127.0.0.1:18926/review/>.

Se instaló exactamente la imagen revisada `hooklight-local-operator-order:20261105-reviewed` (`sha256:0bb112e67d9f6d98bf572644b85ee155e219fba73a0537e2d3d65449c243f6a2`), con sus 314 archivos comprobados por hash. La comparación previa del runtime efectivo con la base de revisión confirmó que no había cambios de código concurrentes para integrar. Se preservaron los cambios del checkout y del índice de Git; no hubo stage, commit ni push.

## Resultado funcional

- Sin `platform_viewer`: autenticación original idéntica, cuatro roles del panel, sin módulo, ruta, middleware, vista ni SQL del rol retirado. Las rutas de revisión QA no forman parte de la app instalada.
- Último producto recordado y paleta ⌘K/Ctrl+K conservados y comprobados en la UI instalada.
- Crear/Editar sin permiso se muestran grises, con borde discontinuo y `disabled` nativo, en claro/oscuro y a 1440/390 px. Los permisos del backend permanecen intactos.
- Se conservan las funciones del candidato aprobado: cuenta/avatar, mínimo de contraseña de ocho caracteres, los cuatro productos, administración, Partners, configuración y confirmaciones.

## Verificación y límites

Antes de instalar: 38 pruebas Node, 16 grupos HTTP/PostgreSQL y 25 grupos de navegador sobre QA, con los cuatro roles y 72 capturas. Se preservan las 299 rutas anteriores, sus dependencias y los 169 IDs del HTML.

Después de instalar: 16 comprobaciones de autorización de los cuatro roles ejecutadas en un proceso de prueba sobre el código instalado, cinco grupos HTTP de lectura y cuatro grupos de navegador, con **17 capturas nuevas** de LOCAL. Nueve assets servidos por HTTP coinciden con el candidato por SHA-256. Cero errores JavaScript, errores API, desbordamientos o escrituras de negocio desde el navegador. Las peticiones externas y las escrituras de la prueba de navegador permanecieron bloqueadas.

Las sesiones reales de `platform_admin`, `approver` y `analyst` se verificaron con identidades existentes y tokens de 20 minutos. **No existe una identidad activa `campaign_manager` en LOCAL**: ese rol se validó mediante el login real de QA y las funciones de autorización de la imagen instalada. No se crearon usuarios, no se cambiaron contraseñas ni permisos para probarlo. Los 314 archivos efectivos son idénticos a los revisados en QA. No se ejecutó la suite Python completa del producto.

## Preservación y respaldo

Las **117 tablas** conservan conteos y hashes idénticos entre la instantánea inmediatamente anterior a instalar y la posterior a las pruebas; ambas se obtienen en transacciones `REPEATABLE READ READ ONLY`. Solo se normalizan `checked_at` y `synced_at` de la sincronización habitual de la planilla. Se preserva el hash del prefijo original de **46,848 registros de Auditoría**. Los 273 eventos posteriores son exclusivamente esas actualizaciones rutinarias. La actividad concurrente de último login documentada durante la preparación del candidato es anterior a esta nueva línea base de instalación.

No hubo migraciones SQL ni escrituras de negocio de las pruebas. Los otros **34 servicios** conservan imagen y fecha de inicio. Entorno, montajes, secretos, puertos, comando y política de reinicio de la app se preservaron. El perfil activo de arranque se actualizó a la imagen revisada. No se modificaron perfiles de producción ni se activaron proveedores o envíos.

Se guardó un archivo PostgreSQL custom antes del reemplazo, con tamaño, SHA-256 y listado `pg_restore --list` comprobados. No se hizo una restauración de prueba. El contenedor anterior permanece detenido como `hooklight-ai-before-order-20261105`; no se borró su imagen ni se restauró la base. Evidencia privada: `outputs/orden-panel-install-local-20261105/20261105T200243Z/`. Los tokens de verificación no se publican en la galería y caducan solos.

Informes reproducibles: `installed-verification.json`, `installed-http-checks.json`, `installed-role-checks.json`, `installed-ui-checks.json`, `installed-preservation.json` e `installation-result.json` en `prototypes/orden-panel-20261105/`. La muestra y sus capturas históricas siguen siendo QA; las 17 capturas nuevas provienen del puerto 8010 instalado.
