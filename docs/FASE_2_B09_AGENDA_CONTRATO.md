# Contrato de agenda B09 para el consumidor B10

Estado: planificación LOCAL implementada. Ejecución nueva bloqueada. FASE 3 pausada.

`hooklight.schedule.v1` es una versión inmutable de agenda por Campaign. Referencia
el `selection_id/version/hash` confirmado B08. Cada intención referencia un item
seleccionado, su revisión/aprobación/conjunto exactos, un artefacto B05 y su draft
compatible existente. No copia contenido ni resuelve otra población.

La intención no es un Delivery, claim ni evidencia de envío. B09 no modifica
campaign_deliveries, no activa Campaign y no llama n8n ni proveedores. B10 deberá
crear/atribuir Delivery y publicar su payload después de validar nuevamente
selección vigente, agenda vigente, aprobación efectiva, conjunto/consentimiento,
ventana, entorno/transporte y autorización de activación. Esta documentación no
habilita esas operaciones. Workflow 9 y worker no tienen un consumidor nuevo.

Base privada: `/v1/operator/campaigns/{campaign_id}/schedule`.

- GET, `?version=N` opcional: agenda y vigencia; sin escrituras.
- POST `/preview`: selection_id/version/hash, expected_version de agenda, fechas
  inclusivas y randomization_seed explícitos. Devuelve documento/hash de agenda,
  preview_hash, totales separados y nombres. No persiste.
- POST `/confirm`: mismo request + preview_hash + idempotency_key. Primera agenda
  esperada=1, persistida=2; reemplazos incrementan versión. Misma clave/actor/hash
  recupera el resultado durable; otra composición da 409. Reprogramación exige
  versión vigente y ausencia de cualquier Delivery/claim incompatible.

El backend aplica America/Argentina/Buenos_Aires, un correo por día/destinatario,
07:00 inclusivo–23:00 exclusivo, preferencia horaria 09:00–18:00 y máximo una
intención por minuto en la organización, considerando agendas vigentes y Deliveries
legacy no cancelados/fallidos. Conserva hasta 25 alternativas deterministas de la
semilla cuando hay ocupación, con el mismo snapshot B08; el hash acredita los
horarios finales. Conflictos concurrentes requieren otro preview, nunca cambian
horarios luego de confirmar. Usa las bandas cronológicas/semillas del scheduler
existente, con cardinalidad propia de cada recipient. El orden de items B08 define
la secuencia de correos de cada destinatario. Guarda TIMESTAMPTZ y el documento con
offset; cierre previsto=última intención+72 horas. No elige fechas ni horas rápidas
por defecto para el modelo nuevo; el período/semilla elegidos producen el horario.

Una revisión nueva sin aprobación no cambia contenido aprobado ni agenda existente;
invalida previews por versión de Email. Una aprobación efectiva nueva, rechazo o
corrección de la revisión efectiva, cambio del conjunto, consentimiento/dirección,
política/ventana institucional, sustitución/retirada de selección o agenda histórica
bloquean su uso según B06–B08. Restaurar autoridad vigente permite revalidar su mismo
snapshot; no crea versiones ni sustituye referencias automáticamente.

Admin/gestor confirman; Admin/gestor/aprobador leen. Preview operacional privado
requiere Admin/gestor. JWT/membresía y RLS siguen obligatorios.

La procedencia persistida B03/B04 explícita, revisión nueva B05 o decisión B08
identifica la capacidad nueva. No se infiere intención desde aprobación, cantidad
de drafts o ausencia de campos. Escrituras legacy rechazan esa capacidad. Campañas
legacy conservan adaptador y lecturas, IDs/horarios/deliveries/events/PDF. Sin backfill
de agenda o selección. La barrera SQL de 040 deberá sustituirse mediante migración
incremental B10 cuando sus consumidores estén aceptados; no editar 040 aplicada.
