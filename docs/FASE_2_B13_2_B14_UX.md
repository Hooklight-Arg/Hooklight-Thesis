# B13.2 / B14 — Correcciones posteriores a prueba manual

Fecha: 2026-10-06. Alcance LOCAL autorizado en la segunda devolución manual.
**ACEPTACIÓN UX = PENDIENTE DE PRUEBA MANUAL DE MARTINA.**

B13.1 se conserva y se corrige incrementalmente. La definición B14 de
AUDITORIA_FINAL.md, §B14 y adenda post-B02, atribuye a este bloque Inicio,
alta explícita de Organization y administración de organizaciones sin clasificar.
Se implementa ese alcance y las correcciones expresamente pedidas de Campaign,
Email y revisión. No se declara implementado el conjunto completo de B15/B16.

## Qué cambió

| Hallazgo manual | Resultado disponible |
|---|---|
| Buscar obligaba a cambiar de pantalla | Un componente compartido en Inicio/header/sidebar; debounce de 240 ms, resultados canónicos agrupados y selección directa. Enter/Ver todos abre resultados completos. |
| Cards grandes y repetitivas | Filas verticales, superficie completa como enlace, foco/hover/tap. Organizaciones: **Pulsa una organización para abrirla**. Campaña global muestra organización; dentro de organización no la repite. |
| Correos repetían su organización | Nombre, estado y conteo real B05: 0 versiones / 1 versión / N versiones. En campaña no repiten padres. |
| Sidebar plana | Organización → campaña → correo, chevron separado del enlace, 12 elementos por página/nivel, cargas sólo al expandir y Ver más. Árbol con altura limitada y scroll. |
| Volver repetía nombres largos | **← Volver**; destinos jerárquicos y breadcrumbs conservados. Misma simplificación textual en términos Intake y cinco páginas soluciones, sin cambiar sus URLs. |
| Inicio insuficiente | Resúmenes reales navegables, campañas activas/en preparación/con resultados cerrados, pendientes, solicitudes, atención, revisión por retomar y actividad. Acciones de creación arriba. |
| Altas ausentes o difíciles | Nombre humano obligatorio; organización explícita, campaña contextual B03, correo B04. Después se abre el recurso creado. |
| Nombres QA impedían evaluar la UX | Editar en la ficha de organización/campaña/correo. No se alteraron nombres reales durante esta tarea. |
| Email era una puerta a más pantallas | Contenido actual y B07 directamente en Email; Contenido/Destinatarios/Historial. Historial expandible, paginado, inspección en el mismo espacio. |
| Revision perdía contexto al revisar | Deep link abre exactamente su Email/Revision; revisión ligada al ID/hash original, sin reenviar a la bandeja general. |
| Revisión colectiva mezclaba tareas | Bandeja de una campaña, filtro real de pendientes y opción Ver todos; nombres/versiones/estado y enlace al correo preciso. Compatibilidad legacy separada. |
| Catálogo y soporte dominaban Review | Catálogo Excel en Administración, colapsado; handlers/IDs originales conservados. Soporte avanzado sigue secundario/colapsado. |
| Campaign parecía varias aplicaciones | Pestañas persistentes Correos / Revisar correos / Programación / Resultados e informe, consumiendo paneles existentes. |
| Organization debía ser operable | Campañas / Destinatarios / Solicitudes / Formación / Protección / Auditoría según permisos. Destinatarios por solicitud existente, detalle individual oculto por defecto. |

Los filtros de pruebas/archivadas continúan en un control secundario. No se
reinterpreta clasificación/procedencia por el nombre. LOCAL permanece separado
y exclusivo de platform_admin; Panel Operativo no incorpora gestión de Partner.
La campana conserva su espacio sin fingir notificaciones o leído/no leído.

## Contratos de alta y edición

