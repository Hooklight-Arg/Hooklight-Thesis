# Renovación de autorización institucional — LOCAL

Implementada sobre `intake.html`: utiliza las mismas secciones, campos, plantillas de destinatarios e instrumento final de la inscripción. El origen de direcciones se presenta como sección propia inmediatamente después de los datos de la organización.

## Uso

1. Entrar al panel con un administrador humano. Desde **Nueva campaña**, si la autorización está vencida, pulsar **Renovar autorización**: abre directamente el formulario precargado de la organización elegida en otra pestaña y conserva el modal y el nombre de campaña. También está disponible al abrir la organización y pulsar **Renovar autorización**.
2. Compartir con el responsable el enlace privado generado. Vence a los siete días, queda ligado a esa organización y pierde validez si se revoca el acceso del administrador que lo emitió. No se envía ningún correo automáticamente.
3. La organización lee los datos precargados y responde las siete confirmaciones: organización, direcciones/dominios, responsable, sistemas, datos de destinatarios, cantidad de destinatarios y finalidad. Cada editor aparece exclusivamente al elegir actualizar. Las altas y bajas de destinatarios tienen una decisión independiente de la edición de sus datos.
4. Completar fechas nuevas, abrir nuevamente el Documento Informativo Previo y aceptar la declaración completa. El período anterior y las aceptaciones no se precargan.
5. Revisar el instrumento completo, con el diff y la comparación de períodos. La firma final empieza desmarcada y vuelve a desmarcarse después de regresar y corregir. Recién al marcarla se habilita el envío.
6. Revisar la solicitud en **Solicitudes** o desde la revisión rápida de **Inicio**. Conserva su estado y suma la etiqueta **Renovación sin cambios** o **Renovación con cambios**. Ambas vías muestran el diff y destacan el alcance. Una aprobación aplica la renovación a su organización de origen; no vuelve a pedir crear ni elegir una organización.

## Persistencia y revisión

- Al enviar se insertan una solicitud inmutable y una fila nueva en `organization_authorizations`, con identificador y período propios. El consentimiento y la firma nuevos quedan en el documento de la solicitud. La nueva fila no queda operativamente admitida hasta que el operador aprueba (`authorization_confirmed=false` mientras está pendiente).
- La actualización del perfil, dominios, sistemas y destinatarios se aplica **al aprobar**, en la misma transacción que admite la nueva autorización. De esta manera los cambios pendientes no alteran el alcance operativo vigente antes de su revisión.
- Los destinatarios que cambian de dirección conservan su identificador. Las bajas establecen `is_active=false` y `consent=false`; los registros permanecen. Los sistemas dados de baja permanecen con `is_active=false` y revisión rechazada. Las relaciones anteriores no se eliminan.
- La autorización anterior, sus períodos y los documentos anteriores se conservan. Las relaciones `institutional_recipient_authorizations` fijan la nómina y los datos de cada autorización.
- El diff se calcula en el servidor y rechaza cambios ocultos bajo una respuesta “Sí”. El período, consentimiento y firma siempre son nuevos y no convierten por sí solos una renovación en “con cambios”. Las altas/bajas se comparan por identidad, incluso si el total final de destinatarios no cambia.
- El enlace usa una capacidad aleatoria en el fragmento de URL; el servidor conserva su hash. Los datos privados se consultan mediante cabecera, con `Cache-Control: no-store`. No existe una precarga pública por identificador de organización.
- Se compara la fuente precargada antes de recibir y antes de aprobar. Cambios concurrentes requieren generar una renovación actualizada. Los reintentos conservan la clave y no duplican solicitudes ni autorizaciones. Un enlace ya utilizado informa que la renovación fue recibida.
- Se conservan los permisos LOCAL de direcciones reales. Recibir o aprobar una renovación no crea campañas, activa workers ni envía simulaciones.

## Validación

- **116 pruebas Python** de renovación, inscripción, límites institucionales, creación de campañas y permisos de navegación: aprobadas.
- **PostgreSQL descartable + HTTP real de FastAPI**: precarga privada, diff de servidor, firma nueva, autorización pendiente, aprobación atómica e idempotente, reintentos conflictivos, cambio de correo externo a dominio propio conservando el ID, alta y baja de destinatarios, sistemas, rechazo de fuente desactualizada y de administradores técnicos/roles sin permiso. Autorización anterior preservada; cero campañas y entregas creadas.
- **Navegador automatizado con datos y API sintéticos**, 1440 y 390 px: información inicial sin editores, siete respuestas explícitas, fechas y aceptaciones vacías, edición, altas/bajas, instrumento final, diff y firma desmarcada al volver a revisar; sin desbordamiento horizontal. También se verificaron la etiqueta de bandeja, el diff y el comando de aprobación del operador. Esto no sustituye la aceptación visual manual de Martina.
- Migración aditiva `053_create_authorization_renewals.sql` aplicada en LOCAL: comparación de todas las columnas preexistentes de **79 tablas**, sin alterar sus datos. Se verificó su ejecución repetible en una base descartable.
- Servicio API LOCAL recargado y activos HTTP comparados por SHA-256 con el checkout. Worker de entregas comprobado desactivado antes de la recarga.

