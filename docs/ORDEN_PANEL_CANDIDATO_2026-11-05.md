# Panel operativo ordenado · candidato corregido · 05/11/2026

**Instalado en LOCAL tras el OK del usuario.** Ver `docs/INSTALACION_ORDEN_PANEL_LOCAL_2026-11-05.md`. Lo siguiente conserva el detalle histórico de preparación y QA del candidato. El candidato parte de los 308 archivos efectivos de la imagen LOCAL de P2 `sha256:d4341483ab5be5d6bde16f5eea9fabe404ec3305f43b1792bd73981f4cd5a84d`.

Muestra y galería: <http://127.0.0.1:18926/review/>. Administrador ficticio: <http://127.0.0.1:18926/review/open/platform_admin>. Analyst ficticio: <http://127.0.0.1:18926/review/open/analyst>. La galería permite elegir los cuatro roles. No ingresar credenciales habituales en esta copia QA.

## Modelo (contexto — dejarlo escrito así)

- **Este panel es SOLO de los operadores de Hooklight.** 4 roles: `platform_admin`, `campaign_manager`, `approver`, `analyst`.
- **Los Partners tienen su propia plataforma aparte** → NO entran a este panel.
- **Las empresas-cliente** solo **reciben y usan** los productos según su plan; **no entran** al panel. Hooklight arma todo.
- Dos ejes distintos: el **plan** es de la **empresa-cliente** (qué productos y límites tiene); el **rol** es del **operador** (qué puede hacer en el panel).

## Corrección solicitada

- Se retiró completamente `platform_viewer`: registro de autenticación, definición/asignación de roles, módulo de consulta, endpoint, middleware, vista, estilos y acceso de muestra. No queda ese identificador en ningún `.py`, `.js`, `.html` o `.css` del runtime candidato.
- `auth.py` vuelve a ser **byte por byte idéntico al instalado**. Se mantienen los roles de las plataformas separadas de Partner y los miembros; no se los confunde con roles del panel operativo. `ROLES` y el editor de Usuarios exponen exactamente los cuatro operadores anteriores.
- No se incluye la migración del rol descartado. La imagen corregida no contiene su módulo, rutas ni SQL. **No requiere una migración nueva para instalarla.**
- Se conservan el último producto recordado por usuario y la paleta ⌘K/Ctrl+K.
- Crear/Editar deshabilitados tienen superficie y texto grises, borde discontinuo, cursor de acción no disponible y ningún brillo, transformación ni color naranja al pasar el mouse. Se aplica en ambos temas y a los botones de acción deshabilitados del panel. Administrador/gestor mantienen el aspecto habilitado cuando cuentan con permiso.

## Funciones conservadas del pedido principal

| Área | Comportamiento preparado |
| --- | --- |
| Avatar y cuenta | Inicio, Notificaciones y Avatar en el banner. Un solo menú con Mi cuenta, tema, Administración solo para admin y Cerrar sesión. |
| Contraseña | Tres ojitos, mínimo 8 caracteres en formulario/login/backend, máximo interno 128. Se conservan nombres y autocompletado. Aviso durante 3,2 s en login, cierre de sesión y revocación de tokens anteriores. |
| Productos | Simulator, Guard, Verify y Academy. Partner no aparece en Inicio. |
| Administración | Usuarios y roles, Planes y productos, Partners, Catálogo de marcas, Datos del sistema, Configuración del sistema y Auditoría. |
| Partners | Gobierno global de accesos existentes, suspensión y restitución/revocación de derechos; antes/después/motivo en Auditoría. La operación cotidiana continúa en su plataforma. |
| Navegación | Administración solo para admin; Pendientes solo para admin/aprobador. Crear/Editar deshabilitados para quienes carecen de gestión. Se conserva la autorización real del backend. |
| Plan y rol | P2 es la autoridad del plan. Guard muestra su disponibilidad y el bloqueo temporal por campañas; no tiene un toggle operativo alternativo. |
| Configuración de producto | Estado/disponibilidad, Ajustes operativos, Accesos y Permisos; reutiliza funciones existentes y no inventa datos ni ajustes. |
| Sistema | Operación segura, Integraciones, Seguridad y Automatización. La cuenta personal deja de vivir aquí. Las claves permanecen en el servidor. |
| Confirmaciones | Mantener 2,5 s para acciones delicadas, cancelación al soltar y alternativa accesible sin límite de tiempo. El envío real exige además consecuencia explícita. Se conservan las validaciones backend. |
| Transporte y ayuda | Verde Mailpit / rojo Mailgun con texto; tooltips breves y vacíos que orientan. Sin cambios a los códigos internos de producto ni a los IDs. |

P2 ya está instalado en la versión base. Cambiar planes continúa exigiendo `platform_admin` en el backend; esta reorganización no amplía ese permiso a `campaign_manager`. El aprobador mantiene las acciones de sus dependencias reales. Sesiones muestra la sesión actual y explica la revocación; no se inventa un registro de dispositivos.

