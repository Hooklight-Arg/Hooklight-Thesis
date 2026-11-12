# Prueba integral ficticia LOCAL — guía manual

Preparación verificada el 07/10/2026: API LOCAL safe, captura en Mailpit,
worker automático deshabilitado, envío externo bloqueado. Groq conserva su
credencial/modelo existentes. No usar datos de personas o empresas reales.

## Recorrido exacto

1. Abrir **http://127.0.0.1:8010/intake/**. Abrir el Documento Informativo Previo.
   Usar una organización inventada con nombre nuevo, por ejemplo **Aula ficticia**,
   dominio **aula.example.org**, contacto **Ana Ejemplo / Dirección ficticia /
   ana@aula.example.org**, rubro/ubicación y sistema **Portal Aula ficticio**.
   Incorporar una persona inventada con **eva@aula.example.org** y una casilla
   **mesa@aula.example.org** si se desea modalidad mixta. Todos los dominios y
   direcciones de esta etapa deben estar bajo **example.org/com/net**.
2. Elegir inicio **hoy** y fin **hoy + 7 días**, completar el objetivo, marcar el
   consentimiento, **Revisar instrumento de autorización**, revisar y **Firmar
   y enviar definitivamente**. Se recibe solicitud/PDF; todavía no existe una
   organización nueva, campaña ni envío. Si hay pérdida de respuesta, reintentar
   la misma firma: su clave se conserva en el navegador.
3. En **http://127.0.0.1:8010/operator/** ingresar con la cuenta administradora
   existente. **Solicitudes → Solicitudes del formulario → Aula ficticia**.
   Verificar datos, personas/casillas, objetivo, período y sistemas; pulsar
   **Aprobar solicitud y sistemas** y confirmar.
4. Elegir **Crear organización ficticia con estos datos** y escribir
   **CREAR ORGANIZACIÓN FICTICIA**. Para una organización ya existente, buscarla,
   seleccionarla, pulsar **Vincular organización elegida** y escribir
   **VINCULAR ORGANIZACIÓN**. Vincular no reemplaza su perfil ni datos históricos;
   diferencias en sistemas/personas requieren revisar el conflicto, no se pisan.
5. Pulsar **Crear campaña en esta organización**. Elegir el nombre humano y
   **Crear campaña**. Autorización, período, objetivo y dificultad vienen de la
   solicitud aprobada. Abrir **+ Nuevo correo**, elegir nombre y **Crear correo**;
   su contexto inicial está precargado desde el objetivo de la campaña.
6. En el correo: **Destinatarios**, marcar las direcciones ya incorporadas desde
   el formulario y **Guardar destinatarios**. Volver a **Contenido → Generar
   contenido con Groq → Generar versión**. Esto sólo genera/persiste contenido;
   no envía. Si Groq falla, se informa el error y no se presenta un fallback como
   generación Groq. Inspeccionar asunto/remitente y cada contenido personalizado
   mediante el selector; pulsar **Aprobar** y confirmar.
7. Volver a la campaña. Expandir **Seleccionar correos para programación**,
   marcar los correos elegidos, **Previsualizar selección → Confirmar selección
   para ejecución**. Aprobar contenido y elegir qué ejecutar son pasos distintos.
8. Abrir **Programación**. Fechas autorizadas y primer horario sugerido están
   precargados. Revisar un horario futuro entre **07:00 y 23:00 de Buenos Aires**;
   **Previsualizar → Agendar sin enviar → Activar campaña → Autorizar campaña**.
   La agenda respeta una entrega/minuto y un correo por destinatario/día; varios
   correos para la misma dirección necesitan varios días. Nada se captura antes
   de la hora programada.
9. Cuando venza el horario de las entregas que se desean comprobar, pulsar
   **Ejecutar envíos vencidos en Mailpit**, escribir **ENVIAR A MAILPIT** y confirmar.
   **Actualizar estado** muestra capturado/incierto. Abrir **http://127.0.0.1:8025**,
   abrir los mensajes recibidos y revisar el cuerpo HTML. Cargar imágenes locales
   si Mailpit las bloquea, y pulsar el enlace educativo de cada mensaje para
   comprobar apertura/clic. No ejecutar Link Check sobre otros mensajes.
