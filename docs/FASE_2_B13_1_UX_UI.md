# B13.1 — Corrección UX/UI posterior a aceptación manual

06/10/2026. Implementación disponible en LOCAL; **aceptación UX pendiente de Martina**.
La prueba manual rechazó la experiencia B13. Sus resultados técnicos históricos
se conservan, pero no acreditan aceptación de producto. Este documento prevalece
sobre la presentación visual anterior de B13; los contratos de seguridad siguen vigentes.

## Cambios y fronteras

- Header con Inicio, Organizaciones, Campañas, Solicitudes, Actividad, Buscar,
  cuenta, Salir rojo y espacio honesto de notificaciones. Los desplegables son
  popovers posicionados: no aumentan la altura del header. Mobile conserva las
  áreas principales y el acceso de búsqueda con nombre accesible.
- Sidebar colapsable en desktop y menú con fondo, Escape, foco, Tab/Shift+Tab e
  `inert` en mobile. LOCAL → Local / Live Test sólo para platform_admin.
- “GLOBAL”, “Cambiar contexto” y el selector dejaron de ser navegación visible.
  El alias `#/global` y los intercambios backend permanecen internos. Entrar es
  abrir Hooklight; abrir una organización es abrir un recurso autorizado.
- Organización: icono de contenedor, encabezado propio y colección de campañas.
  Campaña: icono/acento y colección de correos con accesos reales a revisión,
  programación y resultados. Correo: encabezado de pieza, aprobación registrada
  separada de ejecución y tarjetas de versiones. No se inventan cantidades o
  una próxima acción basada en datos que B12 no publica.
- Cards completas son enlaces, con teclado/tap y nombres humanos. Los nombres
  técnicos legacy reciben un fallback de presentación; no se cambia ninguna fila.
  Versión reemplaza Revisión en la navegación nueva, conservando contratos wire.
- Breadcrumbs con padres reales y Volver al nivel anterior. Mobile ofrece “Ver
  ruta completa” para saltar niveles sin perder el botón Volver.
- Una sola búsqueda B12, desde header/sidebar/Inicio. Busca Organization, Campaign,
  Email y Revision autorizados. Analyst sólo recibe los tipos permitidos por B12.
  No se ofrece un filtro de participantes sin contrato de lectura autorizado.
- Se retiró el banner amarillo repetido. Un aviso de prueba sólo aparece en la
  Campaign afectada. Pendientes y Actividad siguen separados de Notificaciones.
- Login directo: HOOKLIGHT / PANEL OPERATIVO / Iniciar sesión / Correo / Contraseña /
  Ingresar. “¿Olvidaste tu contraseña?” identifica explícitamente la ausencia de
  recuperación web y remite a la administración, sin solicitar datos ni enviar nada.
- Estados de carga/vacío/error, animaciones breves, foco y reduced motion. Los
  vacíos no simulan altas futuras. Colores de estado con significado y controles
  cómodos para tap. El botón primario usa un tono más oscuro para contraste.

“+ Nueva campaña” está junto a Campañas dentro de la organización y reutiliza
íntegramente B03: nombre elegido, autorización institucional, operación idempotente
y campaña desactivada. No crea una Organization. Después de crear abre la Campaign
canónica. Las UI de Nueva organización, Nuevo correo y destinatarios no se inventan.

Partner conserva cartera/onboarding/productos/autorizaciones/equipo propios.
Academy conserva formación personal y seguimiento organizacional existentes;
Guard conserva análisis elegido por la persona y autorización organizacional.
La navegación del Operator sólo enlaza su supervisión existente; no traslada
portales personales ni funciones Partner ni introduce roles nuevos.

## Seguridad y runtime

Sin cambios de backend/auth/SQL, políticas, membresías, secrets, guard o config.
Se conserva B12: token GLOBAL real sólo para admin humano, Organization NULL,
resolver autorizado, padres comprobados, adopción del propietario y FORCE RLS.
Los tokens técnicos siguen sin adquirir autoridad de usuario/GLOBAL.
Permisos reales y validaciones de cada comando B01–B12 siguen en servidor.

Epoch/token, AbortController y generation impiden instalar respuestas o tokens
tardíos. Un 401 anterior no cierra la sesión nueva; un 401 vigente limpia sesión,
contenido y vuelve al login. Logout también limpia la consulta de búsqueda y la
shell. Refresh/Back/Forward y aliases Partner siguen usando el mismo resolver.

