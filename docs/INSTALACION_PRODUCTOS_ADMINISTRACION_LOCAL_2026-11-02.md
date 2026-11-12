# Productos y Administración instalados en LOCAL

Instalación final autorizada por el usuario y completada el **02/11/2026**.

**App habitual:** <http://127.0.0.1:8010/operator/>. Imagen: `hooklight-local-products-navigation:20261102`.

El selector superior permite alternar entre Simulación, Guard, Verificación y Academia. Simulación es el inicio predeterminado y conserva Inicio, Organizaciones, Campañas, Pendientes, Métricas, Actividad, Pruebas y sus rutas/detalles. Administración permanece transversal y verifica `platform_admin` también al entrar por URL directa. Su entrada muestra los seis recuadros y cada sección tiene su shell navegable.

Guard y Academia consultan el estado, recomendaciones y progreso ya disponibles por organización. Verificación y las nuevas gestiones administrativas permanecen como shells donde no existe un contenido conectado en esta etapa. No se trasladaron las cifras ficticias de los mockups. La herramienta actual de catálogo y la gestión anterior por empresa continúan accesibles; las APIs de negocio y los permisos existentes se conservaron.

## Instalación acotada y persistente

Se extrajeron nuevamente los **271 archivos efectivos** del runtime instalado. La base estática seguía coincidiendo con el candidato revisado. Se modificaron dos assets existentes (`operator.html`, `operator-navigation.js`), se agregaron dos assets (`operator-products.js`, `operator-products.css`) y se añadieron a `main.py` únicamente sus dos rutas explícitas `GET` con `FileResponse`. No se agregaron APIs de negocio ni rutas genéricas de archivos. Los **otros 268 archivos** permanecieron idénticos por SHA-256.

La integración en el checkout conservó las diferencias previas que tenía su HTML, navegación y `main.py`; no se publicó el checkout concurrente entero. La imagen se construyó desde la imagen LOCAL efectiva anterior, sin red y sin actualizar dependencias. Solo se recreó `hooklight-ai`.

Los tres perfiles persistentes existentes (activo, Mailpit y Mailgun) recibieron únicamente la nueva referencia de imagen. El perfil activo sigue usando Mailpit; no se activó Mailgun. Se conservaron exactamente el entorno efectivo y los montajes con sus rutas y permisos. Los archivos Compose raíz y la configuración de producción permanecieron iguales.

Dos controles previos restauraron automáticamente la imagen anterior durante la instalación: uno por el orden de la lista de montajes de Docker, y otro al detectar que faltaban las rutas explícitas de los assets nuevos. Se corrigieron ambas condiciones antes de completar la instalación y todas las comprobaciones finales resultaron satisfactorias.

## Verificación sobre la app instalada

- API `ready`, entorno `local`, transporte `mailpit`.
- La misma suite de **23 tests** aprobó contra el candidato y contra la fuente integrada: rutas, enlaces por producto, default, administración transversal, rechazo para roles no admin y regresiones existentes.
- Navegación real en el puerto **8010** por las siete entradas existentes de Simulación, menús de los cuatro productos, seis secciones administrativas, atrás, recarga y enlaces directos. También se comprobó la gestión anterior por empresa con las 19 organizaciones reales.
- Guard y Academia se consultaron desde sus nuevas pantallas usando el API instalado y un contexto explícito de organización.
- **44 capturas de la instalación real**, en claro/oscuro, escritorio 1536×1100 y móvil 390×844; sin desbordamiento horizontal, etiquetas recortadas ni superposición del selector. Cero errores JavaScript y cero respuestas fallidas de API durante el recorrido.
- El navegador de QA interceptó las solicitudes de escritura de negocio antes de enviarlas. El recorrido registró **cero escrituras de negocio**. Solo utilizó los cambios de contexto de autenticación necesarios para leer datos de organizaciones, con la sesión temporal previamente autorizada.
- PostgreSQL comprobado antes y después de instalar, y nuevamente después del navegador, en transacciones `REPEATABLE READ READ ONLY`: **102 tablas, 19 organizaciones y 17 campañas**, con conteos y huellas de filas iguales. La comparación excluye únicamente `checked_at` y `synced_at`, actualizados por el worker. No hubo migraciones ni inserción de fixtures.
- Los **273 archivos finales** del runtime coinciden con la imagen preparada. El HTML y los módulos nuevos, navegación, Métricas y detalles de organización/campaña también se verificaron por HTTP y SHA-256.
- Se preservaron **44 archivos protegidos** de Grafana, workflows, Compose y configuración de producción. Los **otros 16 servicios** conservaron identificadores, imágenes y fechas de inicio. La salud de la base de Grafana responde `ok`.
- Se guardó un respaldo PostgreSQL en formato custom y se verificó su catálogo con `pg_restore --list`. No se restauraron ni modificaron datos.
- El índice de Git permaneció igual. No hubo stage, commit, push, despliegue de producción ni envíos.

## Evidencia y recuperación

Directorio privado ignorado por Git: `outputs/products-install-local-20261102/`.

- `installation-result.json`: aceptación final `PASS`, imagen y preservación.
- `ui-checks.json`, `tests-candidate.txt`, `tests-source.txt`, `capturas/`: tests y capturas del puerto 8010.
- `postgres-before.json`, `postgres-after.json`, `postgres-after-ui.json`: comparación de datos.
- `prepared.json`, `installed-after-sha256.json`: hashes completos, delta, fuente y servicios.
- `hooklight_app_before.dump`, `backup-sha256.json`: respaldo y catálogo de restauración verificado.
- `installed-before/`, `source-before/`, `before-compose.*.private.json`: runtime, fuente y perfiles anteriores para recuperación. Los archivos privados contienen configuración sensible y no deben publicarse.

El candidato y las referencias de Descargas se conservan en `prototypes/productos-administracion-20261102/`. Su `acceptance.json` registra el estado histórico anterior a la autorización de instalación; este documento y el resultado de instalación son la evidencia final. La muestra de lectura del puerto 8890 se conserva para revisión y sus capturas previas siguen disponibles. La app habitual instalada es la del puerto 8010.
