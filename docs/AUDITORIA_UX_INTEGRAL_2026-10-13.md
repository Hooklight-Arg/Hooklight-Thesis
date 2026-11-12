# Auditoría integral de experiencia de usuario de Hooklight

**Fecha:** 13/10/2026. **Alcance:** auditoría y propuesta; ninguna implementación.

**Conclusión:** Hooklight tiene una base operativa útil, pero todavía exige que la persona reconstruya el proceso entre solicitudes, organizaciones, correos, revisiones, selección, programación y ejecución. La prioridad es reorganizar el trabajo alrededor de la campaña y de la tarea de cada rol. Cambiar colores o textos por sí solo no resuelve el problema.

**¿Una persona que nunca utilizó Hooklight podría completar una campaña sin ayuda? No de forma suficientemente clara y confiable con la experiencia observada.** Se encontrará con decisiones cuyo orden no se explica, bloqueos sin un camino directo para resolverlos y controles que siguen apareciendo en estados donde no corresponden. Este es un diagnóstico experto de usabilidad; no una medición con participantes nuevos ni una prueba de que el backend permita una operación inválida.

## 1. Método, evidencia y límites

Se recorrió la UI LOCAL instalada con Edge, en escritorio de **1440 × 1000** y móvil de **390 × 844**. Se inspeccionaron listas, fichas, pestañas, diálogos de alta sin guardarlos, selección desplegada sin confirmarla, versiones anteriores, notificaciones, estados vacíos, un enlace inexistente y los paneles de Guard y Formación antes y después de actualizar su lectura. Se esperó el fin de carga de las rutas para evitar confundir transiciones con fallos.

Los controles interactivos habituales de navegador fallaron al inicializar. La alternativa fue Edge automatizado, usando páginas reales y sus respuestas instaladas, sin reemplazar los datos por fixtures. Las sesiones temporales se emitieron sobre membresías activas existentes, sin crear usuarios ni asignar roles; los tokens circularon en memoria y no se guardaron. **No se completó el inicio de sesión con contraseña**, por lo que el formulario y la recuperación se observaron, pero el éxito de autenticación normal no se validó.

El panel instalado estaba en modo **local_live_test**, con transporte externo configurado. Se bloquearon las solicitudes externas, el tracking y las operaciones de negocio que modifican datos. Sólo se permitieron lecturas y los cambios de contexto de sesión necesarios para navegar. No se firmaron formularios, aprobaron solicitudes o correos, guardaron destinatarios, generaron versiones, confirmaron selecciones, agendaron o activaron campañas, enviaron correos, cambiaron permisos, marcaron avisos como leídos ni cerraron resultados.

El sitio público en el puerto 8765 no respondía al inicio. Para inspeccionar sus pantallas se sirvieron **temporalmente los archivos actuales del sitio**, con un servidor estático local que se cerró al terminar. Las capturas públicas son una **vista previa del sitio del checkout**, no prueba de que ese servicio estuviera instalado y disponible. Academy consultó su contenido existente; no se enviaron respuestas a ejercicios. En Verify se bloqueó también la consulta inicial de disponibilidad porque crea una cuenta de visita: el mensaje de disponibilidad no accesible en esas capturas es una limitación de la auditoría, no un defecto atribuido al producto.

Se registraron 110 observaciones en el recorrido principal y 17 en la inspección de detalles; incluyen pantallas repetidas, estados y metadatos. No representan 127 pantallas diferentes. La evidencia está en [ui-evidence.json](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/ui-evidence.json), [detail-evidence.json](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/detail-evidence.json) y las capturas de esa carpeta. La indisponibilidad inicial se conserva en [ui-evidence-installed.json](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/ui-evidence-installed.json).

Se usaron antecedentes para orientar el recorrido, pero las conclusiones siguientes se apoyan en la UI observada el 13/10. No se trasladan resultados históricos de pruebas como si acreditaran aceptación UX actual.

### Cobertura del pedido

| Área solicitada | Qué se observó | Límite de la comprobación |
|---|---|---|
| 1. Inicio de sesión | Formulario, ayuda de contraseña y sesión rechazada | Sin enviar credenciales ni probar recuperación efectiva |
| 2. Dashboard | Inicio, resúmenes, actividad y accesos de continuación | Sin seguimiento longitudinal del trabajo |
| 3. Formulario institucional | Formulario real y documento informativo, escritorio/móvil | Sin firma, envío ni recibo nuevo |
| 4. Solicitudes | Bandeja, filtro vacío y detalle de solicitud ya vinculada | Sin aprobar, rechazar, corregir o vincular otra solicitud |
| 5. Notificaciones y pendientes | Campana con avisos no leídos, Inicio y Pendientes | Sin modificar lectura; no se fabricaron avisos |
| 6. Organizaciones | Directorio, ficha, diálogo de alta y acceso desde solicitud | Sin crear ni vincular; no se probaron conflictos por escritura |
| 7. Usuarios y permisos | Usuarios y roles de Partner; acceso con membresías existentes | Sin altas ni modificaciones; no acredita todas las combinaciones de permisos |
| 8. Campañas | Listados, campaña en preparación, histórica y formulario de nueva campaña | Sin guardar campañas nuevas |
| 9. Correos | Ficha y diálogo de nuevo correo | Sin crear ni editar |
| 10. Marcas y escenarios | Catálogo del formulario, marcas autorizadas y contexto del correo | Sin elegir y guardar un escenario nuevo |
| 11. Investigación | Entrada a investigación y evidencia mostrada por versiones existentes | Sin ejecutar investigación: puede persistir resultados |
| 12. Groq | Controles ONLINE/OFFLINE, regeneración y contenido existente | Sin invocar proveedor ni comprobar generación nueva |
| 13. Versiones | Historial de tres versiones y lectura de una anterior | Sin generar nuevas versiones; no se observó comparador simultáneo |
| 14. Revisión | Bandeja y acciones de revisión, bloqueo por autorización vencida | Sin registrar decisiones |
| 15. Destinatarios | Datos de solicitud, organización y correo | Sin modificar conjuntos; propagación por lectura, no alta nueva |
| 16. Selección para ejecutar | Sección desplegada y explicación de reemplazo | Sin previsualizar mediante operación de negocio ni confirmar |
| 17. Programación y activación | Formularios, fechas iniciales, bloqueos y acciones visibles | Sin agenda ni activación nuevas |
| 18. Seguimiento | Panel de ejecución y estados existentes | Sin envío, tracking o conciliación nuevos |
| 19. Resultados | Campaña histórica con entregas y campaña sin entregas | Sin crear eventos ni comparar eventos nuevos |
| 20. Concientización | Página educativa disponible en la revisión, Academy público y seguimiento | Sin abrir enlaces de tracking ni registrar ejercicios |
| 21. Cierre e informe | Estados cerrados, controles de cierre y descarga | Sin cerrar ni descargar/verificar el contenido de un PDF |
| 22. Administración | Organizaciones sin revisar y catálogo secundario | Sin cambios de configuración |
| 23. Guard/Verify/Academy/Partner | Paneles y vistas públicas; Partner con rol real | Sin extensión de Gmail, análisis Verify, ejercicios o cambios de autorización |
| 24. Navegación | Rutas de organización/campaña/correo, Volver, menú móvil y enlace inválido | Sin acreditar conservación de borradores no guardados o recuperación tras envío |