El runtime encontrado tenía `local_live_test`, transporte `mailgun`, flag de worker
configurado true pero **worker efectivo false** por su predicado de modo/transporte,
WF9 inactivo y flag live_send true. No se modificó ni se habilitó esa configuración.
No se ejecutó ninguna acción de generación, preparación, aprobación, activación,
envío, retry, guard, proveedor o workflow. No se consultó diagnóstico externo.

La actualización LOCAL consiste sólo en seis assets del servicio existente,
con copia previa en `outputs/b13-1/runtime-before`. Sin rebuild/restart de servicios,
migraciones, despliegue externo ni cambios de backend. Las lecturas HTTP privadas
de prueba usaron un token temporal emitido por el backend, sólo en memoria; sin
credenciales cambiadas ni tokens guardados. Las llamadas POST reales fueron sólo
los intercambios de contexto existentes, sin escrituras de dominio.

## Hallazgos y trabajo diferido

| Destino | Requisito, dependencia y motivo |
|---|---|
| **B14** | Inicio completo: acciones primarias arriba, + Nueva organización, + Nueva campaña, tarjetas resumen clickeables hacia conjuntos reales, continuar trabajando, requieren atención, actividad reciente y búsqueda visible. Cada resumen debe indicar alcance y destino. B13.1 sólo presenta accesos de navegación, sin contadores ni prioridades ficticias. |
| **B14** | Alta explícita/manual LOCAL de Organization y revisión administrativa legacy. El formulario externo llega como Solicitud; matching/catálogo/Excel/conflictos previos y confirmación humana preceden a vincular/crear. Nunca deduplicar por similitud ni crear sin revisión. |
| **B15** | Ficha operativa profunda de Campaign: destinatarios, selección B08, programación, bloqueos, activación, resultados/informe. Los accesos actuales reutilizan pantallas existentes; no se construyó el workflow final. |
| **B16** | Nuevo correo con título humano, renombrado seguro, regeneración/edición como nueva versión del mismo Email, recipients, comparador y selección explícita. No hay botón que simule esta UI ni modificación de datos legacy. |
| **B17 + bloque adicional NOTIFICACIONES** | Sistema real por usuario/rol/permisos, después de fijar experiencias/autoridad B17 y antes de su aceptación integral B24. Requiere contrato de eventos, estado leído/no leído, deduplicación y política de email. No está implementado por los actuales B01–B24: se requiere un bloque adicional autorizado, sin renumerarlos. La campana B13.1 dice “todavía no disponibles”, no tiene badge ni consulta /pending. |
| **Bloque adicional AUTH; integración UX B17** | Recuperación segura y ciclo de sesión/refresh/revocación. No existe endpoint de recuperación ni refresh en la arquitectura actual. Definir contrato y dependencia de identidad/correo antes de exponer un reset; no corresponde a B14/B15/B16. |
| **B18** | Centro de diagnóstico completo autorizado. B13.1 agrupa Local y Live Test; el centro básico previo /local sigue compatible, con detalles técnicos dentro del acceso Local, sin cinco entradas principales nuevas. |
| **B21** | Nuevas pruebas con selección/alta explícita y nombres humanos. La fábrica legacy todavía crea Organization y nombre técnicos automáticamente; su formulario se oculta en la nueva navegación para no ofrecerlo como el flujo futuro. Su endpoint compatible no se modifica ni se ejecuta. |
| **B17 + lectura adicional autorizada** | Búsqueda de participantes sólo tras definir/probar contrato de privacidad y autoridad. B12 no publica participantes globales; la búsqueda actual sólo ofrece los tipos que realmente soporta. |

Modelo de notificaciones futuro: **evento → pendiente si exige acción → aviso
in-app si debe informar → email según política → actividad/auditoría**.
Pendiente es tarea; Notificación es aviso; Actividad es historial. Un usuario sin
permiso no recibe una notificación accionable. Aprobación requerida/próxima,
campaña próxima bloqueada, solicitud que exige intervención y error operativo
pueden usar email según política. Cada aviso debe enlazar al recurso acreditado;
no debe equivaler a autorización para ejecutar. Cero email real en B13.1.

La sesión corta tiene una causa confirmada: `HOOKLIGHT_ACCESS_TOKEN_SECONDS`
default **300 s**, clamp **60–900 s**, efectivo **300 s** en el runtime. La UI guarda
el access token en sessionStorage; no hay refresh ni renovación silenciosa.
Los intercambios autorizados emiten otro token con la misma política. No se amplió
TTL ni se ocultó expiración. La mejora del ciclo de sesión requiere AUTH/B17.

