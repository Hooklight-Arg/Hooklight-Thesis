# B13 — Navegación común y contexto seguro

> **06/10/2026: presentación UX reemplazada por B13.1; aceptación manual pendiente.**
> Consultar `FASE_2_B13_1_UX_UI.md`. Las descripciones de GLOBAL/selector visibles
> siguientes documentan B13 anterior. Contexto interno, ownership, auth y RLS
> permanecen vigentes; la prueba manual rechazó su presentación original.

Implementación LOCAL de B13 original, FASE 2D y ADENDA UX POST-B02. La navegación
reutiliza los recursos/ownership/capacidades B12; no crea entidades de navegación.
B14 y FASE 3 permanecen pendientes/pausada, respectivamente.

## Entrada y contexto

El login del Operator solicita `context=auto`. Es una ampliación focal y aditiva:
el backend verifica contraseña o identidad OIDC y membresías activas. Sólo un
platform_admin acreditado obtiene un token GLOBAL con Organization NULL. Los
demás roles conservan el contexto Organization existente. No se selecciona una
Organization para fabricar la entrada del admin. Los defaults `organization`
y el contexto explícito `global` de B12 permanecen compatibles. `auto` con un
padre Organization en el intercambio OIDC se rechaza antes del proveedor.

Una sesión administrativa compatible que ya tenía token Organization se
intercambia mediante `POST /v1/auth/context/global` antes de navegar. Nunca se
reinterpreta su token como GLOBAL. El intercambio Organization conserva token_kind; no convierte una sesión técnica en usuario. Los tokens técnicos no adquieren autoridad
GLOBAL; el backend mantiene su denegación. No se inventan tokens en JavaScript.

Al entrar sin destino explícito, el admin abre `#/global`. La entrada contiene
únicamente dos enlaces: explorar organizaciones y encontrar una campaña. No
hay métricas, tarjetas de pendientes/actividad, alta de Organization ni revisión
de clasificación B14. Los demás roles entran a su Organization autorizada.

Los accesos Hooklight del sidebar llevan al nivel global del admin mediante
intercambio backend. En una ficha, el header nombra la Organization y el
breadcrumb expone Campaign/Email/Revision. `Volver a GLOBAL` y `Hooklight`
vuelven a `#/global`. La selección de Organization es explícita, está dentro de
`Cambiar contexto`, incluye GLOBAL sin elegir la primera opción de Organization
y utiliza `POST /v1/auth/organization` tras resolver el destino autorizado.

`Mostrar pruebas`/`Mostrar archivadas` viven en `Filtros de visualización`.
Cambiar esos filtros reinicia la paginación/lista y no concede ni cambia token,
membresía, clasificación o contexto. La página del directorio del selector y la
paginación keyset de recursos tienen controles propios.

## Identidades, rutas y regreso

| Recurso | Ruta estable del Operator |
|---|---|
| GLOBAL | `#/global` |
| Organization | `#/organizations/{id}` |
| Campaign | `#/campaigns/{id}` |
| Email B04 | `#/emails/{id}` |
| Revision B05 | `#/revisions/{id}` |
| Solicitud | `#/intakes/{id}` |

`?tab=overview/content/drafts/schedule/monitoring/live` conserva la misma
identidad con una sección del recurso. No se ponen tokens, destinatarios o HTML
en URL. El destino explícito OIDC se conserva sólo en sessionStorage y se
restaura después de eliminar code/state del callback.

Los aliases `#/organizations/A/campaigns/C[/emails/E[/revisions/R]]` conservan
los padres esperados para el resolver B12. Un padre contradictorio no se
corrige silenciosamente: falla con 404. Después de resolver correctamente se
normaliza el alias con replaceState a la ruta directa del recurso. Los enlaces
antiguos `?organization=A` y `?organization=A&campaign=C`, incluidos Partner →
Operator, llegan al mismo resolver. El segundo conserva ambos padres.

Cada carga usa GET del detalle B12 autorizado. Admin obtiene un token GLOBAL
real antes de resolver y luego adopta el propietario acreditado usando el
intercambio existente. Otros roles resuelven únicamente con scope Organization. Si abren otra Organization explícita, primero validan ese cambio por el endpoint de membresía, sin pedir GLOBAL.
Los nombres y padres de los breadcrumbs se recuperan de los detalles canónicos
Organization/Campaign/Email, sin inferir pertenencia desde strings de URL.
Email conserva su ID B04; draft o última Revision nunca reemplazan su identidad.

Los enlaces de sidebar, catálogo, búsqueda mínima, activity, pending, alertas,
Organization, Campaign y breadcrumbs usan el mismo constructor. Las alertas
tienen un enlace explícito `Ver campaña`; no obligan a descubrir el nombre
subrayado. Cada alias válido termina en la misma URL directa. La búsqueda B12
es un formulario por nombre, sin un buscador global enriquecido B14.

Hashchange reconstruye cada destino; Back/Forward usan el historial del
navegador. Refresh no necesita una Campaign o un Email en memoria. Antes de
mostrar contenido se revalida autorización y propietario en backend. Un recurso
inexistente/ajeno o padre incorrecto comparte mensaje genérico, sin enumeración.