**Roles:** se observaron administrador de plataforma, aprobador, analista y administrador Partner. La sesión temporal de `campaign_manager` fue rechazada y la UI la presentó como vencida; no se auditó su recorrido autenticado. No se fabricaron roles o sesiones de Partner gestor/analista que no estaban disponibles. La matriz propuesta más adelante es un diseño a validar, no una certificación de los permisos actuales.

## 2. Lo que conviene conservar

La navegación ya utiliza nombres humanos, enlaces directos y breadcrumbs. Las campañas tienen pestañas que mantienen la identidad del recurso. Los correos muestran contenido, destinatarios e historial en un mismo espacio. El formulario de nueva campaña conserva el alcance y período de una autorización institucional existente. Una solicitud vinculada ofrece abrir su organización y crear allí una campaña. Los resultados distinguen aceptación por transporte de recepción y expresan horarios de Buenos Aires. Guard explica su bloqueo durante una campaña y Formación evita rankings personales.

Estas bases permiten un rediseño incremental. No hace falta desechar las funcionalidades ni trasladar controles de seguridad a decisiones implícitas.

## 3. Problemas ordenados por gravedad

**Crítico:** impide avanzar o interpretar con confianza una acción sensible. **Alto:** exige aprendizaje, ayuda o cambios de pantalla evitables. **Medio:** aumenta esfuerzo o dificulta recuperación y comprensión. Las prioridades describen impacto UX, no vulnerabilidades demostradas.

### F01 — Crítico: la campaña no explica cómo completarse

**Pantalla/recorrido:** Inicio → Campañas → campaña en preparación → correo → revisión → programación.

**Observación:** Inicio muestra dos campañas en preparación, cero pendientes y ninguna revisión por retomar. Al abrir una de esas campañas hay un correo pendiente y una autorización vencida. La ficha sólo presenta pestañas, “Borrador”, “Campaña sin activar” y “Resultados abiertos”; no reúne los pasos faltantes ni la causa principal del bloqueo.

**Por qué confunde:** la persona debe descubrir qué tarea corresponde, si tiene permiso y en qué orden resolverla. “No hay pendientes” puede entenderse como “todo está listo”, aunque haya trabajo bloqueado.

**Cómo debería funcionar:** resumen permanente de campaña: autorización, destinatarios, correos, revisión, programación y envío. Cada etapa debe indicar “completa”, “falta preparar”, “requiere otra persona” o “bloqueada por…”, con acceso directo a resolverla. Ejemplo: **“No se puede continuar: la autorización venció el 09/10. Solicitar una nueva autorización.”** El inicio debe permitir retomar esa campaña y distinguir tareas de bloqueos.

**Qué simplificar:** automatizar la lectura de requisitos y el cálculo de la siguiente tarea; conservar todas las decisiones humanas.

### F02 — Crítico: autorización vencida con fechas iniciales imposibles

**Pantalla/recorrido:** campaña “Concientización - Transporte Ficticio S.A.” → Programación; correo → revisión.

**Observación:** Programación propone Desde **13/10/2026** y Hasta **09/10/2026**. El correo dice “La autorización institucional no está vigente”, pero no ofrece allí un camino para renovarla. Programación permite ver los controles de previsualización y agenda antes de resolver este requisito.

**Por qué confunde:** parece un problema que puede corregirse cambiando una fecha, cuando falta autorización válida. La persona no debe averiguar qué documento permite operar ni reinterpretar el período firmado.

**Cómo debería funcionar:** mostrar el vencimiento antes del formulario operativo. Ofrecer “Ver autorización” y “Solicitar renovación con los datos existentes”. Hasta recibir y validar una autorización nueva, presentar la programación bloqueada con motivo y responsable. No sugerir intervalos invertidos ni extender automáticamente el consentimiento.

**Qué simplificar:** reutilizar los datos institucionales para una nueva solicitud; mantener la firma, revisión y trazabilidad de la nueva autorización.

![Programación con período invertido y selección faltante](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-preparation-schedule.png)

### F03 — Crítico: conviven caminos de prueba y avisos de envío poco contextualizados

**Pantalla/recorrido:** campaña en preparación → Live Test / Programación; Local → Pruebas autorizadas / Live Test anterior; campaña histórica → Programación.

