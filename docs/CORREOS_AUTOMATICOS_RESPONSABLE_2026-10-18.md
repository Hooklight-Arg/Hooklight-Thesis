# Tres correos automáticos al responsable autorizado

Implementación LOCAL, 18/10/2026. Los textos provistos están versionados en `authority_notification_templates.py`; no se utiliza IA para narrarlos. Solo se sustituyen organización, responsable, fecha inicial, fecha final y contacto. Se entrega una alternativa de texto y otra HTML, con el énfasis profesional del original.

## Disparadores y destinatario

- **Previo al inicio:** 09:00 de Argentina del día anterior a la fecha inicial. Vence a las 00:00 del día de inicio: nunca se envía tardíamente como aviso previo.
- **Próximo a finalizar:** 09:00 de Argentina del día anterior a la finalización. Vence al finalizar el período autorizado. Si los resultados ya se cerraron, se suprimen los avisos previos aún pendientes para evitar mensajes fuera de orden.
- **Informe:** requiere cierre acreditado y al menos 72 horas desde el último envío efectivo. Se genera el PDF antes de reclamar el aviso y se adjunta como `application/pdf`; un fallo de generación conserva la cola y no envía un correo incompleto.

El destinatario se obtiene exclusivamente de `organization_authorizations.authority_email`, asociado a la autorización exacta de la campaña y a la misma organización. El nombre del responsable sale de esa autorización. Las fechas son las de la campaña y se comprueba que estén dentro del período autorizado. El contacto se configura mediante `HOOKLIGHT_AUTHORITY_CONTACT` (valor predeterminado: `hooklightar@gmail.com`). No se admiten contenido ni destinatarios desde una petición de usuario.

## Integración

- `campaign_scheduler.py` resuelve el calendario y reutiliza la zona argentina y el margen de 72 horas.
- `campaign_schedule_repository.py` mantiene la cola y el cierre automático, con evidencia terminal de ejecución. Nunca reclama ni ejecuta una entrega de simulación.
- `administrative_notifications.py` aporta conexión y preflight SMTP administrativo LOCAL.
- `main.py` incorpora un worker independiente, con comprobación cada 30 segundos y sin intervención del operador por cada correo.
- `pdf_documents.py` genera el informe institucional a partir del total de `campaign_metrics`, cargado mediante el lector de informe final. La proyección de salida contiene solo organización, período y totales/tasas; excluye nombres, correos de participantes, títulos de campaña o revisión, notas, identificadores individuales y contenido libre de investigación. Los clics se consideran también evidencia de apertura única.

El cierre automático se limita a campañas inscriptas en este circuito, con autorización vigente, sin entregas/intenciones pendientes o inciertas y transcurridas 72 horas del último envío efectivo. Un envío demorado amplía la ventana de observación. El cierre y su motivo se registran en las transiciones existentes.

## Persistencia y límites

La migración aditiva `055_create_authority_campaign_notifications.sql` crea inscripciones y cola. Las nuevas activaciones autorizadas inscriben la campaña; no se inscriben ni encolan automáticamente campañas históricas. Las claves de organización/campaña/autorización son coherentes por FK. RLS limita la lectura de estos registros al administrador autenticado de la organización; no hay API pública para preparar un envío arbitrario.

La unicidad por campaña/autorización/tipo y la reclamación con bloqueo impiden duplicados por concurrencia o reinicio. Antes de reclamar se verifica el transporte y se revalida la fuente. El mensaje y el adjunto quedan ligados por hash a su contexto. Un fallo previo a la reclamación puede reintentarse después de cinco minutos; una respuesta incierta o una reclamación interrumpida queda como `uncertain`, sin reenvío automático. Una revocación o cambio de contexto impide liberar contenido obsoleto.

Los avisos son administrativos: no llevan píxel ni enlace de tracking de campaña y no insertan eventos o entregas de simulación.

## Estado verificado del entorno

La configuración de avisos es `HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED=true` por defecto **solo bajo `local_safe` y transporte Mailpit**. Puede cerrarse con `false`. La prueba descartable recorrió el circuito completo en ese perfil.

La instancia que estaba activa al finalizar este trabajo usa **`local_live_test` / Mailgun**. Por ello los avisos externos permanecen bloqueados: requieren además `HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED=true`, cuyo valor predeterminado es **false**, perfil válido y responsable incluido en la autorización LOCAL de direcciones. No se cambió el modo, el guard ni el worker de simulaciones (desactivado).

El adaptador externo está preparado mediante los callbacks firmados `/internal/n8n/authority-notifications/prepare` y `/complete`, más `Workflow 13 - Hooklight Authority Campaign Notifications.json`, guardado **inactivo en `import-disabled`**, sin importarlo ni activarlo. Reutiliza la credencial cifrada de Mailgun ya referenciada por el flujo administrativo y convierte el PDF en un adjunto binario. Solo se entrega contenido persistido tras volver a verificar identidad, autorización, credencial y hash; la capacidad de preparación es de un solo uso. Los receipts firmados quedan en una tabla administrativa propia incorporada por la migración `056`, sin eventos de campaña. La habilitación del proveedor y la importación/activación del flujo son configuración de despliegue, no acciones del operador por cada correo. No se realizó una prueba de entrega real Mailgun ni se habilitaron esos controles.

## Evidencia

- **103 pruebas** de avisos, notificaciones existentes, API, métricas y worker de simulaciones. Incluyen cierre del adaptador externo, envío exclusivo de referencias al orquestador firmado, rechazo de destinatarios arbitrarios y estructura del flujo inactivo con adjunto. Para la extracción de texto PDF se usó `pypdf` del runtime de trabajo, sin agregar una dependencia de producción.
- Base PostgreSQL descartable con tres capturas SMTP reales en **Mailpit** y destinatario sintético. Dos ticks concurrentes produjeron un solo aviso de finalización; las repeticiones de tick no duplicaron correos.
- Cierre automático en el instante esperado a partir del último envío efectivo. Rechazo de aviso vencido, autorización revocada, contexto cambiado e inscripción de otra organización. Recuperación de reclamación interrumpida como `uncertain`, sin reenvío.
- PDF recuperado del MIME recibido y contrastado con el hash persistido. Render de una página revisado; contenido exclusivamente agregado. Fallo de SMTP antes de reclamar y fallo de PDF probados separadamente.
- La instalación de `055` conservó hashes/conteos de **80 tablas existentes**; la de `056`, los de **82 tablas existentes**, con cero inscripciones o correos históricos. Base descartable eliminada y únicamente los tres mensajes propios de QA eliminados de Mailpit.
- Código del contenedor contrastado por SHA-256 con los siete archivos del checkout. Índice Git sin cambios; sin stage, commit ni push.

Evidencia local: `C:\Users\marti\.codex\visualizations\2026\10\18\01a1510f-4342-7001-9f1d-f262ab1a5037\authority-final-verified` (tres muestras EML, informe PDF y `checks.json`). `authority-runtime.json` registra el perfil efectivo y el cierre del envío externo.
