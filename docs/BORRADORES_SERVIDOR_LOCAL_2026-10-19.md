# Destinatarios y borradores en el servidor LOCAL

Implementación del 19/10/2026 contra el backend y PostgreSQL existentes. No requiere producción.

## Formulario

- Destinatarios sigue el orden origen → uso → carga. La explicación de cuenta personal/compartida está inmediatamente antes del selector de uso, dentro de su pregunta. La ayuda contextual menciona el dominio propio, Gmail/Outlook o ambos, según el origen elegido.
- “Guardar y continuar después” está al final del formulario. Se informa que el borrador contiene destinatarios, su retención y que no constituye una autorización hasta revisar, firmar y enviar.
- Arriba solo aparece un aviso compacto con fecha, Retomar y Descartar cuando existe un borrador accesible mediante cookie privada o enlace recibido. No hay selector vacío ni búsqueda pública de nóminas por correo.
- Se conservan fichas parciales, casillas compartidas, filas importadas y sus posiciones, dominios, sistemas, logo, fechas y finalidad. Al retomar se vuelve a exigir lectura, consentimiento y firma. Las fechas y los duplicados se verifican al revisar/enviar.
- Los borradores nuevos no se escriben en `localStorage`. Si existe una copia de la implementación anterior, se ofrece migrarla explícitamente. Solo se elimina esa copia después de confirmar el guardado en la base; un error conserva los datos anteriores. La revisión transitoria en `sessionStorage` sigue permitiendo volver a corregir en la misma pestaña; no es el mecanismo de guardado del borrador. Abrir otro enlace privado limpia esa revisión previa.

## Persistencia y acceso

La migración aditiva `057_create_intake_drafts.sql` crea `intake_drafts` e `intake_draft_keys`. La organización normalizada y el correo del responsable forman una identidad única. Conocer esos dos datos no permite leer, reemplazar ni descartar un borrador existente.

El código privado combina un identificador aleatorio y HMAC-SHA256 con una clave aleatoria privada del backend, persistida en PostgreSQL. No se almacena el código de acceso en las filas. Ambas tablas tienen RLS forzado y carecen de permisos para PUBLIC y `hooklight_rls_runtime`. No se proyectan borradores a campañas, participantes, Grafana ni al panel de autorizaciones recibidas.

El enlace lleva el código en el fragmento `#draft=…`; no aparece en rutas, consultas HTTP ni registros de acceso. El navegador lo canjea mediante POST, limpia el fragmento y recibe una cookie HttpOnly, SameSite=Strict, limitada a `/intake`, Secure cuando se usa HTTPS. Las escrituras rechazan orígenes cruzados. Los endpoints tienen límites por IP y el envío del enlace, además, un intervalo mínimo de cinco minutos por borrador.

Un navegador nuevo puede usar el mismo enlace o ingresar el código en `/intake/resume`. Debe poder acceder al mismo servidor LOCAL; `127.0.0.1` de otro equipo no apunta al equipo que aloja Hooklight. La URL base se obtiene de `HOOKLIGHT_LOCAL_BASE_URL`. El código permite continuar usando la dirección del servidor que corresponda, sin depender del almacenamiento del primer navegador.

Cada guardado utiliza la versión esperada: si otra pestaña o dispositivo guardó cambios, se rechaza el reemplazo y se pide retomar la versión vigente. Una identidad existente sin código tampoco se sobrescribe; se ofrece reenviar su enlace al responsable. La respuesta de reenvío es genérica para identidades existentes y ausentes.

### API

- `POST /intake/drafts`: guarda datos parciales; devuelve fecha, vencimiento, versión, resultado del envío y código privado al navegador que guarda.
- `GET /intake/drafts`: devuelve únicamente existencia y metadatos del borrador autorizado por cookie. `?load=true` obtiene los datos al elegir Retomar.
- `POST /intake/drafts/resume`: canjea un código vigente por cookie.
- `POST /intake/drafts/recover`: solicita el enlace para organización y correo; no devuelve código ni datos personales.
- `DELETE /intake/drafts`: descarta el borrador al que da acceso la cookie, conservando los datos visibles del formulario.

## Correo en este entorno

El backend genera y envía el mensaje de recuperación a la dirección del responsable mediante el SMTP LOCAL de Mailpit. El mensaje contiene enlace, código privado, retención y advertencia de confidencialidad; no incluye la nómina. Se informa explícitamente en la interfaz que el correo se captura en Mailpit, disponible en `http://127.0.0.1:8025`.