## Dos mejoras adicionales conservadas

**Último producto:** se guarda únicamente el código del producto por usuario/navegador, sin IDs de organización, campaña ni tokens. Se restaura al entrar sin enlace profundo. Inicio explícito, cuenta y enlaces existentes conservan prioridad. Un cambio de rol impide restaurar un producto ajeno; almacenamiento bloqueado o inválido vuelve al Inicio.

**Paleta ⌘K/Ctrl+K:** botón alternativo, destinos según rol y búsqueda de recursos mediante la API existente. Flechas, Enter, Escape y devolución de foco. No ofrece acciones de escritura ni destinos administrativos a otros roles. Descarta respuestas tardías de otro contexto o cuenta.

## Validación final

- **38/38 pruebas Node** sobre el candidato: navegación/sesión, preferencias, paleta, permisos de destinos y rechazo de roles desconocidos.
- **10/10 grupos HTTP/PostgreSQL principales**: cuenta, contraseñas de ocho caracteres, revocación, administración exclusiva, Partners y Guard.
- **6/6 grupos de regresión de cuatro roles**: login real de los cuatro, identidad/cuenta, definiciones exactas, autenticación original idéntica, ausencia de módulo/rutas/middleware, rechazo de un JWT firmado con el rol retirado y permisos de gestión intactos.
- **25 grupos de navegador**: 9 principales, 6 de preferencia/paleta, 5 de acciones y 5 específicos de roles/estilos. Los cuatro roles se revisan en claro/oscuro, a 1440 y 390 px. Para `analyst` y `approver` se comprueban el `disabled` nativo, los colores computados, el borde discontinuo, el cursor, el hover sin cambios y la falta de reacción al intentar pulsar Crear. También se verifica Editar ajustes en la configuración real de Simulator.
- **72 capturas finales**: 43 del recorrido principal, una del aviso de contraseña, cuatro de la paleta y 24 comparativas de los cuatro roles y Crear/Editar. La galería excluye las capturas de la vista retirada.
- Cero errores JavaScript, respuestas 5xx de API o desbordamiento horizontal en los recorridos finales. Compilación de **117 módulos Python** y sintaxis de los JS modificados. No se ejecutó la suite Python completa del producto.

Se preservan las **299 rutas API previas**, sus dependencias y los **169 IDs** del HTML. El candidato tiene 314 archivos: conserva 290 archivos de la base idénticos, modifica 18 y agrega seis. No elimina archivos de la base instalada. Los seis nuevos son los módulos de cuenta/Partners y los dos pares de assets de orden del panel y preferencias/paleta. El manifiesto y `contracts.json` contienen el delta exacto.

## QA y preservación

La muestra usa PostgreSQL QA en una red Docker interna, fixtures ficticios y workers desactivados. Un gateway expone exclusivamente esta copia en loopback, puerto 18926. Se renovó la base de muestra con el esquema y los permisos originales, sin el rol descartado ni sus eventos de prueba en la Auditoría visible. La base QA anterior, sus identidades retiradas y su historial permanecen conservados por separado; no se purgó historia.

Readiness de QA puede dar 503 por integraciones ausentes; las rutas funcionales se verifican por separado. No hubo envíos, activación real de Mailgun ni llamadas a proveedores. Las pruebas de adaptadores de envío son sintéticas y no acreditan entrega real ni DNS/webhooks.

`preservation.json` verifica las **117 tablas LOCAL** en una transacción `REPEATABLE READ READ ONLY`: **116 conservan conteo y hash idénticos**, incluido el prefijo original de **40.820 registros de Auditoría**. `app_users` mantiene sus 13 filas, con un cambio concurrente exclusivamente en `last_login_at`, acreditado por los eventos posteriores de Auditoría en la misma transacción. Se conserva la diferencia de hashes como evidencia; no se presenta esa tabla como idéntica. Los restantes eventos posteriores son actualizaciones rutinarias de `checked_at`/`synced_at` de la sincronización de la planilla, las únicas dos columnas normalizadas en su hash.

Los **32 servicios previos**, incluida la app habitual, conservan ID, imagen y fecha de inicio. Solo se actualizó la infraestructura propia de revisión. No hubo migraciones en LOCAL, cambios de cuentas reales, stage, commit ni push. La evidencia privada permanece ignorada por Git en `outputs/orden-panel-20261105/`.

La imagen preparada `hooklight-local-operator-order:20261105-reviewed` reemplaza el candidato anterior del mismo nombre. Se construye desde la base original, en un contexto nuevo sin residuos, sin red ni cambios de dependencias. Se comprueban todos sus archivos por SHA-256 y la ausencia del módulo, las rutas y el SQL retirados. `prepared-image.json` identifica la imagen corregida. **La instalación fue aprobada y completada en LOCAL; ver el informe de instalación.**