## Shell y capacidades

El sidebar agrupa Hooklight, Organization, Campaign, Administración y LOCAL/DEV.
Sólo ofrece secciones existentes: catálogos, actividad/pendientes internos,
resumen/alta B03 existente, correos/revisiones canónicos, Agenda, monitoreo/PDF,
revisión de contenido compatible, Solicitudes, Academy, Protección/Guard y
auditoría. No fabrica pantallas de Participantes/Usuarios/Configuración futuras.
Centro LOCAL y Live Test quedan en LOCAL/DEV. El acceso a un Live Test mantiene
su Campaign y usa sólo listado/preview GET; navegar no prepara, genera o envía.

campaign_manager/approver conservan lectura propia y sus acciones reales de
gestión/aprobación. analyst sólo tiene Organization/Campaign/resultados; no se
ofrecen Email, revisiones, actividad, pendientes, gestión o GLOBAL. Member y
roles Partner no obtienen acceso nuevo al Operator. Ocultar acciones no cambia
los permisos: cada API sigue verificando rol/contexto/estado/hash.

Predominan nombres humanos B03/B04. Sólo un registro legacy sin nombre humano
disponible usa un fallback explícito, sin renombrar DB. El selector no agrupa por
classification ni agrega badges obligatorios. Classification y archivado siguen
en B02, con sus filtros e historial. Los IDs manuales de contenido/resultados
quedan en soporte avanzado; la navegación ordinaria los precarga desde la ficha.

## Invalidación y concurrencia

Cada request captura token y epoch. Un cambio de destino/cuenta/contexto:

- cancela fetches en vuelo con AbortController;
- rechaza JSON tardío aun si la cancelación llegó después de la respuesta;
- verifica epoch/token antes de tratar un 401 o pintar contenido;
- reinicia los controllers B03/B07/B09 y sus selecciones;
- limpia drafts, métricas, recipients visibles, listas, activity/pending, workbook
  conflicts, preview de Live Test, confirmaciones, archivos/import preview y modales;
- conserva sólo el token vigente en sessionStorage, sin persistir una Organization
  privilegiada en localStorage.

Cada navegación tiene además generation propia. Un intercambio atrasado no
instala su token ni sus datos. El estado de carga anuncia verificación y borra
el recurso anterior. Una sesión realmente vencida vuelve al login con mensaje;
el 401 de un request anterior no cierra la sesión del nuevo contexto.

## Mobile, estados y accesibilidad

390×844 tiene navegación desplegable con scroll propio, cierre por botón/Escape,
foco inicial en su primer enlace y ciclo de Tab/Shift+Tab dentro del menú. Al
cerrarlo con Escape vuelve el foco al botón; al navegar pasa al título. Header,
breadcrumbs y nombres largos envuelven texto sin overflow horizontal global.
Filtros y selector se despliegan cuando se necesitan.

Links reales para destinos, botones para acciones, labels, aria-current,
aria-expanded/controls, aria-busy y reduced motion. Loading, vacío, búsqueda sin
texto, error de recurso y contexto en cambio tienen salida comprensible y
reintento. No se muestra el UUID ni el detalle técnico de errores como título.

## Evidencia, límites y aceptación manual

Ver `outputs/b13` y el apéndice IMPLEMENTACIÓN B13 de AUDITORIA_FINAL.md:
448 tests Python, 8 tests Node y recorridos de navegador a 1440 y 390×844;
86 comprobaciones PostgreSQL/API en DB descartable eliminada. QA visual del
shell completo con APIs/credenciales sintéticas aisladas; lecturas reales de los
recursos LOCAL y cambios de token probados separadamente por HTTP. Se inspeccionó
el arranque real del servicio y todas sus rutas estáticas. No se afirma una
prueba con una persona externa ni login contra un IdP real.

Aceptación para Martina: entrar al Operator → GLOBAL → Explorar organizaciones →
nombre de la Organization → nombre de Campaign → título del Email. Breadcrumbs
permiten volver a Campaign/Organization y `Volver a GLOBAL` regresa a Hooklight.
Refresh y Atrás/Adelante conservan identidad y contexto autorizado. `Mostrar
pruebas` permite incluir pruebas existentes, sin activarlas o reclasificarlas.

No hay migración ni nuevos recursos reales. Worker/WF9 permanecen deshabilitados;
no Mailgun/Groq reales, correo, túnel, webhooks externos, reset de guard o Live
Test nuevo. El índice Git permanece intacto. Las fichas finales B14/B15/B16,
administración de clasificación, altas de Organization y Centro LOCAL B18 siguen
en sus bloques. Siguiente exacto: **B14 — Inicio global y ficha de organización**.

Rollback lógico: restaurar sólo los assets anteriores del shell desde
`outputs/b13/runtime-backup-final-complete/app/static`; conservar las rutas
compatibles y el backend aditivo. La protección token_kind debe permanecer:
no restaurar auth.py íntegro y reintroducir promoción de tokens técnicos.
Los originales incluyen los cambios anteriores del checkout. No down migration,
restore DB, stage/reset, borrado de evidencia ni cambios de worker/mode/guard.
No se ejecutó rollback.
