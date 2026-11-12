# Catálogo de marcas instalado en LOCAL

Instalación autorizada por el usuario el **02/11/2026**, después de revisar los logos. App habitual: <http://127.0.0.1:8010/operator/#/administration/catalog>. Imagen persistente: `hooklight-local-brand-catalog:20261102`.

## Resultado

- **114 marcas con logo local**. Se agregaron los 15 que faltaban y se sustituyó el favicon genérico de WordPress de Metrogas por su identidad oficial. Los PNG conservan procedencia y SHA-256 en el manifiesto. Los SVG oficiales se rasterizaron sin acceso de red ni ejecución de contenido remoto.
- BBVA y Booking tienen imágenes válidas. Se cambió la carga diferida por carga inmediata para las 24 tarjetas de cada página, se agregaron dimensiones explícitas, fondos de contraste del manifiesto y versión por hash en la URL. Mientras se carga una imagen o ante un fallo aparecen las iniciales; no queda una casilla vacía.
- Catálogo con búsqueda, filtros, paginación, estados explicados, alta de marca y bandeja de revisión humana. Grilla: **0 Con caso real, 60 Pendiente de aprobación, 54 Sin caso real**.
- Las **114 referencias ingresadas siguen en `pending_human_review`**, con **cero aprobaciones y cero rechazos**. Los 54 genéricos conservan su naturaleza y no pueden aprobarse como casos reales. La bandeja completa tiene **122 pendientes**, incluidos los ocho anteriores.
- Solo `platform_admin` humano puede decidir; la aprobación exige `documented_case` de email, fuente recuperada, confirmación de la evidencia, rasgos revisados y compatibilidad geográfica. Cada decisión tiene usuario, fecha y motivo. Sin aprobación vigente el selector conserva `generic_educational`.

## Integración y preservación

Se reextrajo el runtime varias veces porque durante la preparación se instalaron primero **Datos del sistema** y después **Usuarios/Auditoría**. Los controles rechazaron los intentos de partir de imágenes anteriores. La instalación final se construyó sobre `hooklight-local-users-audit:20261102`, conservando también Datos del sistema, selector de productos, shell administrativo y navegación actuales.

De los **280 archivos efectivos de esa base**, se preservaron 275 y se modificaron cinco: `main.py`, `research_reviews.py`, `operator.html`, `operator-products.js` y el manifiesto de logos. Se agregaron tres módulos del catálogo y 16 PNG; los **299 archivos finales** coinciden con el paquete por SHA-256. La integración en el checkout usó fusión de tres vías para mantener sus diferencias concurrentes; no se publicó todo el checkout.

Se aplicó una migración aditiva, integrada como `project/sql/schema/070_create_admin_brand_catalog.sql`: cuatro tablas de pendientes, comprobaciones de fuentes, decisiones y eventos de catálogo, con RLS y registro inmutable. El esquema pasó de **105 a 109 tablas**, manteniendo **19 organizaciones y 17 campañas** y el contenido de negocio previo.

La primera comprobación posterior al reinicio detectó nuevos registros de `platform_operation_audit` y restauró automáticamente la imagen anterior. Se verificó la causa y se comparó cada una de las **324 filas originales de auditoría** contra el respaldo en una base aislada: ninguna cambió ni desapareció. El único incremento era el registro normal de accesos a APIs por los recorridos concurrentes y de aceptación. La comprobación final admite esos anexados, verifica las filas anteriores y mantiene comparación exacta en las otras tablas. Las referencias cargadas no recibieron decisiones durante ese proceso.

Solo se recreó `hooklight-ai`. Se conservaron exactamente el entorno efectivo y los montajes; los tres perfiles persistentes (activo, Mailpit y Mailgun) cambiaron únicamente su imagen. El transporte activo continúa siendo **Mailpit**, sin activaciones ni envíos. Se verificaron nueve servicios principales sin cambios de identificador, imagen o inicio; Grafana, workflows y Compose raíz quedaron preservados. El índice de Git permaneció igual; no hubo commit, push ni despliegue de producción.

## Verificación

- **34 tests HTTP/PostgreSQL** aprobados con evidencia sintética y base aislada: roles, revocación, genéricos, canales, fuentes, hashes, aprobación/rechazo, auditoría, concurrencia, idempotencia, RLS y selector real. Ninguna referencia real se aprobó para probar.
- **24 tests de navegación** aprobados contra el candidato rebasado y nuevamente contra el código integrado, incluyendo los módulos de Usuarios/Auditoría que ahora forman parte del shell.
- Recorrido en el navegador contra **la app instalada del puerto 8010**: catálogo, filtros, pendientes, alta, detalle, revisión, Simulación, productos y las seis secciones administrativas. Cero errores JavaScript, respuestas fallidas de API o escrituras de negocio. El POST de `system-data/browse` es una consulta de lectura y se registra por separado.
- **228 imágenes comprobadas**: las 114 marcas en claro y oscuro, en las cinco páginas; todas decodifican y se muestran. Se provocó además un fallo de imagen y se verificaron las iniciales como respaldo.
- **32 capturas de la app instalada**: 20 de catálogo/pantallas/modales en escritorio y móvil, 10 de todas las páginas de logos en ambos temas, y dos acercamientos a BBVA/Booking. Revisión visual de las imágenes representativas y comprobación de desbordamiento horizontal.
- Respaldo PostgreSQL custom de **1.180.982 bytes**, con SHA-256 y catálogo de restauración verificado. No se restauró la base habitual.

## Evidencia

Directorio privado ignorado por Git: `outputs/catalog-install-local-20261102/`. Contiene `installation-result.json`, `prepared.json`, `rebase-result.json`, `data-install-result.json`, `logos-ui-checks.json`, `ui-checks.json`, `tests-postgres.txt`, `tests-navigation.txt`, `tests-source-navigation.txt`, `capturas/`, huellas PostgreSQL y respaldo. Los archivos con sesión, configuración y auditoría privada no deben publicarse.

La documentación del candidato en `prototypes/catalogo-marcas-20261102/` conserva el contexto de revisión. Este documento y la aceptación final de instalación sustituyen sus estados históricos de “instalación pendiente”.