Este transporte de borradores es independiente del modo de campañas, que permanece `local_live_test`/Mailgun. No se cambiaron su modo, permisos, guard, trabajadores ni workflows. **No se implementó ni habilitó entrega externa de códigos por Mailgun en este bloque**: una casilla real de Gmail/Outlook no recibirá estos mensajes desde la instalación LOCAL. Se puede recuperar el código desde Mailpit o conservar el que muestra el guardado. Si el SMTP falla, el borrador permanece en PostgreSQL y la interfaz informa que el envío no fue confirmado, sin simular una entrega.

## Retención

- La validez vence a los **14 días desde el último guardado**. Los datos vencidos dejan de ser accesibles inmediatamente.
- Un proceso de limpieza al iniciar el backend y cada cinco minutos elimina físicamente los borradores vencidos. Las operaciones de borrador también ejecutan limpieza. No envía correos ni activa campañas.
- Una recepción exitosa de la autorización elimina el borrador de la misma organización y responsable **dentro de la transacción de recepción** mediante `hooklight_delete_submitted_draft`. Una recepción rechazada conserva el borrador. Repetir una recepción ya confirmada no elimina un borrador nuevo posterior.
- Descartar elimina la fila y todo su contenido. Los documentos de autorización ya enviados conservan su tratamiento previo: no son borradores.

## Evidencia LOCAL

- Pruebas de contrato/API de borradores y regresión de intake, renovación y notificaciones: 107 aprobadas; una advertencia previa de ReportLab.
- `validate_intake_drafts.py`: base PostgreSQL descartable con el esquema actual, migración idempotente y SMTP real hacia Mailpit. Verifica recuperación sin almacenamiento previo, bloqueo de código alterado, metadatos sin nómina, identidad insuficiente para sobrescribir, dos actualizaciones paralelas con una única ganadora, RLS privado, correo sin destinatarios de la simulación, recepción rechazada/aceptada, replay, vencimiento y descarte. Una falla del correo posterior al guardado conserva la recepción del código y la cookie. Elimina su base y exclusivamente sus capturas de correo.
- Migración instalada en `hooklight_app`: hashes/conteos conservados de **83 tablas preexistentes**; ninguna organización, campaña o autorización histórica alterada; ningún borrador real creado por la instalación.
- Navegador automatizado con API simulada, 1440 y 390 px: origen/uso/carga, ayudas adaptadas, guardado al final, aviso condicional, recuperación del formulario, método y nómina sin pérdidas, errores de fechas y duplicados. La recuperación por enlace/código, la eliminación de revisión anterior y la migración de copias viejas tienen cobertura adicional.

- Backend real `127.0.0.1:8010`: guardado parcial, recuperación desde un cliente sin cookie y descarte, con una captura real de Mailpit. Se eliminaron exclusivamente la fila y el correo sintéticos de esa prueba. Los hashes/conteos de nueve tablas fuente y claves se conservaron. Estado `ready`, modo `local_live_test`, Mailgun para campañas, workers de campañas y correos de autoridad desactivados. No quedaron bases descartables de estas pruebas.
- Regresión visual de renovación, 1440 y 390 px: precarga, ratificaciones, altas/bajas, fechas y firma, tres orígenes y revisión en Operador; API simulada, sin enviar autorizaciones.

Evidencia: `C:\Users\marti\.codex\visualizations\2026\10\18\01a1510f-4342-7001-9f1d-f262ab1a5037`, carpetas `server-drafts-postgres-final`, `server-drafts-ui`, `server-draft-recovery-ui`, `server-draft-renewal-regression` y archivo `server-drafts-runtime.json`. La validación automatizada no reemplaza la revisión visual manual de Martina.

## Trabajo simultáneo de retención

Mientras se cerraba la verificación, Martina confirmó que otro chat estaba modificando la retención. Se preservaron sus cambios en el checkout (`intake_drafts.py`, `main.py`, `intake.html`, `intake-resume.html`, configuración y nuevos módulos de mantenimiento). **No se copiaron al backend esos cambios en curso**. Por lo tanto, el runtime validado aquí mantiene los 14 días de esta implementación, mientras que el checkout puede incorporar retención configurable y dependencias nuevas de aquel chat. Sus pruebas, migración y carga final pertenecen a ese trabajo. Los hashes del JSON de runtime identifican exactamente los archivos que se comprobaron; no deben interpretarse como coincidencia de esos cuatro archivos con el checkout posterior.