**Observación:** la campaña en preparación ofrece “Live Test” y Programación. En Programación aparece un aviso de “único destinatario”, mientras el bloque de ejecución permite un máximo de hasta 20 entregas por acción. En una campaña histórica con transporte Mailpit, el aviso superior habla de Mailgun y el bloque inferior de ejecución en Mailpit. Local conserva varios accesos de pruebas.

**Por qué confunde:** “local” no permite saber por sí solo si habrá una captura o un correo externo. La persona debe interpretar la modalidad histórica, el entorno actual y dos recorridos de prueba. El aviso de un único destinatario no expresa lo mismo que un máximo de entregas.

**Cómo debería funcionar:** un único recorrido operativo de campaña. Mostrar **destino real de esa ejecución**, cantidad de direcciones y cantidad de entregas, fecha y autorización correspondiente. El histórico debe describir lo ocurrido. “Pruebas anteriores” debe abrir evidencia claramente identificada; una nueva prueba debe entrar al mismo recorrido canónico de campaña con su propio alcance.

**Qué simplificar:** retirar las entradas duplicadas del camino principal y llevar el historial de pruebas a herramientas administrativas. Conservar autorización por ejecución, confirmación explícita y tratamiento de incertidumbre sin reenvío.

### F04 — Alto: una campaña finalizada sigue ofreciendo trabajo operativo

**Pantalla/recorrido:** campaña histórica → Correos / Revisar correos / Programación / Resultados.

**Observación:** una campaña “Finalizada”, con resultados cerrados, muestra **+ Nuevo correo** habilitado. Revisión ofrece “Generar faltantes” y acciones de decisión; Resultados ofrece “Cerrar resultados”. La ficha también dice “Campaña sin activar”, como si todavía faltara una tarea.

**Por qué confunde:** el usuario no sabe si terminó, si debe activar algo o si puede agregar correos. Que el backend rechace después una acción no hace clara la pantalla.

**Cómo debería funcionar:** vista histórica orientada a resultados, informe y contenido conservado. Suprimir las acciones operativas que no correspondan a ese estado o explicar el bloqueo antes de abrirlas. “Crear otra campaña” puede reutilizar datos permitidos con una nueva identidad y autorización válida. Editar nombres, si está permitido, debe diferenciarse de modificar la ejecución.

**Qué simplificar:** derivar las acciones visibles del estado, sin alterar registros históricos.

![Campaña finalizada con alta de correo visible](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-campaign-historical.png)

### F05 — Alto: el orden de destinatarios y generación se descubre tarde

**Pantalla/recorrido:** Nuevo correo → Contenido / Destinatarios → generación.

**Observación:** Nuevo correo solicita nombre y contexto. La ficha abre Contenido y presenta “Elegir destinatarios”, marca, investigación y generación como acciones próximas. Los destinatarios existen también en organización y solicitud. El recorrido documentado exige fijar los destinatarios antes de producir contenido personalizado.

**Por qué confunde:** la persona puede empezar preparando un correo sin entender para quién lo está generando o por qué debe elegir otra vez direcciones ya declaradas. Reutilizar una nómina no equivale a confirmar que toda ella recibirá cada correo.

**Cómo debería funcionar:** preparar una audiencia de campaña desde la nómina autorizada y mostrar, por correo, sus destinatarios propuestos y diferencias. Antes de generar: **“Este correo se preparará para estas direcciones”**. La selección efectiva se guarda sólo con una decisión explícita. El resumen debe mostrar personas y casillas compartidas sin convertir una casilla en múltiples envíos.

**Qué simplificar:** reutilizar datos y proponer conjuntos; mantener la confirmación del conjunto exacto y la invalidación correspondiente si cambia.

### F06 — Alto: seleccionar para programar está escondido fuera de Programación

**Pantalla/recorrido:** campaña → Correos → desplegable de selección → Programación.

**Observación:** “Seleccionar correos para programación” está plegado debajo de la lista de correos. Programación dice “Confirmá una selección de correos antes de agendar”, sin una acción directa para elegirlos ahí. El desplegable aclara que aprobar no selecciona y que la confirmación reemplaza la selección anterior.

**Por qué confunde:** después de aprobar, el usuario espera poder programar. Debe volver a otra pestaña y localizar una sección plegada. También debe entender el alcance de un reemplazo de selección.

**Cómo debería funcionar:** “Preparar envío” reúne correos aprobados, versiones exactas, destinatarios y calendario. Mostrar incluidos/excluidos y, al reemplazar, qué cambia respecto de la selección guardada. El usuario confirma la selección desde ese espacio; la aprobación de contenido sigue siendo independiente.

**Qué simplificar:** eliminar la búsqueda entre pestañas y las previsualizaciones repetidas; no seleccionar automáticamente todos los correos aprobados.

### F07 — Alto: Programación presenta varias fases al mismo tiempo

**Pantalla/recorrido:** Programación → previsualización → agenda → activación → ejecución.

**Observación:** selección, fechas, preparación, activación, desactivación y ejecución aparecen en bloques simultáneos. Se vuelve a seleccionar la campaña dentro de su propia ficha. “Semilla de distribución” está expuesta en el formulario normal.

**Por qué confunde:** la persona ve controles de pasos futuros y conceptos que no representan una decisión de negocio. No sabe si “agendar”, “activar” y “enviar” forman una sola acción o tres compromisos distintos.

**Cómo debería funcionar:** mostrar progresivamente **Elegir qué enviar → Elegir fecha → Revisar plan → Guardar programación**. Después, presentar por separado “Autorizar esta ejecución” y, cuando corresponda y para el rol habilitado, la acción de enviar. Cada confirmación debe describir su efecto y conservar el resumen exacto. La campaña de la ficha ya está elegida. Las opciones deterministas avanzadas pertenecen a un desplegable secundario.

