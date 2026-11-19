# Pedido 1 — Barrido de pantallas y favicon

Fecha: 19/11/2026. Documento rector: \_traspaso-claude-20261112/prompts/prompt_MAESTRO_pedidos_19-11.md, Pedido 1; detalle: prompt_barrido_pantallas_codex.md.

## Resultado

Se corrigió la caída completa del detalle de correo ante un 409 de destinatarios. Las lecturas de paneles secundarios tienen aviso propio y reintento. Los rechazos de permisos muestran un mensaje específico. El favicon de Hooklight se sirve en la web y la API, con enlaces en los paneles y formularios.

**La instalación se reserva para el Pedido 7**, como dispone el maestro sobre el archivo detallado. No se reemplazaron servicios instalados, no se aplicaron migraciones ni seeds, no hubo push y no se actualizó el auxilio.

El recorrido inicial registró **1403 visitas** con los siete roles. La matriz completa tiene **2364 filas** al sumar fichas, búsquedas, informes y alcances. La pasada posterior tiene 1409 rutas únicas y 1838 intentos registrados. [Tabla completa por rol](RUTAS.md) · [CSV con red y consola](rutas-por-rol.csv) · [Resumen verificable](resumen.json).

| Rol | Visitas iniciales | Rutas posteriores únicas |
|---|---:|---:|
| administrador | 1099 | 1108 |
| gestor | 71 | 70 |
| aprobador | 71 | 70 |
| analista | 57 | 56 |
| partner-admin | 35 | 35 |
| partner-gestor | 35 | 35 |
| partner-analista | 35 | 35 |

## Alcance real

El menú habitual muestra 15 organizaciones y 27 campañas. El inventario ampliado autorizado incluye 33 organizaciones, 42 campañas, **los 48 correos** y **las 54 revisiones**. La base física contiene 34 organizaciones y 44 campañas: la proyección autorizada excluye registros que no deben aparecer en el panel. No se forzó su acceso.

Se visitaron los 25 correos canónicos de las 25 campañas de demostración v2 y también los otros 23: no se aplicó muestreo. Se recorrieron resumen, contenido, destinatarios, programación, revisión y resultados; organizaciones, solicitudes y constancias; productos, administración, cuenta y los tres roles Partner. Las tres cuentas operativas no administradoras se comprobaron además en sus **tres organizaciones asignadas**, cambiando de contexto con el endpoint real antes de enumerar sus recursos.

El complemento abrió 114/114 fichas de marcas y 122/122 referencias, antes/después. Se validaron 18/18 descargas PDF con encabezado binario válido, antes/después. Los tipos del buscador se consultaron por separado: hasta 10 resultados de cada tipo, o todos los existentes cuando eran menos; los totales y destinos están en los JSON de complemento. Algunos tipos conducen a un directorio común, según el contrato actual del buscador. No se aprobaron referencias ni se comprobaron fuentes externas.

Se abrieron también **62 fichas de operadores, 4 planes, 24 suscriptores y 411 registros analizados (196 Guard + 215 Verify)**, antes y después, con paginación completa. Las fichas de edición se cerraron sin guardar. Las 15 páginas públicas de la última pasada posterior no tuvieron observaciones de red, JavaScript o CSP.

## Fallas y correcciones

1. **409 secundario que sustituía el detalle entero.** Hubo 62 caídas de pantalla registradas, correspondientes a 15 identidades de correo; las entradas por correo, versión y alias se registran por separado. El diagnóstico inicial del prompt no explicaba todos los casos. En el correo señalado, la API respondió: «La solicitud y todos los sistemas deben estar aprobados antes de generar borradores». La regla de estado permitía algunas campañas programadas; el bloqueo se producía al resolver la lista autorizada para la vista previa. Se comparte la regla de estado del backend y la lectura devuelve capacidades calculadas con los requisitos reales. Si no se puede editar, se usa el conjunto de destinatarios guardado y se explica el bloqueo. Se conserva la revisión de referencias del aprobador cuando corresponde.
2. **Lecturas secundarias sin aislamiento.** Vista previa, versiones, decisiones, destinatarios, revisión de lote y solicitud dentro de la organización muestran su error en el apartado afectado, con reintento y protección frente a una navegación posterior. Una falla de revisión de lote no etiqueta los correos como validados ni habilita su aprobación. El aviso persiste al cambiar de pestaña. El componente de campaña es compartido con Partner; sus acciones secundarias ya tenían manejo local.
3. **Vista previa de prueba histórica.** Se encontró otro 409: «La prueba requiere exactamente un borrador generado y revisable». Ahora conserva la pantalla de campaña y muestra el bloqueo en su apartado; los controles de aprobación y envío quedan deshabilitados. [Antes](regresion/prueba-historica-antes.png) · [Después](regresion/prueba-historica-despues.png) · [Regresión](regresion/prueba-historica.json).
4. **Denegaciones con encabezado genérico.** Las rutas restringidas distinguen «Recurso no disponible para esta cuenta» de una falla de carga. No se modificaron permisos ni aislamiento.
5. **Favicon ausente.** Antes, /favicon.ico devolvía 404 tanto en 8010 como en 8765. Se derivó el ICO de 64 px del emblema vectorial existente del panel; se conserva la fuente SVG. La API ofrece el archivo con tipo image/x-icon y la web lo sirve como estático. Los HTML usan /favicon.ico y los scripts modificados cambian su versión de caché.

