# Mensajes humanos de actividad

Inicio e historial completo comparten una misma presentación: acción concreta, elemento identificado y datos útiles registrados; debajo aparece solo la empresa. Los íconos y colores corresponden a la acción. Los mensajes representan el evento histórico, sin deducirlo del estado actual del recurso.

Las palabras de acción se resaltan dentro de la frase con peso 800 y el color semántico del evento: verde, amarillo, rojo o azul. El nombre del elemento mantiene su propio énfasis neutro. Se distinguen los fragmentos del mensaje y del nombre para que palabras como aprobado o archivado dentro de un nombre no reciban color de acción. También se resaltan las variantes sin cambios y lista vacía. Los 49 tipos tienen al menos un fragmento de acción resaltado, conservando exactamente el texto original. Verificación del modelo y navegador en 1920, 1440 y 390 px PASS; evidencia del resaltado en `outputs/activity-action-emphasis/`. Tres assets activos verificados por HTTP/SHA-256, sin reiniciar servicios ni modificar datos.

Se revisaron los 49 tipos definidos y los 27 tipos presentes en los registros LOCAL: organizaciones (alta, nombre, archivo, restauración, papelera, eliminación), campañas (alta, nombre, activación autorizada, pausa y cierre), correos y versiones (alta, nombre, generación, edición, aprobación, rechazo y cambios), destinatarios, selección de envío, programación, solicitudes, sistemas, Guard, pruebas, investigación, catálogo, planilla y configuración administrativa. El catálogo de etiquetas está en `outputs/activity-human-messages/message-catalog.json`.

Ejemplos:

| Caso | Mensaje |
| --- | --- |
| Destinatarios | Destinatarios del correo «Recibo» actualizados · 12 destinatarios |
| Lista vacía | Destinatarios del correo «Recibo» actualizados · lista vacía |
| Aprobación | Versión 2 del correo «Recibo» aprobada |
| Borradores | Borradores de la campaña «Octubre» aprobados · 3 borradores |
| Sin modificación | Generación de borradores sin cambios · «Octubre» |
| Programación | Programación de la campaña «Octubre» confirmada |
| Habilitación | Envío de la campaña «Octubre» habilitado |
| Pausa | Campaña «Octubre» pausada |
| Cambio de nombre | Organización renombrada · «Antes → Después» |
| Sistema | Sistema aprobado |
| Solicitud | Solicitud rechazada |
| Guard | Guard deshabilitado para analizar correos |
| Planilla | Versión de Excel elegida para sincronizar |

La API entrega el tipo del objeto auditado y una lista acotada de datos de presentación: cantidades, cambios de nombre y elección de versión de planilla. No expone notas, motivos libres, direcciones, tokens ni documentos. Un enlace al recurso padre no se usa como si fuera el nombre del elemento modificado. Si falta un dato histórico, se conserva la acción concreta y el tipo de elemento; no se inventa nombre, versión, cantidad ni resultado. Acciones futuras desconocidas reciben un texto neutral por tipo de recurso, sin mostrar claves técnicas ni anunciar éxitos.

Los eventos de ciclo de vida de organizaciones en papelera o eliminadas se conservan en actividad cuando se incluyen archivadas. Esos eventos no incluyen enlaces ni recursos de negocio inaccesibles. Se mantienen RLS, permisos, clasificación, filtros de organización/campaña y paginación. No se amplían permisos de lectura de sistemas, participantes o documentos.

Validación: 12 pruebas del modelo de navegación y 31 de lectura/API PASS, con cobertura contra los emisores de auditoría del código y su conjunto de comandos dinámicos. PostgreSQL con tablas temporales y rollback PASS: datos permitidos, exclusión de datos privados, ciclo de vida de papelera/eliminación, filtros y paginación sin duplicados. Navegador con datos simulados en 1920, 1440 y 390 px PASS: mensajes, cantidades, empresa, íconos e historial. Lectura HTTP LOCAL de 5 eventos recientes y 84 de historial PASS; los 27 tipos registrados tienen traducción.

Evidencias en `outputs/activity-human-messages/`, incluidos respaldos de los tres archivos activos. Cambios activados únicamente en LOCAL y assets verificados por SHA-256 contra el checkout. Worker desactivado, modo conservado e índice Git preservado. Sin migraciones, cambios de estado de negocio, nuevas auditorías sintéticas en datos reales ni envíos durante la validación.