**Qué simplificar:** agrupar preparación y resumen; mantener como decisiones separadas aprobación, selección, programación, autorización y envío. Un asistente no debe convertir “Continuar” en autorización implícita.

### F08 — Alto: histórico y revisión vigente se mezclan

**Pantalla/recorrido:** campaña histórica → Revisar correos → ficha de correo.

**Observación:** la bandeja muestra correos “Pendiente” y variantes históricas “Aprobado” o “Enviado / aceptado” con asuntos equivalentes. La ficha del correo histórico muestra “Pendiente de aprobación” y “Sin revisión efectiva aprobada”, aunque la campaña terminó y tiene entrega registrada.

**Por qué confunde:** parece que falta aprobar algo que ya fue usado, o que la aprobación se perdió. Los estados pertenecen a registros diferentes, pero la UI no explica esa diferencia de manera útil.

**Cómo debería funcionar:** separar **Contenido histórico conservado** de **Revisión disponible para nuevas operaciones**. En campañas cerradas, presentar la evidencia registrada y sus límites. Si falta un vínculo histórico verificable, decirlo sin inferir aprobación, versión o destinatarios por semejanza del asunto. Nunca reparar esta confusión inventando retrospectivamente decisiones.

**Qué simplificar:** una presentación histórica coherente; conservar ambas evidencias y sus diferencias.

### F09 — Alto: no hay un inicio orientado a la tarea del aprobador

**Pantalla/recorrido:** sesión del aprobador → organización → campañas; analista → organización.

**Observación:** el aprobador entra en la ficha de organización, con campañas, solicitudes, formación y protección, antes de encontrar qué debe revisar. El analista tiene un menú más restringido y no ve las herramientas LOCAL; esto es una buena separación existente. No se observó una portada de “Mi revisión” para el aprobador.

**Por qué confunde:** separar permisos evita acciones indebidas, pero no identifica la tarea principal de cada persona. El aprobador no debería buscar su trabajo dentro de la jerarquía completa.

**Cómo debería funcionar:** portada según rol con su tarea principal y contexto suficiente. Aprobador: decisiones pendientes con contenido y destinatarios exactos. Analista: resultados autorizados. Responsable de campañas: preparación y bloqueos. Otras lecturas permitidas permanecen como opciones secundarias.

**Qué simplificar:** cambiar la entrada y la prioridad de navegación; no ampliar privilegios.

### F10 — Alto: Partner y operación institucional obligan a conocer dos altas

**Pantalla/recorrido:** Partner → Organizaciones / Autorizaciones → Simulator; Operator → Solicitudes / Nueva organización.

**Observación:** Partner tiene su alta comercial, autorizaciones por producto y usuarios. La operación requiere una organización institucional vinculada. En el acceso global del administrador a Partner se mostró “null · 0 organizaciones gestionadas” antes de elegir contexto. Con una membresía Partner real se mostró correctamente la cartera y un cliente.

**Por qué confunde:** “organización” puede significar cliente comercial, entidad operativa o cartera Partner. La persona puede interpretar una alta o producto activo como permiso suficiente para empezar una simulación.

**Cómo debería funcionar:** una ficha de cliente con progreso visible: **Datos comerciales → Solicitud institucional → Organización vinculada → Servicios y permisos → Campañas**. Cuando falte contexto, pedir elegir una cartera antes de mostrar un resumen vacío. Un enlace a campañas debe conservar el cliente autorizado. La vinculación sigue siendo explícita y verificable.

**Qué simplificar:** unificar la presentación y reutilizar datos compatibles; no fusionar autoridades comerciales, consentimiento institucional y permisos operativos.

### F11 — Alto: Guard y Formación no cargan completamente al entrar

**Pantalla/recorrido:** organización → Protección / Formación.

**Observación:** después de finalizar la navegación, Protección conserva “Comprobando estado” y Formación tiene espacios de datos vacíos. Al pulsar **Actualizar**, Guard muestra su estado deshabilitado y Formación sus métricas y recomendaciones reales. Se reprodujo en ambos tamaños.

**Por qué confunde:** no queda claro si está cargando, si no hay información o si el usuario debe realizar otra acción. En Guard, no conocer el estado actual vuelve difícil interpretar los controles de autorización.

**Cómo debería funcionar:** cargar la lectura al entrar y diferenciar cargando, sin datos, bloqueado y error. “Actualizar” queda como acción secundaria. No habilitar Guard automáticamente ni cambiar su bloqueo durante Simulator.

**Qué simplificar:** automatizar la consulta de estado, no los cambios de autorización.

### F12 — Medio: la navegación acumula niveles y nombres distintos para lo mismo

**Pantalla/recorrido:** Inicio → organización → campaña → correo.

**Observación:** hay navegación superior, navegación lateral global, secciones de organización, secciones de campaña, contexto del correo, breadcrumbs y pestañas. La ficha usa “Formación” y “Protección”, mientras la barra lateral dice “Academy · seguimiento” y “Guard · autorización”. Revisar correos también cambia de nombre entre accesos.

**Por qué confunde:** los accesos repetidos pueden parecer módulos diferentes. La barra lateral crece justo cuando el usuario necesita concentrarse en un correo.

**Cómo debería funcionar:** menú principal estable; organización y campaña expresadas en breadcrumb/contexto. Las pestañas son la navegación dentro del recurso. Usar **Formación (Academy)** y **Protección (Guard)** de manera consistente durante la transición. Búsqueda global y enlaces rápidos pueden mantenerse como atajos a la misma ficha.

**Qué simplificar:** quitar la repetición del árbol, menú contextual y pestañas para las mismas operaciones; no eliminar navegación libre.

### F13 — Medio: el correo concentra demasiadas tareas y no permite comparar con comodidad

**Pantalla/recorrido:** correo con tres versiones → Contenido / Historial → versión anterior.

