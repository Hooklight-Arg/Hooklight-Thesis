# Visual Hub + pulido instalados en LOCAL

Instalación aprobada y completada el **04/11/2026**, incluyendo la corrección final: **Organización centrada**, tanto el encabezado como el bloque logo + nombre + fecha.

Panel habitual: <http://127.0.0.1:8010/operator/>. Imagen activa: `hooklight-local-visual-hub:20261104`.

La galería de capturas del servicio instalado está en `outputs/visual-hub-install-local-20261104/galeria.html`. Incluye Inicio, Auditoría filtrada, Notificaciones y Organizaciones con hover en claro/oscuro, a 1440 y 390 px. Las capturas usan la API y los datos actuales del puerto 8010; solo las fuentes oficiales se atendieron desde caché en el navegador de QA. No se inyectaron datos de negocio ni se marcaron notificaciones como leídas.

## Cambios

- Inicio con las cinco tarjetas, contenido centrado verticalmente y Entrar al pie; banner, aurora, glass, tipografías y colores por producto.
- Login reestilizado, conservando IDs, nombres, atributos y comportamiento. El hash por defecto abre el menú de productos; los enlaces profundos se conservan.
- Modo de envío en el lateral de Simulator. El cambio de transporte y los permisos existentes siguen en sus lugares originales.
- Auditoría muestra por defecto acciones personales, identidades históricas sin atribuciones inventadas y procesos automáticos que requieren revisión. El toggle permite consultar también los procesos rutinarios. Categoría, actor, fechas de Argentina y texto se aplican antes de contar y paginar.
- Notificaciones con fondo y texto del tema, señal de no leída y botón legible.
- Organizaciones con hover uniforme de toda la fila y encabezado/contenido de Organización **centrados horizontalmente**, consistente con Sector, Campañas y Estado. Se conserva selección, foco y acciones.

## Instalación selectiva y preservación

Se extrajeron los **299 archivos efectivos** de la imagen LOCAL anterior, `hooklight-local-brand-catalog:20261102`. La nueva imagen se construyó sin red ni cambios de dependencias. Reemplaza **ocho archivos** y conserva **291 idénticos**. No incluye la muestra, fixtures, sesiones QA ni nuevas rutas de revisión.

Los archivos son `platform_administration.py` y siete assets: `operator.html`, `operator.js`, `operator-navigation.js`, `operator-products.js`, `operator-ui.css`, `operator-administration.js` y `organization-directory.js`.

Se integró el delta sobre la versión instalada más reciente. En `operator.html` y `operator-navigation.js` se conservaron versiones y orden de scripts, estilos de campañas y ajustes de detalle que diferían del candidato inicial. El checkout queda alineado con ese delta integrado.

Solo se recreó `hooklight-ai`. Entorno y montajes se mantuvieron exactamente iguales; los tres perfiles persistentes recibieron únicamente la referencia de imagen nueva. Los otros **26 servicios** conservaron ID, imagen y fecha de inicio. Se preservaron Grafana, workflows, archivos Compose originales e índice Git. No hubo stage, commit ni push.

**Mailpit se mantuvo activo.** No se habilitó Mailgun ni se ejecutaron envíos como parte de la validación. No hubo migraciones, altas/bajas de usuarios ni escrituras de negocio desde el navegador.

Auth, roles y dependencias de autorización se conservan. La única función backend modificada es la consulta de lectura `audit`; el endpoint existente mantiene ruta, autorización y campos de respuesta, con parámetros de filtro opcionales. `HISTORY`, redacción, triggers e inmutabilidad permanecen iguales.

## Datos e historial

La base mantiene **109 tablas**. Las huellas de las **108 tablas restantes** coinciden antes y después de instalar y revisar la UI; se excluyen únicamente las marcas volátiles `checked_at` y `synced_at` de esas huellas.

Los **18.013 registros originales** de `platform_operation_audit` se verificaron íntegros por conteo y hash. Durante la operación continuó la sincronización normal de la planilla: al cierre se habían agregado 504 registros automáticos, todos de `simulation_workbook_sync`, acción UPDATE y campos exclusivamente `checked_at`/`synced_at`. Esos registros permanecen auditables con el toggle y se ocultan en la vista predeterminada.

La primera comparación detectó las altas automáticas y activó una reversión preventiva de imagen/perfiles. Se comprobó el delta, se añadió una validación estricta del prefijo histórico y de esas únicas altas permitidas, y se completó la instalación. No se restauró ni modificó manualmente la base.

## Validación

- **22 comprobaciones de la API instalada**: salud, Mailpit, sesión administrativa personal, rechazo anónimo/técnico, assets, filtros/paginación, fechas inválidas, directorio, usuarios y ausencia de rutas de muestra. Al medir, Auditoría mostraba 173 registros relevantes frente a 18.372 totales; el total completo crece con la sincronización habitual.
- **20 grupos de comprobaciones UI sobre el servicio real**, en claro/oscuro y escritorio/móvil: centrado de tarjetas y Organización, hover completo, filtros, notificaciones, Simulator, Verify y seis destinos de Administración. Cero errores JS, respuestas fallidas o escrituras de negocio desde el navegador.
- **24/24 pruebas Node** de navegación y sesión, repetidas sobre el checkout integrado.
- Regresión del login a 1440/390 px aprobada: teclado, mostrar/ocultar, errores, guardado nativo y ausencia de contraseña en storage de la app. Contratos de IDs y atributos conservados.
- Las 24 comprobaciones previas de PostgreSQL/HTTP con tablas temporales validaron las combinaciones de filtros, límites de fechas y preservación de secretos. El contraste de los estados de notificación de muestra superó 4,5:1 en ambos temas.
- No se ejecutó la suite Python completa de la aplicación.

Evidencia y respaldo de configuración en `outputs/visual-hub-install-local-20261104/`: `installation-result.json`, `live-checks.json`, `ui-checks.json`, `preservation-checks.json`, `audit-preservation.json`, `postgres-*.json`, `prepared.json`, `captures/`, `overlay/` y referencias previas. Los archivos privados de configuración permanecen ignorados por Git y no se publican.