| Acción | Contrato y condición real |
|---|---|
| Nueva organización | `POST /v1/operator/organizations`, alta humana de B03 completada para B14: nombre, sector opcional, clave idempotente. Sólo platform_admin humano. |
| Nueva campaña | **B03 existente** `POST /v1/operator/organizations/{id}/campaigns`; autorización institucional y período válidos siguen siendo obligatorios. Selector de organización sólo desde Inicio/listado global. No crea Organization. |
| Nuevo correo | **B04 existente** `POST /v1/operator/campaigns/{id}/emails`; nombre y contexto del correo. Crea identidad estable con cero versiones; no invoca generación. |
| Editar organización/campaña | PATCH acotado al nombre, RLS, padre exacto, rol, comprobación del permiso vigente en DB, comparación del nombre esperado, lock, auditoría y reintento idempotente. |
| Editar correo | **PATCH B04 existente**, ID/padre exactos, versión esperada y recibo idempotente. Se permite editar únicamente el nombre también en campañas históricas; no se habilita crear/generar allí. |
| Contenido, historial y decisiones | Lecturas **B05/B07 existentes**. POST de decisión B07 con Revision/hash/versión/clave idempotente exactos; aprobación individual conserva el diálogo de confirmación. |

No existía el comando manual de Organization previsto por la adenda B03/B14.
El plan B14 decía «DB: —» suponiendo ese comando disponible. Se añadió sólo su
soporte mínimo: **044_create_manual_organization_command.sql**, tabla privada
de recibos con FORCE RLS y función SECURITY DEFINER limitada a esa alta, con
search_path seguro, sin ejecución PUBLIC, validación de actor humano y autoridad
B12. Aplicación LOCAL aditiva, dos ejecuciones verificadas, cero backfill.
No se agregan políticas generales de escritura global ni permisos BYPASSRLS.

Una organización recién creada queda sin clasificación y **sin consentimiento,
membresías, campañas o participantes fabricados**. Por eso, si todavía no tiene
autorización institucional válida, Nueva campaña permite abrir el formulario y
explica por qué aún no puede enviarse. Conserva el control B03; no lo sustituye.
El flujo de formulario → solicitud → revisión → vincular/crear sigue separado.
La alta manual rechaza duplicados exactos normalizando espacios/case; no intenta
resolver variantes o alias como equivalencias institucionales automáticas. El
matching/catálogo/Excel/conflictos existente no fue sustituido.

Renombrar actualiza metadatos visibles y registra auditoría. Email incrementa su
versión de metadatos según B04. No reescribe versiones de contenido ni snapshots:
UUID, padres, clasificación/procedencia, hashes, decisiones, conjuntos de
destinatarios, selección, programación, entrega/eventos y métricas permanecen.
Se comprueba conflicto si otra persona cambió el nombre/versión. Los reintentos
conservan la misma operación, sin duplicar recursos.

## Datos reales para la aceptación de nombres

Estas identidades se consultaron con autoridad real en el servicio instalado.
«Seguro» significa que la operación de metadatos conserva evidencia y relaciones;
no significa atribuir estas pruebas a una empresa real ni cambiar su clasificación.
**No fueron renombradas por Codex. El cambio manual queda a Martina.**

| Recurso vigente | Nombre sugerido por la solicitud | Ruta manual |
|---|---|---|
| QA visual circuito 20260923 | Empresa Demo | `#/organizations/05c0e178-07d0-4a6a-a5f4-854ae60801c9` |
| Piloto Hooklight - QA visual circuito 20260923 | Campaña de Concientización | `#/campaigns/intake-01ab631e-a968-4331-bbc3-9cc12a1dcc66` |
| Actualizacion interna disponible para Operaciones de prueba | Revisión de acceso | `#/emails/d3c9117a-ff45-5d6d-ad59-e653f518ba2f` |