## Evidencia visual y regresiones

- [Correo caído antes](antes/administrador-454.png) → [correo completo después, oscuro](regresion/correo-1440-dark.png).
- [Después en claro](regresion/correo-1440-light.png), [390 px claro](regresion/correo-390-light.png), [390 px oscuro](regresion/correo-390-dark.png).
- [Fallo de destinatarios aislado](regresion/fallo-Destinatarios.png), [vista previa](regresion/fallo-Vista%20previa.png), [historial](regresion/fallo-Decisiones.png), [campaña](regresion/fallo-campana.png), [solicitud](regresion/fallo-solicitud.png), [permisos antes](antes/analista-10.png) y [después](regresion/permisos.png).
- Python: **153 PASS**, sin omisiones en la selección relacionada. [Log](pytest-cierre.log).
- Node: **17 PASS** de navegación. [Log](node-final.log).
- Navegador: [regresiones de lectura y reintento](regresion/resultados.json), [cuatro rechazos de permisos](regresion/permisos.json). Son fallos controlados en el clon, no incidentes de la instalación.

## Ensayo aislado y problemas del arnés

Se verificaron las 25 huellas v2 y se obtuvo un dump actual de hooklight_app, comprobado con pg_restore --list. [Respaldo y SHA-256](respaldo.json) · [Listado](respaldo-listado.txt) · [Huellas iniciales](huellas-antes.txt).

Docker creó recursos propios en hooklight-pruebas, pero quedó esperando al crear redes o iniciar contenedores, incluso sin red. Se cancelaron solo clientes CLI de esta tarea. Se continuó con PostgreSQL portable 15.20 en 127.0.0.1:25489, base hooklight_barrido y datos exclusivos, restaurando el dump. La aplicación de prueba usa 8026, el sitio 8776. Se restituyeron los roles y permisos del visor de datos en el clon; se ejecutó ANALYZE y se desactivó JIT solo en esa base de prueba. La identidad de las consultas históricas requirió la clave de privacidad existente: la revisión automática rechazó inicialmente su lectura. Martina la autorizó expresamente solo en memoria para esta prueba; se repitieron las vistas afectadas y no se guardó ni mostró la clave. El sitio del puerto de prueba usa un proxy GET hacia la API del clon y conserva la cabecera de visitante. Los trabajos de fondo de la aplicación se mantuvieron apagados; no se habilitaron envíos reales. No se construyó una imagen Docker candidata.

La verificación pública detectó una regresión de la primera candidata: un decorador de la ruta /intake/renewal-diff.js quedó unido al favicon. Se corrigió antes del commit y se agregaron dos regresiones que exigen el JavaScript original en sus dos rutas; la instalación no recibió esa candidata.

Se corrigieron y conservaron los intentos del arnés: nombre de tabla/campo del directorio; escrituras de sessionStorage limitadas al marco principal para no tocar iframes inertes; navegación repetida por fragmentos; apertura del historial antes de pulsar su reintento; selector inequívoco de pestañas; espera ampliada para la copia portable; configuración de salud y del visor del clon. El primer recorrido también recogió enlaces de secciones ocultas y convirtió algunos pendientes de otra clase en rutas de solicitudes: se registran como rutas adicionales del arnés, nunca como fallas del producto. La campana de notificaciones es un panel, no #/notifications. Los HTTP 403/404/422 esperados y sus mensajes de consola permanecen en la evidencia.

## Instalación, integridad y recursos al cierre

Pendiente de la instalación conjunta del Pedido 7. La versión instalada sigue siendo bcd433f. Se conserva el dump de esta tarea para reproducción; no se borraron respaldos ni imágenes. El auxilio permaneció apagado y sin cambios. El [cierre verificado](cierre.json) confirma API y web instaladas con HTTP 200, **25/25 huellas v2** en la instalación y en la copia, recibo v2 aplicado y las 25 campañas preservadas. Los puertos de prueba 8026, 8776 y 25489 quedaron cerrados; la clave autorizada dejó de estar en los procesos de prueba. [Runtime instalado](runtime-final.json) · [Huellas de la instalación](integridad-local-final.json) · [Huellas de la copia](huellas-copia-final.txt).

Quedan para revisión tres contenedores de base en estado Created de los intentos Compose de esta tarea, sus cuatro volúmenes de datos/socket (no utilizados por el ensayo efectivo) y el directorio de la base portable apagada. [Nombres exactos](docker-propios-final.txt). No se inició una limpieza ni se borraron recursos. No existe una imagen candidata nueva ni un respaldo de instalación de este pedido, porque no se instaló.

Estado Git al generar este informe: dfb1825 Se corrigieron las pantallas de lectura y el favicon (Pedido 1). El commit de corrección es **dfb1825**, con 30 archivos propios; su manifiesto y huellas de fuente están en [codigo-commit.json](codigo-commit.json). El commit paralelo del Pedido 2 no se atribuye a esta tarea; aquí solo se incluyen los cambios propios del Pedido 1.