Evidencia: `outputs/authorization-renewal/`, con esquema previo sin datos, respaldo de los archivos del runtime, capturas y resultados de interfaz, y verificación de activos servidos. Scripts reproducibles: `validate_authorization_renewals.py` y `verify_authorization_renewals_runtime.py` en `project/hooklight-ai/scripts/`.

Pendiente: revisión visual manual del flujo por Martina. No se realizaron commit, push ni despliegue a producción.

### Corrección del acceso desde Nueva campaña

El acceso “Completar autorización” del modal seguía apuntando a la inscripción vacía. Se conectó con la emisión del enlace privado de renovación para la organización seleccionada. La API informa si existe una autorización anterior confirmada para distinguir renovación de primera inscripción. El texto de renovación ya no pide volver a vincular la organización.

Validación de la corrección: 49 pruebas Python aprobadas y recorrido completo del modal en 1440/390 px con API sintética, incluyendo clic en **Renovar autorización**, apertura del formulario real precargado en otra pestaña, fechas vacías, conservación del nombre de campaña y reintento ante error. Evidencia adicional en `outputs/authorization-renewal/campaign-entry/`.

### Presentación institucional y claridad de la información

Se reformuló la introducción para expresar el objeto del instrumento de renovación y el deber de verificar, ratificar o actualizar el alcance registrado. Las preguntas identifican lo que se ratifica en cada sección; las opciones de respuesta se distinguen visualmente de la información de referencia.

Los datos registrados se agrupan en bloques con etiquetas secundarias, valores destacados y una jerarquía principal para la organización y el responsable. Los sistemas y destinatarios presentan nombre, uso y detalles diferenciados. La sección de correo explica la modalidad declarada —dominio propio, proveedores externos o ambas— y muestra los dominios presentes en las cuentas, con su cantidad de direcciones, diferenciados de los dominios propios autorizados.

Se verificaron los recorridos existentes del formulario y del acceso desde Nueva campaña, y las tres modalidades de correo en 1440/390 px con API sintética, sin desbordamiento. Se inspeccionaron las capturas de introducción, organización y direcciones. Los diez activos servidos por LOCAL coinciden por SHA-256 con el checkout. Evidencia: `outputs/authorization-renewal/presentation/`, `presentation-campaign-entry/` y `presentation-runtime-verification.json`.

### Marcas con logos y decisiones independientes de destinatarios

La información de sistemas utilizados muestra únicamente el nombre y el logo. Se retiraron de esa vista la descripción genérica de uso y la etiqueta de visibilidad. Los logos también aparecen en el catálogo de inscripción, los elementos seleccionados y la revisión final de ambos formularios.

Se incorporaron 100 imágenes PNG locales con procedencia y hash registrados en `app/static/brand-logos/manifest.json`. Se obtuvieron desde los sitios públicos del catálogo y se agregó ITC Internet & Energía de Mendoza. ARCA utiliza su [logo institucional actual](https://www.arca.gob.ar/frameworkAFIP/img/logo_arca_blanco.svg), convertido a PNG local. Las marcas sin imagen disponible muestran iniciales; el navegador no consulta servicios externos de logos. Los logos blancos usan un fondo con contraste.

La nómina detallada se presenta una sola vez. Debajo se distinguen **1. Datos de las cuentas actuales**, que despliega exclusivamente los campos de las cuentas existentes, y **2. Altas y bajas de destinatarios**, que muestra los totales y despliega una lista compacta con Dar de baja/Restablecer y formularios para nuevas cuentas. Las cuentas existentes conservan su identificador. La forma de uso personal/compartida se deriva de las cuentas incluidas; no requiere responder otro selector duplicado. Volver a mantener la nómina excluye las altas pendientes del envío y restablece las cuentas originales.

Validación: 53 pruebas Python aprobadas; recorridos de renovación e inscripción en 1440/390 px con API sintética; apertura desde Nueva campaña; logos de las diez marcas del ejemplo; datos existentes, altas, bajas, restablecimiento y cancelación de cambios de nómina; diez documentos generados por el navegador validados contra el contrato Python. Evidencia en `outputs/authorization-renewal/brands-recipients/` y `brands-recipients-entry/`. La comprobación HTTP adicional compara los activos y todos los PNG servidos con sus hashes locales. La aceptación visual manual permanece a cargo de Martina.
