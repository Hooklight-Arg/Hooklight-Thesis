# Candidato de campañas instalado en LOCAL

22/10/2026. Instalación autorizada por Martina después de la [prueba real con n8n y Mailpit](PRUEBA_N8N_MAILPIT_CAMPANA_2026-10-22.md).

**Estado: instalado.** La API habitual de `http://127.0.0.1:8010` ejecuta el candidato y responde `ready`. El perfil activo es **`local_safe` + Mailpit**. El perfil **`local_live_test` + Mailgun** quedó preparado para cambio explícito; no se activó ni se hicieron envíos externos en esta instalación.

## Qué quedó instalado

- Creación idempotente del borrador al aprobar/admitir la autorización, preparación automática y propuesta de agenda; configuración y correos editables.
- Selector de dificultad con Media por defecto y su integración en renovaciones.
- Revisión individual y aprobación en lote de los validados, conservando la revisión individual de excepciones y la aprobación humana de todos los correos antes del arranque.
- Notificaciones y Actividad de inicio/fin, más correo por el adaptador n8n correspondiente al transporte.
- Migraciones aditivas **062 y 063** en `hooklight_app`, sin backfill de campañas o aprobaciones históricas.

La imagen `hooklight-local-campaign-candidate:20261022` parte de la imagen LOCAL anterior y de una copia del código efectivamente desplegado. Sobre esa copia se actualizaron únicamente los **22 archivos del candidato**; se conservaron **230 archivos restantes**. En `participant_import.py` se preservó la versión desplegada; el cambio ajeno detectado en el checkout no se instaló.

## Verificación de instalación

| Comprobación | Resultado |
|---|---|
| `/health/ready` | `ready`, `local_safe`, `mailpit`; todos sus checks en `ok` |
| Código cargado | SHA-256 de los 22 archivos igual al candidato aprobado |
| Frontend servido por HTTP | SHA-256 de los 8 assets modificados igual al checkout |
| APIs autenticadas | Configuración de campaña y muestra/excepciones para lote respondieron correctamente |
| Migraciones | 062 y 063 aplicadas en una transacción; valores anteriores de las 90 tablas preservados durante la migración |
| Después del reinicio | 89 tablas idénticas; en `simulation_workbook_sync`, las 21 filas conservan sus datos y solo cambian `checked_at` y `synced_at` por el sincronizador existente |
| Historia | Ninguna campaña creada, aprobada, activada o enviada por la instalación; tablas nuevas vacías |
| n8n | WF15 Mailpit activo; WF13 Mailgun importado e inactivo; 12 workflows anteriores preservados |
| Arranque habitual | `start-local.ps1` comprobado con el candidato; conserva la imagen aprobada y selecciona Mailpit |
| Perfiles | Validación sin cambios de Mailpit y Mailgun; cambio efectivo de Mailgun no ejecutado en esta instalación |
| Grafana y Git | Archivos protegidos e índice sin cambios; mismo contenedor Grafana, iniciado el 20/10 |

Se conservaron los límites del [ensayo previo](PRUEBA_N8N_MAILPIT_CAMPANA_2026-10-22.md): el fin se ejercitó por cierre explícito de prueba y no se esperaron 72 horas. La instalación verificó código, configuración, persistencia y lecturas; no repitió el envío ni llamó a proveedores IA externos.

## Operación y perfiles

El arranque habitual de [start-local.ps1](../project/hooklight-ai/start-local.ps1) conserva ahora la instalación y selecciona Mailpit. [start-authorized-tests.ps1](../project/hooklight-ai/start-authorized-tests.ps1) conserva el circuito explícito para preparar Mailgun: requiere URL HTTPS temporal autorizada, callbacks confirmados, destinatario autorizado en el registro y su confirmación existente. Ambos delegan en [use-installed-campaign-profile.ps1](../project/hooklight-ai/use-installed-campaign-profile.ps1).

El cambio de perfil detiene únicamente la API, publica un solo adaptador de avisos, espera a n8n y vuelve a iniciar la API. WF13 y WF15 comparten webhook y nunca se publican juntos. Seleccionar Mailgun habilita sus avisos bajo los controles existentes; no activa ni ejecuta campañas. No se abre un túnel ni se altera Grafana desde este cambio.

La selección activa persiste en `.env` mediante `COMPOSE_FILE`. Los perfiles privados, la imagen construida, el respaldo de la base y la copia del servicio anterior se conservan en `outputs/campaign-install-local-20261022/`, ignorado por Git. Los perfiles contienen configuración privada: no compartirlos ni subirlos al repositorio. El arranque usa esta instalación verificada en lugar de reconstruir cambios ajenos del checkout.

Evidencia sin secretos: [resultado de instalación](../outputs/campaign-install-local-20261022/installation-result.json), [migraciones](../outputs/campaign-install-local-20261022/migration-result.json), [variables preservadas](../outputs/campaign-install-local-20261022/environment-preservation.json) y [manifiesto del candidato](../outputs/campaign-install-local-20261022/candidate-files.json).

**Grafana y producción permanecieron intactos. No hubo commit ni push.**