La campaña está completed/inactiva. Tiene **4 versiones, 1 entrega y 1 evento**;
el correo elegido tiene **1 versión**, versión de metadatos 1 y no registra
decisiones B07. No se trasladan ni regeneran esos objetos. La invariancia de
approvals existentes, selección usable y métricas se probó además en una base
descartable con decisiones/destinatarios/ejecución histórica presentes.
Si no aparece en el listado, activar «Incluir pruebas» y «Incluir archivadas»;
las rutas directas mantienen la autorización backend.

## Rutas y pasos para la prueba manual

Base instalada: **http://127.0.0.1:8010/operator/**. Actualizar la pestaña e ingresar
con una cuenta autorizada; assets versionados `20261006-b13-2`.

| Vista | Ruta desde la base |
|---|---|
| Inicio | `#/global` (alias conservado; la UI dice Inicio) |
| Organizaciones / campañas | `#/organizations` / `#/campaigns` |
| Solicitudes / pendientes / actividad | `#/intakes` / `#/pending` / `#/activity` |
| Resultados completos | `#/search?q=AXION` |
| Administración y catálogo | `#/administration` |
| LOCAL / Live Test | `#/local` / `#/live` |
| Destinatarios de Organization | Ruta de Organization + `?tab=recipients` |
| Revisión colectiva | Ruta de Campaign + `?tab=drafts` |
| Programación / resultados | Ruta de Campaign + `?tab=schedule` / `?tab=monitoring` |
| Historial / destinatarios Email | Ruta de Email + `?tab=history` / `?tab=recipients` |
| Revision exacta | `#/revisions/{id real obtenido del historial}`; vuelve a su Email |

1. Probar **desktop y 390×844**: Inicio, métricas clickeables y estados vacíos,
   ambos botones de alta visibles, escribir en Inicio/header/sidebar sin navegar
   primero a Buscar. Comparar resultados con igual cuenta/filtros. Probar Enter,
   Escape, selección y enlace Ver todos.
2. Expandir/cerrar organizaciones, una organización y una campaña. El nombre
   navega y el chevron expande. Ver más carga otra página, no todos los hijos.
   En mobile abrir ☰, navegar, cerrar con Escape/fondo y revisar scroll lateral.
3. Confirmar filas verticales, copy exacto, padres sin repeticiones, singular/plural
   de versiones, foco con teclado, tap y ausencia de overflow horizontal.
4. Abrir las tres fichas legacy de la tabla. Editar/Guardar cada nombre elegido.
   Reabrir árbol, breadcrumb, listado y búsqueda: todos muestran los nombres nuevos
   con las mismas URLs/IDs/padres. Contenido/historial y resultados conservan evidencia.
5. Abrir un Email: ver contenido actual directamente, asunto/remitente/preview,
   estado y acciones B07 autorizadas. Abrir historial e inspeccionar otra versión;
   entrar por su deep link mantiene esa versión y su Email. Una decisión es una
   acción explícita distinta del renombrado; no es necesaria para comprobar nombres.
6. Campaign → Revisar correos abre sólo su bandeja. Catálogo queda en Administración
   y soporte avanzado colapsado. Programación/resultados conservan la misma campaña.
7. Probar altas con nombres elegidos en una organización con autorización vigente.
   Correo recién creado muestra cero versiones; creación y generación siguen distintas.
   Nueva organización no confiere automáticamente consentimiento ni crea campaña.
8. Probar rol con alcance menor: resultados autorizados, sin LOCAL ni alta de
   organizaciones. Guard/Formación siguen en su organización y Partner separado.

## Pruebas y evidencia

