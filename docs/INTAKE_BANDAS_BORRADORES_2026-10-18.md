# Intake: bandas etarias, destinatarios y borradores

Implementado y validado únicamente en LOCAL el 18/10/2026.

## Comportamiento

1. Las personas requieren una de cinco bandas: `18-25`, `26-35`, `36-45`, `46-55`, `56+`. El contrato de intake conserva la clave `age` para transportar la banda; PostgreSQL conserva `participants.age_range` como texto. Una única definición `AgeBand` reemplaza las validaciones numéricas. El contexto de generación mantiene la banda opcional para leer destinatarios históricos y casillas compartidas; no incluye datos demográficos en el prompt de generación.
2. La selección del origen de las direcciones y de sus dominios está en Destinatarios, junto a su forma de uso. Se conserva el selector de carga manual o Excel. En renovación, la ratificación del origen queda inmediatamente antes de Destinatarios.
3. El inicio requiere dos días calendario de margen según Argentina. La finalización debe ser igual o posterior. Formulario y API validan las fechas; el formulario muestra errores inline sin borrar el valor incorrecto. Las fechas se vuelven a verificar al retomar un borrador y al enviar a revisión.
4. Los correos repetidos **bloquean la carga o revisión**, sin descartar ni reclasificar destinatarios. El mensaje identifica el correo y las fichas (persona/casilla compartida) o las filas reales de Excel. Las coincidencias entre archivos indican también sus nombres; se rechaza íntegramente el archivo nuevo y se conserva la carga anterior. Se comparan direcciones sin distinguir mayúsculas y con espacios de los extremos eliminados. Los cambios de método con datos piden confirmación; cancelar conserva la carga. Los archivos sucesivos sin repeticiones se combinan. Mientras se verifica un archivo no se puede guardar un borrador ni revisar una lista incompleta. Los borradores con duplicados tampoco pueden recuperar una revisión antigua que hubiera descartado entradas.
5. Un stepper visible ofrece navegación y posición entre las seis secciones y el consentimiento. Se eliminaron los números de sección ocultos. No acredita autorización.
6. “Guardar y continuar después” persiste los datos parciales en PostgreSQL LOCAL, identificados por organización y correo del responsable y protegidos por un enlace/código privado. El botón está al final y el aviso de Retomar/Descartar solo aparece cuando hay un borrador accesible. Se elimina al aceptar la autorización o tras 14 días sin guardar cambios. El correo de recuperación se captura en Mailpit LOCAL; la interfaz lo declara. Las copias antiguas de localStorage pueden migrarse explícitamente y no se eliminan hasta confirmar el guardado en el servidor. Al retomar se exige nuevamente lectura, consentimiento y firma. Ver [el detalle actualizado](BORRADORES_SERVIDOR_LOCAL_2026-10-19.md).

## Documentos y métricas

- La plantilla descargable contiene `Banda etaria *`, validación desplegable en `F6:F1005`, formato de texto e instrucciones actualizadas.
- Formulario, información previa HTML/PDF, revisión, constancia PDF y renovación muestran banda etaria y explican su finalidad exclusivamente estadística y agregada.
- El dashboard versionado no contenía consultas por edad. Se agregó el panel `22`, “Interacciones por banda etaria”, respetando sus filtros de período, campaña, país, navegador y departamento. Devuelve únicamente banda y totales de destinatarios únicos con envío, apertura o clic; excluye casillas compartidas y verifica coherencia de organización.
- La migración aditiva `054_add_age_band_metrics.sql` incorpora `hooklight_age_band` y la vista agregada `anonymized_age_metrics` con `security_invoker=true`. Las bandas nuevas se leen directamente; edades numéricas históricas se agrupan al leer. No se reescriben documentos firmados ni registros históricos. Valores desconocidos quedan como “Sin informar”.

## Validación

- **88 pruebas pytest**: API, renovación y límites de bandas, rechazo de repetidos con correo y posiciones, conservación de la nómina, filas Excel vacías intermedias, desplegable y fechas.
- **Navegador automatizado, datos sintéticos, 1440 y 390 px**: posición/origen, cancelación de cambio de método, rechazo de archivos superpuestos con nombres/filas, bloqueo de fichas repetidas sin descartes, rechazo de revisión antigua sobre borrador duplicado, recuperación de borrador, errores de período, corrección y revisión. Sin overflow ni errores JavaScript. El envío definitivo se intercepta; no se registra una autorización.
- **Renovación automatizada, 1440 y 390 px**: ratificaciones, edición de cuentas, altas/bajas, banda por select, revisión y ambas confirmaciones; API simulada.
- **PostgreSQL LOCAL**: migración idempotente, 18 casos de bandas/compatibilidad histórica; fixture aislada con envíos, apertura, clic duplicado, casilla compartida y destinatario de otra organización. Resultado agregado esperado; fixture revertida. Consulta exacta del panel con macros expandidas ejecutada correctamente. Hashes y conteos de seis tablas fuente conservados; solo se agregó DDL y su recibo de migración.
- **HTTP LOCAL**: ocho hashes SHA-256 servidos coinciden con el checkout; OpenAPI exige el enum; importador real rechaza dos filas idénticas sintéticas con HTTP 400 e identifica el correo y las filas 6 y 7. Ninguna autorización enviada.
- Plantilla renderizada antes/después en ambas hojas. PDF informativo renderizado y revisado en sus dos páginas. No se verificó el desplegable en Excel nativo ni la visualización interactiva de Grafana.

Evidencia de esta sesión: `C:\Users\marti\.codex\visualizations\2026\10\18\01a1510f-4342-7001-9f1d-f262ab1a5037` (política corregida: `duplicates-policy-runtime.json`, `duplicates-policy/checks.json`, `duplicates-policy-renewal`; también renders de plantilla y PDF). La política actual reemplaza el autodescarte descrito en las primeras capturas y comprobaciones de esta sesión.

El worker de envíos LOCAL permanece desactivado. Las pruebas de borradores solo generan capturas SMTP de Mailpit con datos sintéticos; no hubo envíos externos, activación de workflows, cambios de modo, producción, stage, commit ni push. La aceptación visual de Martina queda pendiente.