**Observación:** la ficha combina modo ONLINE/OFFLINE, marca, investigación, regeneración, estado de revisión, selector de versión, contenido personalizado, evidencia, página educativa y decisiones. Historial sigue mostrando gran parte de los controles de generación. Se puede leer otra versión, pero no se observó una comparación simultánea de cambios.

**Por qué confunde:** “leer”, “cambiar la versión que miro”, “generar una nueva” y “aprobar” compiten en el mismo espacio. Comparar exige recordar el contenido anterior.

**Cómo debería funcionar:** contenido y estado de la versión inspeccionada primero. “Preparar nueva versión” abre opciones de generación; investigación puede ser una opción dentro de ese paso. Historial prioriza versiones, decisiones y **Comparar dos versiones**. Mantener visible qué versión se mira y cuál está aprobada para la operación, si existe, sin inferir que la última es la aprobada.

**Qué simplificar:** ocultar controles de creación cuando se está inspeccionando historia; reunir marca y escenario en la preparación. Si la investigación necesita persistencia o llamadas externas, debe iniciarse explícitamente, con progreso y cancelación claros.

### F14 — Medio: los avisos, tareas e historial tienen demasiado peso como destinos separados

**Pantalla/recorrido:** Inicio → campana / Solicitudes / Pendientes / Actividad.

**Observación:** hay tres notificaciones no leídas de solicitudes ya vinculadas y cero solicitudes pendientes. El producto sí diferencia avisos de tareas, pero obliga al usuario a consultar varios lugares para comprender qué requiere trabajo. Actividad usa textos genéricos como “Operación registrada”.

**Por qué confunde:** un badge puede interpretarse como tareas sin completar. Un registro genérico no explica qué hizo otra persona ni cuál es su efecto.

**Cómo debería funcionar:** “Mi trabajo” reúne tareas accionables y bloqueos con enlaces exactos. La campana conserva novedades y leído/no leído, distinguiendo avisos ya resueltos. Actividad permanece como historial secundario con verbos humanos: “Se aprobó la versión 2 de…”, según la evidencia disponible.

**Qué simplificar:** reunir la entrada a tareas; no borrar avisos no leídos ni marcar automáticamente como leído por estar resuelta la solicitud.

### F15 — Medio: los vacíos y errores no siempre ofrecen una salida útil

**Pantalla/recorrido:** Solicitudes → filtro Pendientes; enlace de correo inexistente; login → ayuda de contraseña.

**Observación:** con solicitudes existentes, al filtrar pendientes se muestra “No hay solicitudes recibidas”. El enlace inválido muestra un mensaje conservador correcto y “Volver a intentar”. La recuperación de contraseña indica contactar administración, sin una acción de contacto en esa vista.

**Por qué confunde:** ausencia por filtro parece ausencia total. Reintentar un enlace inexistente no resuelve el problema. La ayuda de acceso depende de conocer un canal externo.

**Cómo debería funcionar:** “No hay solicitudes pendientes. Ver todas”; error con “Volver a campañas” y búsqueda de recursos permitidos; recuperación con un canal definido. Conservar el mensaje que no revela si el recurso existe en otra organización.

**Qué simplificar:** reconocer el contexto del vacío y ofrecer una acción segura; no reducir controles de acceso para mejorar el error.

### F16 — Medio: resultados y cierre requieren interpretar estados técnicos

**Pantalla/recorrido:** campaña → Resultados e informe.

**Observación:** una campaña sin entregas presenta ceros, “tracking cerrado”, modo interno y controles de cierre/PDF habilitados. La histórica expone “automatic” y otros estados operativos. La explicación de aceptación por transporte es correcta, pero domina el resumen técnico sobre la interpretación de resultados.

**Por qué confunde:** cero puede parecer un resultado final, aunque todavía no hubo envío. Cerrar parece una tarea disponible incluso si la campaña ya cerró o no comenzó. No hay una transición visible de hallazgos a acciones de concientización dentro de la campaña.

**Cómo debería funcionar:** antes de enviar, “Todavía no hay resultados”; después, entregas aceptadas, aperturas y clics con alcance y límites. Explicar personas únicas y casillas, sin llamar “personas” a todas las direcciones. Cierre: motivo, efecto sobre nuevas entregas/eventos y estado final. Después, **Descargar informe final** y **Ver recomendaciones de formación**, con el contexto autorizado y límites de privacidad.

**Qué simplificar:** consultar automáticamente el resultado al entrar y mostrar cierre/descarga según estado. No cerrar automáticamente por visitar la pantalla, enviar formación ni inventar atribuciones.

### F17 — Medio: móvil contiene un desborde real y demasiado desplazamiento

**Pantalla/recorrido:** 390 × 844 → Programación de campaña histórica; formulario institucional; correo en preparación.

**Observación:** en la programación histórica, la página alcanza **398 px de ancho para un viewport de 390 px**, con el selector de campaña excediendo el ancho visible. El formulario institucional inicial alcanza **6054 px de alto**, y el correo de preparación **2630 px**. El menú móvil y la ruta completa están disponibles; no todas las pantallas desbordan.

**Por qué confunde:** controles recortados y acciones situadas después de largos bloques hacen difícil mantener orientación. Que una página sea estrecha no significa que el recorrido sea cómodo en teléfono.

**Cómo debería funcionar:** controles que ajusten al ancho; encabezado compacto de campaña/correo; formularios por secciones con progreso y resumen; una acción principal visible en la etapa actual. Historial, evidencia y opciones avanzadas plegables. Conservar texto legal completo y revisión final antes de firmar.

**Qué simplificar:** reducir simultaneidad y desplazamiento, sin quitar campos necesarios ni controles de consentimiento.

### F18 — Medio: los módulos públicos no forman un recorrido continuo

