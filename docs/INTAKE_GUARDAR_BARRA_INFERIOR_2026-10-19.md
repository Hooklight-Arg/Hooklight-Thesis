# Guardar y continuar después: barra inferior

Implementado y cargado en el servicio LOCAL el 19/10/2026.

- Aviso discreto al inicio del formulario: “¿No tenés todos los datos a mano? Podés guardar y seguir después en cualquier momento.”
- Guardar permanece visible en una barra fija inferior de ancho completo, tanto en escritorio como en móvil. Usa los tokens navy/naranja existentes y respeta las áreas seguras del dispositivo.
- Enlace siempre disponible, sin depender de la detección de borrador: “¿Ya empezaste antes? Ingresá tu código de recuperación.”
- El banner condicional conserva la detección y autorización existentes; ahora pregunta “¿Retomar o empezar de nuevo?”.
- Una sola frase visible explica destinatarios, eliminación y falta de validez hasta revisar, firmar y enviar. En escritorio cabe en una línea; en móvil se ajusta sin truncar ni provocar scroll horizontal.
- La explicación del enlace y código aparece al guardar. La confirmación y el código tienen un panel acotado que se puede cerrar; Guardar y el enlace de recuperación continúan visibles.
- Se quitaron Mailpit/LOCAL del mensaje de guardado, página de recuperación y respuesta pública de reenvío. Los controles técnicos de transporte se conservan.

La barra reserva su altura real mediante ResizeObserver y un espacio inferior de página. Las confirmaciones y el texto móvil pueden cambiar de altura sin tapar el acceso a los últimos campos y a Revisar. Se oculta cuando el formulario deja paso a la revisión de firma y al imprimir. La eliminación definitiva sigue como acción separada al pie del formulario.

Validación:

- 45 pruebas Python aprobadas de borradores e intake; una advertencia previa de ReportLab.
- Navegador headless a 1440 y 390 px y altura reducida a 640 px: barra visible al inicio, mitad y final; enlace disponible sin borrador; revisión final accesible; texto legal dentro del viewport; reserva liberada al ocultarse el formulario; confirmación cerrable y código solo después de guardar.
- Se repitió el circuito sintético de recuperación, tokens, referencias vencidas/falsas, storage bloqueado, empezar de nuevo y respaldo por código. Sin errores JavaScript ni desbordamiento horizontal.
- Capturas de escritorio/móvil revisadas. Esta evidencia sintética no sustituye la aceptación visual manual de Martina.
- Cinco archivos servidos por HTTP comparados por SHA-256 con el checkout. API reiniciada para cargar el mensaje público actualizado. Modo/transporte conservados y worker de simulaciones desactivado; sin activar workflows, correo externo, migraciones, stage, commit ni push.

Evidencia: `output/intake-draft-bottom-bar-qa/`. Respaldo de los cinco archivos anteriores del servicio: `output/intake-draft-bottom-bar-before.zip`.
