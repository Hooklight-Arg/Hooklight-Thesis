# Formulario institucional, PostgreSQL y planilla LOCAL

Validación: 30 de septiembre y 1 de octubre de 2026. Alcance exclusivamente LOCAL.

## Resultado implementado

- El formulario carga nombres, rubros y alias desde PostgreSQL. No mantiene un catálogo paralelo en JavaScript. Permite declarar un sistema nuevo aunque falle la consulta del catálogo.
- Un nombre exacto o alias se vincula solamente si identifica una única marca. Los nombres similares, desconocidos o ambiguos quedan sin vínculo automático y pendientes de revisión humana.
- En **Panel operativo → Solicitudes** aparece el estado de sincronización de cada sistema de la organización seleccionada: **Actualizado**, **Pendiente**, **Error** o **Pendiente: conflicto manual**. Incluye la última comprobación y orientación para archivos bloqueados o ausentes. No devuelve rutas internas.
- PostgreSQL conserva las solicitudes aunque no se pueda escribir Excel. El servicio reintenta cada 30 segundos, también después de reiniciar.
- La migración incremental `032_create_workbook_sync_state.sql` guarda puntos de comparación, conflictos y decisiones con aislamiento por organización. Las migraciones anteriores permanecen intactas.
- Ante una edición manual, se comparan ambas versiones antes de escribir. **Publicar PostgreSQL en Excel** reemplaza la fila explícitamente; **Conservar edición de Excel** mantiene esa versión en la planilla y no cambia el dato de PostgreSQL utilizado para generar. Ambas versiones quedan consultables en **Versiones conservadas**. Si posteriormente cambia PostgreSQL, una divergencia conservada exige una nueva resolución.
- La sincronización sigue trabajando sobre el mismo `Información de simulación.xlsx` configurado. Solo modifica datos de filas, la dimensión de la hoja y el rango de su tabla. Conserva las otras partes del archivo, las validaciones y las características de la hoja. No identifica organizaciones por su nombre: usa los identificadores estables.

## Comprobaciones realizadas

1. Formulario completado y registrado desde el navegador LOCAL con una organización ficticia aislada, Banco Nación y un sistema inexistente. La solicitud atravesó el ingreso LOCAL/n8n y quedó persistida mientras Windows mantenía el archivo con bloqueo exclusivo.
2. Las dos filas se comprobaron en el mismo Excel después del reintento. Banco Nación tenía su ID de catálogo; el sistema desconocido no tenía ID de marca.
3. El panel mostró **Pendiente** y el mensaje para cerrar Excel durante un segundo bloqueo real del archivo. Después recuperó **Actualizado** sin repetir el formulario.
4. Una ruta de prueba inexistente produjo **Error** con instrucciones de recuperación, sin divulgar la ruta. No se movió el archivo original para esta comprobación.
5. Se editó únicamente el uso declarado de la fila QA. La sincronización detectó el conflicto sin sobrescribirlo. Se compararon ambas versiones y se eligió **Conservar edición de Excel** desde el panel; se verificaron el estado actualizado y el historial.
6. Nombres exactos, alias, similitudes y una colisión entre alias y nombre se comprobaron en PostgreSQL. Los alias de prueba se eliminaron mediante rollback.
7. Se comprobó que otra organización no puede leer ni modificar los estados QA mediante el rol RLS. Las pruebas de API cubren falta de sesión, roles sin acceso, permisos de resolución y errores sin datos internos.
8. La generación inicialmente rechazó los sistemas pendientes. Después de revisar explícitamente los dos sistemas QA, el servicio de generación produjo borradores offline con `HOOKLIGHT_AI_PROVIDER=none` limitado al proceso de prueba. No se llamó a Groq ni se enviaron correos.
9. Pasaron 34 pruebas específicas de sincronización, planilla, panel y circuito LOCAL; también la comprobación sintáctica de ambos JavaScript. Se verificaron decisiones desactualizadas, las dos opciones de resolución, recuperación tras error y conservación de partes no relacionadas del XLSX.
10. Revisión visual del panel en escritorio y a 390 × 844, sin desbordamiento horizontal. No se observaron errores ni advertencias de JavaScript durante la revisión del conflicto.
11. Limpieza: se retiraron la organización QA, sus solicitudes, participantes, sistemas, decisiones y borradores. La planilla se restauró exactamente a sus bytes previos tras comprobar que no había cambios ajenos a QA. Permanecen las 114 marcas y los 3 sistemas preexistentes. La cuenta QA preexistente se reutilizó y se conservó.