**Pantalla/recorrido:** sitio público → Simulator / Partner / Guard / Academy / Verify.

**Observación:** la vista previa pública de Simulator termina en “Consultar Simulator”; Partner ofrece abrir su consola; Guard indica instalar una extensión y consultar; Academy permite practicar en la página; Verify analiza desde otra página. Son entradas con mecanismos y destinos distintos. El centro LOCAL además presenta herramientas técnicas junto a módulos de producto.

**Por qué confunde:** la persona debe conocer el catálogo de productos y distinguir una página comercial, una herramienta personal y una consola interna. Consultar, contratar y operar se parecen en algunos accesos.

**Cómo debería funcionar:** en el sitio público, rutas humanas: **Solicitar una simulación**, **Revisar un mensaje**, **Practicar**, **Gestionar mis clientes**, **Ingresar**. En la aplicación autenticada, presentar sólo los servicios y tareas autorizados. Guard necesita una guía de conexión y estado clara; Verify y Academy pueden conservar su experiencia personal sin convertirse en pasos obligatorios de una campaña.

**Qué simplificar:** unificar cabecera, identidad de navegación y retorno donde corresponda; reservar n8n, base de datos y diagnóstico para administración técnica. La extensión de Gmail conserva su superficie propia.

## 4. Propuesta de organización de toda la plataforma

No conviene una única pantalla gigante ni un asistente que impida volver a tareas anteriores. Conviene una **ficha canónica por recurso**, navegación libre y una guía opcional que coordine el trabajo. La persona puede llegar desde búsqueda, tareas, organización o Partner; siempre entra a la misma campaña y al mismo correo.

### Navegación principal propuesta

| Destino | Para qué sirve | Qué absorbe o desplaza |
|---|---|---|
| **Inicio / Mi trabajo** | Retomar campañas, revisar tareas, detectar bloqueos y ver novedades relevantes | Pendientes como vista/filtro; actividad resumida, sin otra portada paralela |
| **Campañas** | Crear, preparar, autorizar según rol, seguir y consultar campañas | Revisión, selección, programación y resultados como etapas de la misma ficha |
| **Organizaciones** | Perfil, autorización institucional, destinatarios, campañas y servicios habilitados | Separar datos institucionales de gestión técnica; no repetir todas sus pestañas en el menú lateral |
| **Solicitudes** | Recibir, revisar y admitir solicitudes institucionales | Entrada administrativa de altas y vinculaciones; también accesible desde Mi trabajo |
| **Formación / Protección** | Aprendizaje y estado de herramientas según permisos | Academy y Guard con nombres consistentes; secundarios para quien sólo prepara campañas |
| **Administración** | Usuarios, permisos, catálogo, integraciones, auditoría y pruebas técnicas | Herramientas LOCAL y legado en secciones secundarias; accesos sólo cuando el rol lo permite |

**Partner:** “Clientes” y “Mi equipo” como prioridades propias. La ficha de un cliente incluye su vínculo institucional y sus servicios. Abrir una campaña conserva el cliente y el alcance autorizado. La administración global no debe mostrar un resumen de cartera sin pedir primero un contexto válido.

**Personas que aprenden o revisan un mensaje:** entrada a Academy, Verify o Guard; no a organizaciones, aprobaciones, programación ni configuraciones de campaña.

La auditoría histórica permanece accesible para los roles que la necesitan. No hace falta que sea un destino principal para todos los operadores. La campana conserva avisos; no sustituye el estado de la campaña.

### Qué debería priorizar cada rol

Esta tabla organiza la experiencia; **las capacidades efectivas deben seguir exactamente los permisos vigentes**.

| Perfil | Entrada y tarea principal | Accesos secundarios | Qué no debe dominar su pantalla |
|---|---|---|---|
| Administrador de plataforma | Solicitudes, bloqueos de organizaciones y supervisión | Usuarios, permisos, configuración, auditoría y herramientas LOCAL | Diagnóstico técnico en el camino de una campaña |
| Responsable de campañas | Campañas por preparar y bloqueos | Destinatarios y contenido de su organización; formación/protección si tiene permiso | Gestión global, carteras ajenas y configuración técnica |
| Aprobador | Mi revisión: solicitudes o contenidos que pueda decidir y autorizaciones que le correspondan | Contexto de la campaña, destinatarios y evidencia necesaria | Generación, catálogo, alta de clientes y controles administrativos |
| Analista | Resultados e informes de su alcance | Contexto agregado e histórico autorizado | Formularios para crear, aprobar, habilitar o enviar |
| Partner administrador | Cartera, onboarding y equipo | Productos, permisos comerciales y operación vinculada autorizada | Objetos de otras carteras o apariencia de autoridad operativa automática |
| Partner gestor/analista | Tareas o resultados permitidos en su cartera | Lecturas necesarias para su función | Gestión de permisos o decisiones que no le corresponden |
| Participante / responsable de casilla | Prácticas y herramientas personales habilitadas | Su progreso privado y ayuda | Métricas de otras personas o panel operativo |

Si una tarea debe resolverla otro rol, mostrar **quién puede hacerlo** y su estado. No ofrecer una acción que luego sólo devuelva un error de permiso. No conceder autoridad automáticamente por estar en Partner o por haber contratado un servicio.

## 5. Flujo integral de campañas propuesto

**Solicitud institucional → revisión y vinculación explícita → campaña → preparación guiada → revisión → programación → autorización → envío → resultados → cierre e informe.**

La guía dentro de la campaña tiene cinco espacios comprensibles:

