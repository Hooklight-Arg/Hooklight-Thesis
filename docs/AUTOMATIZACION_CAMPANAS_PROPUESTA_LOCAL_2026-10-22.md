# Automatización de campañas: candidato para revisión LOCAL

Fecha: 22/10/2026. Estado actual: **instalado en LOCAL con autorización posterior de Martina**, con Mailpit activo y Mailgun preparado para cambio explícito. Sin commit ni push. Ver [instalación y comprobaciones](INSTALACION_CAMPANAS_LOCAL_2026-10-22.md) y [resultado de la prueba real previa](PRUEBA_N8N_MAILPIT_CAMPANA_2026-10-22.md). El resto de este documento conserva el plan y la evidencia de la etapa candidata.

## Flujo propuesto y probado

1. **Aprobación de autorización en una organización existente:** registrar la aprobación y crear un único borrador en la misma transacción. Una renovación aprobada también dispara esta operación. Si una versión anterior del intake ya creó una campaña para esa autorización, reutilizarla y preservar su nombre y contenido.
2. **Solicitud nueva sin organización:** conservar la elección humana de crear o vincular la organización. La aprobación inicial todavía no tiene empresa ni autorización materializada; el borrador nace automáticamente al completar esa admisión. Se elimina el paso adicional B03 en este recorrido. La solicitud vinculada ofrece abrir su campaña automática.
3. **Defaults:** autorización recién aprobada, dificultad del formulario con Media por defecto, fechas autorizadas, finalidad y destinatarios autorizados. Nombre “Simulación {Empresa}”; si la empresa ya tiene campañas, agregar mes/año y un contador ante otra colisión.
4. **Preparación:** crear hasta cuatro correos con escenarios distintos y contenido personalizado por destinatario; usar menos si el período tiene menos de cuatro días. Mantener como máximo un correo por día y destinatario. Recorrer la generación existente por n8n y calcular una propuesta de programación. Conservar IDs y pasos completados ante un fallo; nunca reemplazar automáticamente una revisión ya existente ni aprobarla.
5. **Revisión administrativa:** editar nombre, dificultad, período y finalidad desde la campaña; editar contenido y destinatarios desde cada correo; ajustar la agenda desde Programación. Los destinatarios deben conservar autorización y consentimiento. Un cambio de dificultad/finalidad obliga a generar y revisar contenido actualizado. Los cambios invalidan la propuesta inicial de agenda, cuya confirmación posterior usa el circuito existente de selección y programación.
6. **Aprobación individual o en lote:** ambas opciones permanecen disponibles. El lote muestra tres correos de muestra, con selector de destinatario, y todas las excepciones con enlace de revisión individual. Aprueba solamente `ready_for_batch_approval`; `needs_review` queda fuera del lote. Se vuelve a validar contenido, destinatarios, versiones y hash del lote al confirmar. El lote completo se revierte si falla cualquier decisión.
7. **Inicio:** se mantienen selección, confirmación de agenda y activación humana del circuito existente. PostgreSQL bloquea el arranque si cualquier correo actual sigue sin aprobación válida, incluso si no fue seleccionado para ejecutar. No hay autoaprobación.
8. **Inicio y fin por empresa:** las transiciones reales `running` y `completed` crean una única notificación del panel, un evento de Actividad y un trabajo de correo al responsable de la autorización. El aviso de fin corresponde al cierre `completed`, incluido el período de observación existente. Se mantienen separados los avisos previos y el informe de resultados.

## Archivos del candidato

| Área | Archivos principales |
|---|---|
| Creación y preparación | `campaign_automation.py`, `campaign_creation.py`, `institutional_requests.py`, `operator_repository.py`, `main.py` |
| Revisiones y aprobación | `campaign_batch_reviews.py`, `campaign_reviews.py`, `campaign_revisions.py`, `campaign_emails.py` |
| Dificultad y renovación | `static/intake.html`, `static/intake.js`, `static/intake-renewal.js`, `static/renewal-diff.js`, `authorization_renewals.py` |
| Revisión del operador | `static/operator-flow.js`, `static/operator.js`, `static/operator-navigation.js`, `static/operator.css` |
| Avisos de lifecycle | `operator_notifications.py`, `authority_notification_templates.py`, `campaign_schedule_repository.py` |
| Persistencia | `project/sql/schema/062_create_campaign_automation.sql` |
| Pruebas | `tests/test_campaign_automation.py`, `tests/campaign_automation_ui.cjs`, `scripts/validate_campaign_automation.py` |

La migración 062 es aditiva e idempotente. También adapta la comprobación del snapshot de destinatarios anterior a sedes: verifica la dimensión de sede contra la sede real del destinatario, conservando RLS y el alcance de la autorización. La prueba de integración encontró esta incompatibilidad en el esquema LOCAL actual; no se modificó una migración histórica.

