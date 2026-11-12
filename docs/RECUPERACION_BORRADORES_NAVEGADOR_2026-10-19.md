# Detección de borradores por navegador

Implementación y carga en el servicio LOCAL: 19/10/2026. Sin migraciones ni cambios de modo, transporte o worker de simulaciones.

Al guardar correctamente, el formulario escribe una única referencia en `localStorage`, clave `hooklight_intake_draft_reference_v1`: `draft_id`, `token` firmado y `saved_at` devuelto por backend. No se escriben organización, responsables, destinatarios ni el snapshot. Todos los accesos están protegidos con `try/catch`.

Al abrir el formulario con referencia, se valida el token mediante `/intake/drafts/resume`. La respuesta contiene únicamente metadatos. Si sigue vigente, aparece arriba: “Detectamos un borrador guardado el [fecha]. ¿Querés retomarlo o empezar de nuevo?”, con **Retomar** y **Empezar de nuevo**. La fecha mostrada procede del backend, en horario argentino. El formulario permanece sin cargar los datos del borrador hasta pulsar Retomar.

Retomar vuelve a validar el token y solicita el snapshot. La lectura y la eliminación explícita aceptan `X-Hooklight-Draft-Code`: el backend verifica la misma firma existente, nunca autoriza por UUID solo y nunca recurre a una cookie diferente si se envió un token inválido. Esto evita mezclar borradores si otra pestaña cambia la cookie. Recuperar no conserva consentimiento ni firma anteriores.

Empezar de nuevo borra la referencia local, limpia el formulario y la revisión pendiente; no hace DELETE ni modifica el borrador del servidor. Una cookie restante no vuelve a mostrar automáticamente el aviso al recargar. El enlace/código conserva su función de respaldo. La eliminación definitiva existente sigue disponible como acción separada al pie del formulario.

Las referencias vencidas o inválidas se descartan. Ante error transitorio se conserva la referencia para reintentar al recargar. Si localStorage está bloqueado, el formulario sigue funcionando y la recuperación explícita por enlace/código continúa disponible. El ingreso de código entrega el token en un fragmento que el formulario elimina inmediatamente de la URL antes de verificarlo. Las respuestas tardías no vuelven a cargar un borrador después de elegir empezar de nuevo.

El puente de migración de copias antiguas permanece: solo elimina una copia local antigua después de confirmar su guardado en servidor. La nueva referencia no sustituye las comprobaciones de autorización o versión del backend.

Validación:

- **57 pruebas Python aprobadas**, incluyendo borradores, intake y configuración de limpieza.
- Navegador headless a **1440 y 390 px**: detección sin cookie, metadatos sin cargar destinatarios, Retomar con un clic cuando el formulario está limpio, empezar de nuevo sin DELETE, respaldo desde otro navegador, referencias inválidas/vencidas, fallo 503 y localStorage bloqueado. Sin errores JS ni desbordamiento horizontal; capturas revisadas.
- PostgreSQL descartable con HTTP real: token firmado sin cookie, UUID/token alterado rechazado incluso con otra cookie válida, metadatos sin snapshot, concurrencia, vencimiento, envío/aceptación y recuperación existentes. Correos sintéticos capturados en Mailpit y limpiados; base descartable eliminada.
- Cinco assets HTTP y el módulo backend servidos contrastados por SHA-256 con el checkout. El worker sigue desactivado y el perfil de transporte conserva sus valores previos. No hubo correo externo, activación de workflows, stage, commit ni push.

Evidencia: `output/browser-draft-reference-qa/` (`checks.json`, `postgresql-checks.json`, `runtime.json` y capturas). Respaldo previo del código del servicio: `output/browser-draft-reference-before.zip`. Las pruebas de UI son sintéticas y no reemplazan la revisión manual de Martina.