Residual real: Solicitudes globales consume referencias intake del pending B12
paginado; no es un inventario global nuevo de todas las solicitudes históricas.
Las vistas completas por Organization conservan el flujo previo. Fichas de correo
no muestran artefactos/destinatarios B16 y la revisión abre el panel B07 de campaña;
no se presenta como editor profundo de un solo correo. El login OIDC real y la
usabilidad con personas externas no fueron validados en esta corrección. Algunos
fallbacks de nombres legacy pueden repetirse: no se inventa una identidad humana
ni se cambia su nombre en DB; edición segura corresponde a B14/B15/B16 y al flujo
de nueva prueba B21, según entidad.

## Evidencia y aceptación

`outputs/b13-1`: baseline/hashes, copia de auditoría previa, assets runtime anteriores,
JUnit Python, resultados de frontend, 40 screenshots de assets reales con APIs
sintéticas aisladas, y verificación HTTP/DB real separada. El frontend prueba
los ocho roles, navegación, jerarquía, cards, búsqueda, formularios B03, aliases,
errores/vacíos, sidebar, foco, reduced motion, 401 vigente/tardío y requests lentos.
Se comprueba ausencia de overflow en cada captura y cero errores JS inesperados
o requests externos. **Las capturas autenticadas usan datos sintéticos**, sin crear
recursos para screenshots en la DB real. El login instalado fue inspeccionado
adicionalmente en el navegador real, sin leer contraseñas.

Resultados y prueba de baseline: apéndice B13.1 de AUDITORIA_FINAL.md y
`outputs/b13-1/preservation.json`. La evidencia B13 anterior permanece íntegra.

**No declarar B13/B13.1 aceptado por tests. La aceptación final es manual de Martina.**
Detener aquí; no iniciar B14.

## Rutas para revisión manual

Base: `http://127.0.0.1:8010/operator/`. Actualizar el navegador e ingresar con la
cuenta autorizada. Durante esta revisión navegar y consultar; las acciones de
aprobar, activar y enviar siguen siendo acciones distintas de una navegación.

| Pantalla | Ruta |
|---|---|
| Login | `/operator/` tras Salir |
| Inicio | `/operator/#/global` (alias interno; la pantalla dice Inicio) |
| Organizaciones | `/operator/#/organizations` |
| Campañas | `/operator/#/campaigns` |
| Solicitudes | `/operator/#/intakes` |
| Actividad | `/operator/#/activity` |
| Pendientes | `/operator/#/pending` |
| Buscar | `/operator/#/search` |
| Local | `/operator/#/local` |
| Live Test, inventario | `/operator/#/live` |
| Centro de inicio LOCAL previo | `/local/`, desde detalles de Local |
| Organization real comprobada | `/operator/#/organizations/05c0e178-07d0-4a6a-a5f4-854ae60801c9` |
| Campaign real comprobada | `/operator/#/campaigns/intake-01ab631e-a968-4331-bbc3-9cc12a1dcc66` |
| Email real comprobado | `/operator/#/emails/d3c9117a-ff45-5d6d-ad59-e653f518ba2f` |

Para revisar otra entidad: tocar la card de su nombre. Volver devuelve al padre;
el breadcrumb permite saltar niveles. En 390×844, “Ver ruta completa” muestra
todos los niveles. Sidebar: ☰, Escape o tocar el fondo. Buscar del header,
sidebar e Inicio conduce al mismo formulario. Verificar cuenta/campana sin
alterar altura del header; campana no promete notificaciones activas.

Rollback visual reversible: restaurar sólo los seis assets anteriores desde
`outputs/b13-1/runtime-before` al runtime/checkout de manera coordinada. Conservar
backend B13, protección token_kind, datos, outputs y Git index. No ejecutado.


## Continuación autorizada el 2026-10-06

La segunda devolución manual no aceptó B13.1 y autorizó B13.2/B14. Sus correcciones, alcance, evidencia y nueva guía de aceptación están en [FASE_2_B13_2_B14_UX.md](FASE_2_B13_2_B14_UX.md). Esta guía conserva la entrega histórica anterior; su límite NO B14 fue ampliado explícitamente por esa nueva solicitud. B13.2/B14 también esperan la aceptación UX manual de Martina.