El documento de tesis no se modificó: SHA-256 `C855FCE716931D71DBC23D09D2D6205867E388D11F412AFF7455D828A9BFF696`.

## Aceptación visual, sin consola

Para revisar lo entregado sin crear nuevos registros:

1. Abrí el Centro LOCAL y entrá al **Formulario institucional**. Buscá una marca que aparezca en **Catálogo de marcas** de la planilla; verificá que se ofrece y que se puede agregar también un sistema nuevo. Podés abandonar el formulario sin enviarlo.
2. Entrá al **Panel operativo**, elegí la organización que contiene tus sistemas y abrí **Solicitudes**. Buscá el recuadro **Sincronización de Información de simulación.xlsx**. Debería mostrar **Actualizado** después de un ciclo de 30 segundos.
3. Abrí tu misma planilla desde su ubicación habitual y revisá **Sistemas por empresa**. Contrastá el nombre del sistema, su organización y el ID de marca con el catálogo.

Para una nueva prueba funcional, usá únicamente una organización de prueba autorizada; el envío del formulario crea registros que habrá que retirar al cerrar esa prueba:

1. Completá el formulario con una marca real y un nombre nuevo. Revisá y registrá el instrumento de prueba. No repitas el envío si Excel está abierto: la solicitud ya puede estar guardada.
2. Seleccioná esa organización en el panel y entrá en **Solicitudes**. Confirmá que la marca figura vinculada y que el nombre nuevo figura sin vínculo automático. La aprobación es una decisión separada de la sincronización.
3. Si Excel bloquea el archivo, comprobá **Pendiente**, cerrá Excel y esperá hasta 30 segundos; pulsá **Actualizar**. Debe pasar a **Actualizado** y aparecer la fila al reabrir la misma planilla.
4. Sobre una fila de esa prueba, cambiá **Uso declarado**, guardá y cerrá Excel. Esperá un ciclo y actualizá el panel. Debe aparecer **Pendiente: conflicto manual**. Abrí **Comparar PostgreSQL y Excel** y revisá la diferencia.
5. Elegí **Conservar edición de Excel** para mantener el texto manual, o **Publicar PostgreSQL en Excel** para publicar explícitamente la versión de la base. Comprobá **Actualizado**, abrí **Versiones conservadas** y verificá el resultado en la planilla.
6. Si aparece **Error** por un archivo movido, devolvé la misma planilla a su ubicación original mediante el Explorador de archivos y esperá el reintento. Si no conocés la ubicación, pedí al administrador LOCAL que revise la configuración.

La prueba entregada ya fue limpiada. No hay un botón de eliminación de organizaciones QA agregado por este cambio; no borres manualmente filas de una solicitud persistida para intentar limpiar la base.

## Límites de lo comprobado

- Se comprobó un bloqueo real del archivo en Windows; no se automatizó Microsoft Excel de escritorio ni su recálculo/renderizado nativo.
- La generación offline se ejercitó mediante el servicio de backend contra PostgreSQL. No se pulsó **Generar** en el panel porque la configuración habitual puede llamar a Groq. No se cambió la configuración habitual del proveedor.
- No se ejecutó la suite completa: se ejecutaron los 34 casos relevantes al alcance.
- No hubo correos, cambios de VPS/DNS/GitHub/Mailgun, commit ni push.

![Estado resuelto de la prueba antes de su limpieza](../outputs/qa-workbook-flow/panel-resuelto.png)