| Capa | Resultado y límite |
|---|---|
| Python | **574 PASS**, 0 fallos/errores/skips; suite completa API/unitaria, auth y B01–B12. ReportLab mantiene el warning previo de ast.NameConstant. Evidencia `outputs/b13-2/python.xml`. |
| Node unitario | **19 PASS**, 0 fallos/skips; rutas/identidad/selector y regresiones Guard/Academy. `node.log`. |
| Navegador | **10 recorridos agrupados PASS**, assets reales con HTTP/datos **sintéticos** aislados; 1440×1000 y 390×844. Debounce/tres accesos, cargas lazy, renombrado reflejado en árbol/breadcrumb/búsqueda, altas, B05/B07 exactos, respuesta cruzada descartada, petición lenta y roles. No overflow en capturas ni errores JS/console inesperados o requests externos. |
| QA visual | **32 capturas**, inspección de Inicio, árbol, Email con contenido y mobile; contraste lateral corregido. `outputs/b13-2/frontend/`. No equivale a aceptación humana ni a writes reales. |
| PostgreSQL/API real | **94 checks agrupados PASS**, DB descartable eliminada. SQL/RLS/roles/JWT/HTTP reales, transiciones previas con transporte simulado sin proveedores. DDL dos veces, altas/renombres/idempotencia/conflictos, UUID/padres/snapshots/approvals/sets/selección/agenda/métricas invariantes; B05 counts, B07 identidad exacta, Home/filtros/totales. **63 tablas reales del servicio preservadas** durante ese arnés. `integration.log`. |
| Servicio instalado | Ready LOCAL; ocho assets HTTP iguales al source, resumen/filtros/búsquedas/ownership/preview B07 real de legacy. **61 tablas de dominio previas iguales por count/SHA-256** al baseline inicial; nueva tabla de recibos con **0 filas**. `runtime-result.json`, `runtime-baseline.json`, `migration-result.json`. |

El resumen real con filtros predeterminados verificado fue 6 organizaciones,
3 campañas/12 correos/12 versiones; 0 activas, 0 en preparación, 3 con resultados
cerrados. Son resultados de consulta bajo esos filtros, no cifras inventadas ni
equivalencia con todo el inventario histórico. Excluir `simulation_workbook_sync`
periódico del baseline evita tratar actividad preexistente del sincronizador como
mutación de dominio; ledger de migración registra únicamente la 044 autorizada.

El modo previo `local_live_test` y configuración previa de transporte se conservaron;
worker **efectivamente deshabilitado**, WF9 inactivo y guard sin cambios. No se
interpreta esa configuración como autorización de envío. Sólo se reinició el
servicio API LOCAL para cargar módulos corregidos; no hubo deployment externo.

Git index antes/después idéntico:
`64d3d502a09483cd5ad1c38fd32bbcca0fd021b60850e8c4c9c2c27e45cfd789`,
**95 archivos staged preservados**. Copias previas/evidencia en `outputs/b13-2/`;
evidencia B01–B13.1, DOCX, secretos, .env, pass-hook.txt, .codex/.agents intactos.
Project/web recibió sólo las cinco etiquetas de retorno pedidas en toda la app,
sin reemplazar páginas, enlaces, diseño, lógica comercial o desplegarlas.

**0 emails reales; 0 campañas activadas en el servicio real; 0 ejecución/activación
WF9; 0 guard consumido/reset; 0 proveedores/generación; 0 acciones externas;
0 commit/push.** Las regresiones de activación/ejecución previas ocurren sólo en
la DB descartable con transporte simulado, separadas de ese baseline real.

## Límites y cierre

No se implementan en esta entrega el editor/comparador completo B16, regeneración
UI nueva, administración de participantes/membresías, inventario global histórico
de solicitudes, notificaciones/recuperación de sesión ni nuevos comandos Live Test.
Los destinatarios Email son lectura B06; la administración Organization reutiliza
B02 con motivo y versión esperada, sin inferir clasificación. La bandeja global de
Solicitudes corresponde a pendientes Intake B12; el histórico sigue contextual.
OIDC externo y usabilidad con personas ajenas no fueron acreditados.

Rollback coordinado posible con `runtime-before` y `source-before`; conservar
DDL/recibos, altas futuras y evidencia, sin borrados ni reversión de datos.
No se ejecutó rollback. **Detener aquí. No avanzar automáticamente al siguiente
bloque. B13.2/B14 esperan exclusivamente la nueva aceptación manual de Martina.**
