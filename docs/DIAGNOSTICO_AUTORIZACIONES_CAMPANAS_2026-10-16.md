# Autorizaciones no disponibles al crear campañas

Diagnóstico de solo lectura de las nueve organizaciones visibles en el selector por defecto: cinco tienen autorizaciones vencidas y cuatro no tienen autorización vinculada. Ninguna dispone de una autorización vigente que satisfaga el contrato de creación.

Piedra Americana presenta además dos identidades distintas: «Piedra Americana» no tiene autorización; «Piedra Americana S.A.» conserva una solicitud aprobada y vinculada cuyo período terminó el 14/10/2026 a las 23:00 de Argentina. No se fusionan ni trasladan autorizaciones basándose en semejanza de nombres.

Se añade `authorization_availability` a la respuesta del endpoint existente de opciones: `ready`, `missing`, `expired`, `review_required` o `unavailable`, con fecha de vencimiento cuando corresponde. El diagnóstico consulta únicamente la organización autenticada, con transacción de solo lectura. La elegibilidad de autorizaciones y las validaciones al crear permanecen intactas.

El modal muestra la causa concreta en un aviso y deja deshabilitado el selector vacío. Ofrece «Completar autorización» para abrir el formulario existente, «Revisar solicitudes» para administradores y «Actualizar autorizaciones». Explica que la nueva solicitud debe aprobarse y vincularse a la organización existente, evitando un nuevo duplicado. Para otros roles, indica que la aprobación/vinculación corresponde a un administrador. El formulario se abre en otra pestaña; el modal conserva organización y nombre. No se renuevan fechas, aprueban solicitudes ni transfieren consentimientos automáticamente.

Verificación:

- 35 pruebas Python de creación, permisos y diagnóstico PASS. Los cuatro nuevos casos cubren ausencia, vencimiento, revisión pendiente y otras incompatibilidades, con consulta limitada a la organización y de solo lectura.
- Prueba UI sintética de creación PASS en 1440/390 px: aviso de ausencia y vencimiento con fecha argentina, accesos de resolución, selector vacío deshabilitado y actualización que habilita la autorización después de que la API confirma una nueva vigente. Mantiene pruebas de reintento, rechazo, respuesta perdida, identidad y navegación.
- Comprobación HTTP real: nueve organizaciones, cuatro `missing`, cinco `expired`; las respuestas y assets instalados son correctos.
- Las 77 tablas comprobadas conservan cantidad/hash de filas tras el cambio. No hay escrituras de datos de negocio ni cambios de consentimientos. Se excluyen del snapshot la sincronización periódica del workbook y el registro de migraciones.
- Se actualizaron un módulo de lectura y tres assets; se reinició solo la API. Modo `local_live_test` y worker `false` conservados. Respaldo en `/tmp/hooklight-campaign-authorization-diagnosis-backup`. Índice Git sin cambios: `64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`.

Evidencia: `outputs/campaign-authorization-diagnosis-result.json`, `outputs/campaign-authorization-diagnosis/ui/`. Scripts reproducibles: `scripts/inspect_campaign_authorization_local.py` y `scripts/verify_campaign_authorization_diagnosis.py`. La creación de campañas continúa pendiente de que se registre, apruebe y vincule una autorización vigente mediante esos pasos explícitos.