| Espacio de trabajo | Lo que hace la persona | Lo que Hooklight puede preparar automáticamente |
|---|---|---|
| **1. Alcance** | Confirma organización, objetivo y autorización aplicable | Traer datos de la solicitud, mostrar vigencia y señalar bloqueos |
| **2. Destinatarios** | Confirma quiénes participan y qué recibe cada grupo/casilla | Reutilizar la nómina autorizada y proponer conjuntos sin guardarlos como decisión implícita |
| **3. Correos** | Define escenarios, prepara contenido, inspecciona variantes y compara versiones | Reutilizar contexto y marcas autorizadas, mostrar qué falta antes de generar |
| **4. Revisar y programar** | Revisa versiones y destinatarios; confirma qué ejecutar y las fechas | Resumen exacto, calendario dentro del período y comprobación de requisitos |
| **5. Resultados y cierre** | Sigue la ejecución, interpreta resultados, decide cierre y descarga informe | Cargar estados y métricas; presentar recomendaciones y límites de medición |

Estos cinco espacios **no reducen las decisiones de seguridad a cinco clics**. En el cuarto se conservan decisiones distintas, con resumen y efectos propios:

1. **Aprobar contenido:** se aprueba una versión exacta, con sus destinatarios y evidencia pertinente; no envía.
2. **Confirmar qué ejecutar:** se eligen correos y versiones aprobadas; no agenda ni envía.
3. **Guardar programación:** se congelan fechas y plan; no autoriza ni envía.
4. **Autorizar esta ejecución:** sólo el rol permitido, con el plan exacto visible; no debe confundirse con el envío inmediato.
5. **Enviar o ejecutar en la modalidad permitida:** acción explícita, claramente rotulada, con destinatarios, cantidad, horarios y destino. Debe respetar la semántica actual del sistema; no introducir despacho automático como parte de este rediseño.

Un resumen final puede mostrar **“2 correos, versiones 2 y 3, 12 direcciones, 18 entregas, del 14 al 16 de octubre, horario Buenos Aires, captura local”**, usando exclusivamente datos persistidos del plan. No debe asumir que un correo por persona, una dirección y una entrega son equivalentes.

Tras cada operación confirmada, mostrar un resultado concreto y el próximo paso. Si hay pérdida de respuesta o ejecución incierta, presentar “Estamos comprobando el resultado” o “Requiere conciliación”; no proponer repetir un envío. Si cambia una versión, audiencia o autorización, identificar qué revisión/selección/programación dejó de ser utilizable y guiar a una nueva decisión sin reescribir evidencia previa.

### Recorrido actual frente al propuesto

La columna actual combina navegación observada y operaciones del runbook existente. Las operaciones que escriben no se ejecutaron en esta auditoría. No se midió un número total de clics ni se atribuye una reducción porcentual.

| Tramo | Recorrido actual | Recorrido propuesto |
|---|---|---|
| Llegada | Sitio / centro LOCAL / Operator / Partner con entradas distintas | Entrada según tarea y rol; misma ficha de recurso al operar |
| Solicitud | Formulario largo → revisión y firma → bandeja → revisión → crear/vincular | Secciones con progreso → firma completa → tarea de admisión con datos y continuidad |
| Organización | Solicitud vinculada o alta manual; distintos caminos de Partner | Ficha institucional común con vínculo comercial explícito cuando corresponda |
| Campaña | Crear → lista de correos y pestañas sin progreso integral | Crear → estado y bloqueos → guía opcional retomable |
| Audiencia/contenido | Nuevo correo → Destinatarios → guardar → Contenido → generar → revisar | Audiencia reutilizada y confirmada → preparación del correo con destinatarios visibles → revisión |
| Selección | Volver a Correos → desplegable → previsualizar → confirmar | Selección visible dentro de Preparar envío, con versiones y audiencia exactas |
| Fechas | Otra pestaña, selector de campaña y varios bloques simultáneos | Calendario de la campaña actual, después de resolver los requisitos |
| Autorización/envío | Agendar → activar → ejecutar; mensajes de modalidades y legado | Decisiones diferenciadas dentro del mismo recorrido, destino y efecto explícitos |
| Resultado | Consultar → interpretar estados técnicos → cerrar → PDF | Estado automático de lectura → resultados interpretables → cierre confirmado → informe final |
| Formación | Módulo separado de organización o página pública | Recomendaciones enlazadas desde resultados; progreso privado y métricas agregadas |

## 6. Pasos que pueden eliminarse o automatizarse

| Cambio de experiencia | Automatización o eliminación segura | Decisión que permanece explícita |
|---|---|---|
| Abrir una ficha | Cargar lecturas, estado, contexto y próximos requisitos | Ninguna escritura por visitar la pantalla |
| Organización/campaña | Trasladar datos institucionales ya registrados y permisos de lectura aplicables | Admisión y vinculación institucional; consentimiento nuevo cuando corresponde |
| Preparar audiencia | Reutilizar nómina autorizada y mostrar una propuesta | Guardar el conjunto exacto para el correo/campaña |
| Preparar contenido | Reutilizar objetivo, sistemas y escenario declarado; avisar si faltan datos | Generar o regenerar, y aprobar una versión específica |
| Preparar envío | Evitar reelección de campaña y navegación a una selección oculta | Confirmar selección y reemplazos con sus efectos visibles |
| Calendario | Proponer horarios válidos y calcular el plan dentro de límites | Confirmar fechas y programación; autorizar la ejecución por separado |
| Seguimiento | Consultar automáticamente estados persistidos | Ejecutar envíos, conciliar incertidumbres; nunca auto-reenviar |
| Resultados | Cargar métricas y recomendaciones al entrar | Cerrar resultados y confirmar efectos del cierre |
| Interfaz | Plegar evidencia detallada, semilla, proveedor y soporte por ID | Acceso avanzado sólo para quien lo necesita y tiene permiso |

No se propone eliminar autorización institucional, separación de roles, aislamiento entre organizaciones, aprobación, selección exacta, auditoría, trazabilidad, límites de envío o comprobaciones previas. Tampoco elegir destinatarios desde asuntos, ordenar versiones para inferir aprobación o tratar readiness como permiso de envío.