10. **Resultados e informe → Consultar**. Comparar envíos, aperturas y clics con
    las direcciones de la prueba; una casilla compartida cuenta como una dirección,
    no como sus usuarios estimados. Después del tracking: **Cerrar resultados**,
    motivo de al menos 10 caracteres y confirmación; **Descargar PDF**. El cierre
    deja de admitir nuevas entregas/interacciones para esa campaña.
11. Para otra prueba, abrir la misma organización y **+ Nueva campaña**. Reutilizar
    su autorización vigente, elegir otro nombre y repetir desde el correo. No hay
    cupo global de un solo correo: cada ejecución necesita su selección, agenda
    y autorización propias. Una sesión vencida requiere ingresar nuevamente;
    recursos/decisiones/agenda ya confirmados siguen persistidos.

La generación requiere fijar destinatarios primero porque B05 produce contenido
personalizado para el conjunto B06. Los datos se toman del formulario: no se
vuelve a cargar la nómina, autoridad, sistemas, objetivo ni período. Los pasos de
selección y confirmación son decisiones humanas, no recarga de esos datos.

## Comprobaciones de aceptación

En desktop y **390×844**: listas/breadcrumbs/sidebar coherentes, datos reflejados
en Solicitudes/Organization/Campaign/Email, selección sin mezcla de campañas,
preview/historial exactos, controles accesibles, sin overflow de página. Al enviar,
verificar el nombre de campaña, cantidad y horario, **LOCAL SAFE / Mailpit**.
Presionar otra vez no duplica una unidad ya capturada. Una operación incierta no
se resetea ni se reenvía: se conserva para conciliación.
Los eventos y el cierre se muestran en horario de Buenos Aires, incluso si el
navegador usa otra zona. Resultados identifica Mailpit desde las entregas
persistidas; la captura local no acredita entrega de un proveedor externo.

Los estados previos y los nombres QA existentes permanecen. La organización de
este ensayo se clasifica explícitamente como **Demostración**, sin inferirlo por
el nombre; habilitar **Filtros → Incluir pruebas** para verla en los directorios.

## Ensayo técnico ya realizado y límites

- Organización creada desde formulario: **Laboratorio ficticio Faro**,
  `60e3c04d-2823-4fb2-be58-435f155dc772`.
- **Ensayo validado ficticio Mailpit**:
  `193a509f-7753-58b2-85d2-b26919e01ca1`.
- **Segunda prueba ficticia Mailpit**:
  `f376ab82-ee23-5433-8ca0-314eda45e8c5`.
- Dos correos/2 versiones, 1 persona y 1 casilla; **4 capturas SMTP Mailpit**,
  **4 aperturas + 4 clics**, dos cierres/PDFs. Groq real, modelo configurado
  `openai/gpt-oss-120b`; ninguna generación se atribuyó falsamente a Groq.
- Primera prueba técnica con Mailpit apagado: entrega incierta conservada,
  campaña desactivada desde UI, sin reintento ni borrado. No pertenece a los dos
  recorridos exitosos. El chequeo SMTP NOOP ahora bloquea antes de reservar una
  entrega nueva si el buzón no está disponible.

Pruebas/evidencia: `outputs/fictitious-e2e-20261007/`; detalle en la nueva adenda
de AUDITORIA_FINAL.md. Los comandos de negocio se probaron desde UI autenticada
con JWT temporal de un administrador existente, sin leer/cambiar credenciales.
Tracking firmado se contrastó además por HTTP real; lector Mailpit real inspeccionado.
La aceptación UX humana sigue pendiente de este recorrido manual.

El guard singleton del envío real histórico se conserva como evidencia/compatibilidad.
Las campañas nuevas usan autorización B08–B10 por agenda/ejecución/unidad y no lo
consumen ni dependen de que esté libre. **Mailgun/envío externo de la arquitectura
nueva sigue bloqueado en esta fase**: no se declara habilitada una operación con
empresa real ni se ejecutan preparaciones de VPS/túnel/DNS.

Hooklight Guard (producto), sus datos y funciones no se modificaron. No se borró
QA, no se resetearon guards, no se activó WF9, no se cambiaron secretos ni hubo
commit/push. El perfil LOCAL instalado es
`project/hooklight-ai/docker-compose.fictitious.yml`, aplicado junto a los dos
Compose base; no requiere comandos durante este recorrido. Volver a live no se
realiza automáticamente al cerrar una prueba.