## Evidencia

| Comprobación | Resultado |
|---|---|
| Suite enfocada de contratos, roles, campañas, revisiones, renovaciones y avisos | **156 pasaron, 1 omitida** |
| PostgreSQL + API con datos ficticios | **26 comprobaciones pasaron** |
| Controladores reales de UI con respuestas aisladas | **4 comprobaciones pasaron**, a 1440 y 390 px |
| Variante personalizada | 4 correos distintos por cada una de 2 personas y 1 casilla compartida; 12 artefactos y 12 horarios propuestos |
| Aprobaciones | Individual disponible; 3 validados y 1 excepción; lote excluye la excepción; reintento no duplica decisiones |
| Atomicidad | Fallo en el segundo correo revierte todo el lote |
| Creación | Reintentos concurrentes producen una campaña; renovación conserva nueva dificultad; reutilización de borrador previo sin duplicarlo |
| Inicio | Un correo adicional sin aprobar bloquea el arranque en PostgreSQL |
| Lifecycle | Correo MIME capturado, notificación y Actividad sin duplicados en dos campañas sintéticas |
| Preservación | **89 tablas del LOCAL habitual sin cambios**; base descartable eliminada; índice de Git y dashboard de Grafana con el mismo SHA-256 |

La suite adicional `test_operator_api.py` encontró una falla anterior en `test_operator_static_assets_are_available`: busca `id="header-navigation"`, que no existe en el HTML actual. El candidato no modifica `operator.html`; no se corrigió ese contrato ajeno al alcance. Las otras 45 pruebas de esa ejecución pasaron.

Los resultados están en [integración](../outputs/campaign-automation-review-20261022/final-integration/integration-results.json), [preservación](../outputs/campaign-automation-review-20261022/final-integration/preservation-results.json), [suite enfocada](../outputs/campaign-automation-review-20261022/unit-results.xml), [UI](../outputs/campaign-automation-review-20261022/ui-results.json) y [archivos protegidos](../outputs/campaign-automation-review-20261022/protected-results.json).

## Vistas del candidato

Las capturas usan los controladores y estilos reales, con datos ficticios exportados por la prueba PostgreSQL. No representan aceptación manual ni un cambio instalado en `localhost:8010`.

- [Revisión y configuración en escritorio](../outputs/campaign-automation-review-20261022/campaign-review-1440.png)
- [Revisión y configuración en móvil](../outputs/campaign-automation-review-20261022/campaign-review-390.png)
- [Muestra con revisión individual](../outputs/campaign-automation-review-20261022/batch-sample-390.png)
- [Excepción para revisión individual](../outputs/campaign-automation-review-20261022/batch-exception-390.png)
- [Dificultad en el formulario](../outputs/campaign-automation-review-20261022/intake-difficulty-390.png)

## Límites de esta validación y decisión pendiente

En la validación inicial, la generación se probó con el generador LOCAL real y persistencia real de revisiones. La frontera de n8n se simuló, incluido un fallo inicial; no se llamó a Groq ni a búsquedas públicas. Esa evidencia inicial no acreditaba una ejecución real de n8n. La prueba posterior autorizada sí ejecutó n8n activo y SMTP real contra Mailpit en un entorno descartable: [resultado, límites y capturas](PRUEBA_N8N_MAILPIT_CAMPANA_2026-10-22.md). Ninguna de las dos evalúa una respuesta actual del proveedor IA externo.

Se conservan los permisos existentes: preparación/generación para administrador o gestor; aprobación individual y en lote para administrador o aprobador. El reintento de una preparación mantiene el actor de la operación original para respetar los recibos idempotentes. Si una cuenta con rol exclusivamente aprobador aprueba un intake antiguo, puede crearse el borrador, pero la preparación no obtiene permisos de gestión por esa aprobación. Ese caso requiere resolver la delegación de generación antes de habilitar el candidato para ese rol.

La automatización del candidato requiere `HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED=true` en ambiente LOCAL; por defecto queda deshabilitada. No se cambió la configuración efectiva habitual. Para instalar después de la confirmación habrá que aplicar **062 y 063**, sincronizar los archivos del candidato y comprobar sus hashes servidos y callbacks. La prueba con n8n activo encontró y corrigió en el candidato la comparación de sedes de selección/agenda/ejecución (063), y agregó un adaptador de avisos n8n + Mailpit con opt-in `HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED=true` y WF15. Este último corresponde solo a `local_safe` + `mailpit`; no debe activarse junto al WF13 Mailgun, que comparte su webhook.

Grafana, producción, Guard, correos reales, documentos históricos y el índice de Git quedaron preservados. Tras esta etapa, Martina aprobó la instalación LOCAL: ver [estado instalado](INSTALACION_CAMPANAS_LOCAL_2026-10-22.md).