## 7. Plan de corrección por prioridad

| Orden | Corrección | Criterio de aceptación UX |
|---|---|---|
| **P0.1** | Estado de campaña, bloqueo principal y siguiente acción (F01/F02) | Una persona identifica qué falta, por qué y quién puede resolverlo; nunca ve un período sugerido invertido |
| **P0.2** | Coherencia de destino de envío y vista histórica (F03/F04/F08) | Se distingue captura local, envío externo e histórico sin ayuda; campañas cerradas priorizan consulta/informe |
| **P1.1** | Audiencia y preparación de correo en orden comprensible (F05/F13) | No se recargan datos institucionales; antes de generar se conoce la audiencia; comparar no exige memorizar contenido |
| **P1.2** | Preparación de envío que reúne selección, calendario y resumen (F06/F07) | No se buscan requisitos en otras pestañas; aprobación, selección, agenda, autorización y envío siguen diferenciados |
| **P1.3** | Entradas por rol y puente Partner–operación (F09/F10) | Cada rol encuentra primero su trabajo; la cartera conserva contexto; ningún permiso comercial aparenta autorizar envío |
| **P1.4** | Carga automática de Guard/Formación y estados completos (F11) | Entrar basta para conocer estado; vacío, error y bloqueo no se presentan como carga indefinida |
| **P2.1** | Menú estable, nombres consistentes y Mi trabajo (F12/F14) | Accesos repetidos llevan al mismo recurso; aviso no leído se distingue de tarea pendiente |
| **P2.2** | Vacíos, recuperación, resultados y cierre (F15/F16) | Todo bloqueo tiene una salida autorizada; ceros sin envío no aparentan un resultado final |
| **P2.3** | Ajustes móviles y entrada pública (F17/F18) | Sin desborde a 390 px, acciones alcanzables y rutas humanas claras para solicitar, ingresar, practicar o revisar |

**Antes de implementar:** convertir este diseño en un prototipo navegable con los mismos casos observados: solicitud vinculada, autorización vigente/vencida, campaña en preparación, campaña cerrada, correo sin contenido y con múltiples versiones, usuario sin permiso y resultado incierto. Validar organización y vocabulario con Martina antes de ajustar sólo estilos. Esta auditoría no autoriza implementación.

**Validación posterior:** prueba con personas que no conocen la arquitectura, con datos sintéticos y entorno aislado autorizado. Pedirles completar el recorrido sin mencionar nombres de bloques internos, sin consola ni guía externa. Registrar ayudas solicitadas, retrocesos, errores de interpretación, comprensión de destinatarios/destino y recuperación de bloqueos. El envío y las decisiones persistentes requieren un alcance de prueba autorizado aparte; no están cubiertos por esta auditoría de lectura.

La aceptación debe verificar que la persona entiende cada compromiso antes de confirmarlo, puede continuar tras una interrupción y encuentra el informe correcto. No declarar éxito UX únicamente porque las operaciones técnicas funcionen o las páginas no desborden.

## 8. Qué impide completar una campaña sin ayuda hoy

La persona nueva no recibe un mapa del trabajo restante; debe descubrir que seleccionar destinatarios, generar, aprobar, elegir para ejecutar, agendar, autorizar y enviar son compromisos distintos, repartidos en varias vistas. Programación pide resolver una selección escondida en otra pestaña. Una autorización vencida no conduce a su renovación y puede producir fechas iniciales imposibles. Los mensajes de modalidad mezclan límites del flujo anterior, envío externo y ejecución histórica. Los controles operativos y revisiones pendientes permanecen visibles en campañas finalizadas. La tarea cambia según el rol, pero la entrada no siempre cambia con ella.

Por eso, la respuesta es **NO** como evaluación de autonomía y claridad del producto observado. No se afirma que sea imposible para toda persona, ni que un usuario experimentado no pueda completar el circuito. Se afirma que **Hooklight todavía exige aprendizaje de su organización interna para operar con confianza**.

La solución prioritaria es una campaña que explique su estado y coordine el trabajo, con navegación por tarea y permisos. Las decisiones sensibles se mantienen, pero se presentan en el momento y lugar donde la persona puede comprenderlas.

## 9. Conservación y evidencia adicional

Se crearon exclusivamente este informe y artefactos de auditoría en `outputs/ux-audit-20261013`. No se modificaron archivos funcionales, secretos, configuraciones, datos institucionales, evidencia histórica ni roles. No hubo generación, envío, activación, cierre, commit, push, VPS o DNS. El servidor estático temporal terminó y el puerto público volvió a su estado inicial de indisponibilidad.

El índice Git conserva SHA-256 **64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789**, igual al inicio. El checkout contenía cambios previos; no se atribuyen a esta auditoría. El bloqueo de red evitó peticiones externas de fuentes del sitio; la tipografía pública puede diferir de una sesión conectada.

Capturas adicionales útiles:

- [Selección de correos desplegada](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-selection-expanded.png).
- [Contenido e historial de tres versiones](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-preparation-email-history.png).
- [Entrada del aprobador](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-role-approver.png).
- [Programación histórica en móvil](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/390-campaign-schedule.png).
- [Formulario institucional en móvil](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/390-intake.png).
- [Guard después de consultar su estado](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-organization-guard-refreshed.png).
- [Formación después de consultar sus datos](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-organization-academy-refreshed.png).
- [Centro LOCAL antes de la vista previa pública](C:/Users/marti/Desktop/UTN/TESIS/PHISHING-SIMULATION/Hooklight-Thesis/outputs/ux-audit-20261013/1440-local-center-installed.png).

Los datos de las capturas pertenecen al entorno existente. El informe omite direcciones personales que no son necesarias para explicar los hallazgos; las capturas completas deben manejarse como evidencia local del proyecto.
