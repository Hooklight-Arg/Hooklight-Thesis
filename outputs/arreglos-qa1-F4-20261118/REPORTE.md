# F4 — Suite automática y reproducción aislada

Fecha: 18/11/2026. Pedido: `_traspaso-claude-20261112/prompts/prompt_arreglos_QA1_codex.md`, F4.

## Resultado y alcance

**Pytest, SQL y Node: verde en el núcleo automático; quedan 18 excepciones abiertas de los casos de navegador del QA1.** El navegador se informa aparte: no se convierte un timeout o una pantalla histórica en PASS. Hay excepciones abiertas de arneses; esta entrega no certifica que todos los recorridos de interfaz estén verdes.

| Validación | Fuente de código | Resultado |
|---|---|---|
| Pytest completo de F4 | `8eec1ae` limpio | 1.519 PASS, 39 SKIP, 0 FAIL |
| Pytest completo, incluyendo F1 | `118adfd` limpio, incluye `dfec373` | 1.805 PASS, 39 SKIP, 0 FAIL |
| SQL optativo sobre copia restaurada | `118adfd` limpio | 28 PASS, 0 FAIL |
| Node unitario | `118adfd` limpio | 47 PASS, 0 FAIL |
| Navegador, APIs sintéticas/offline | 26 archivos; repeticiones de los modificados | 8 PASS, 17 FAIL y 1 TIMEOUT (26 archivos) |

Las 39 omisiones de la pasada unitaria son los controles optativos de PostgreSQL: los de informes/reacción se activan por separado en la suite SQL y los de Grafana/métricas con etiqueta LOCAL quedan omitidos. No se ejecutó ningún test contra LOCAL. Motivos individuales en `excepciones-automaticas.json` y JUnit.

La evidencia definitiva está en `cierre-resultados/`. La pasada anterior de `head-resultados/` es el control del commit F4 antes de F1. La suite final se ejecutó sobre un `git archive` limpio: no tomó los archivos de producto de F2/F3 todavía sin commit. No se atribuyen fallos a cambios ajenos que no integran ese HEAD.

Los cambios posteriores de `5d8f2c2` y `434983f` afectan solo arneses de navegador y su helper; se repitieron los modificados. El cierre del runner agrega PID, estado de timeout, manejo de error de arranque y terminación de su propio subárbol en Windows; se validó su sintaxis con node --check. Python, SQL, producto JS y los `.test.cjs` tienen el mismo contenido validado en `118adfd`; el diff está registrado por nombre.

## Commits

- **`8eec1ae`**: 50 archivos propios; fixture/contratos Python y Node, planificador, resaltado de acciones y herramientas QA.
- **`118adfd`**: cinco arneses propios; contrato de categorías, paginación, formulario, entrada explícita a herramientas y rol del enlace de recupero.
- **`5d8f2c2`**: tres arneses y helper propios; tema desde el menú de cuenta y los cinco subtipos actuales.
- **`434983f`**: tres fixtures propios; entrada directa a herramientas, encabezado del producto más subtítulo de Consultas y paleta clara vigente.
- `dfec373` es **F1**, no un commit de F4. Quedó incluido en el HEAD de la última pasada completa.

No hay push, instalación, migraciones nuevas de F4 ni cambios en el auxilio. Se agregaron archivos con manifiesto explícito, nunca `git add -A`. `archivos-propios.json` conserva el manifiesto inicial; los ajustes posteriores nombran únicamente archivos propios de esa misma lista; el commit de cierre agrega el reporte y el manejo de procesos del runner.

## Decisiones sobre los bugs reales

**Frecuencia semanal — D13-PY-3f4cda602549a9.** El planificador tenía aristas hacia cada semana limitadas únicamente por `weekly_max`. Una solución 3–3–0 era un flujo máximo válido y luego producía una advertencia evitable. Ahora primero asigna la capacidad mínima semanal factible y después habilita el resto hasta el máximo. Los caminos residuales conservan la posibilidad de reasignar días para marcas restringidas. No cambia pesos, feriados, autorizaciones, tope diario ni volumen. Se mantienen las advertencias cuando faltan correos o días. Se agregaron cuatro semillas de regresión, un caso con historia/marcas restringidas y un caso de mínimo imposible; la aserción original 2–2–2 sigue intacta.

**Muestra insuficiente — D13-PY-66367fcc4ab459, D13-PY-3d494f7c84315e, D13-PY-2dcaa3b28a62b8.** El error estaba en el test: `reaction_context` ya rechaza n=0,1,4 aun si el status dice available. La plantilla muestra una explicación sin mediana ni porcentaje. Se exige esa explicación y se prohíben cifras dentro de esa sección. En el PDF se admite la mayúscula generada por CSS. El 60% de clic de la campaña sigue visible: es una métrica independiente y no debe desaparecer por una muestra insuficiente de tiempos. No se modificó el producto para estos casos.

**Duplicados históricos — D13-PY-52bc61a25ad329.** El test compara la lista exacta de nombres completos de los dos archivos históricos bajo cada prefijo 063/066/069. No se renombró ni reaplicó ninguna migración. Un duplicado nuevo, incluso un tercer archivo bajo uno de esos tres prefijos, falla.

**Node — D13-NODE-4bdc053ccac561.** Tras actualizar las etiquetas históricas, persistía un bug real de resaltado: el parser no reconocía las acciones de antigua Papelera/baja anterior ni «Campaña eliminada». Se agregó ese vocabulario al parser. Se conserva la aserción de resaltado para todas las acciones y se refuerza la de los eventos históricos. Los otros tres casos Node eran expectativas anteriores de etiqueta/icono o de clasificación técnica; se actualizaron sin perder identidad, conteo ni no duplicación.

## Fixtures y expectativas, uno por uno

[DETALLE-CASOS.md](DETALLE-CASOS.md) contiene **los 100 casos originales individualmente**, con su ID de `resultados.csv`, qué cambió, por qué, estado y evidencia. [casos-qa1.csv](casos-qa1.csv) es la versión tabular. Un caso pendiente no se cuenta como cerrado por haber modificado su archivo.

Cambios comunes, conservando las comprobaciones de negocio:

- `participants_informed=True` en el fixture común del Paso A; permanecen los rechazos explícitos de ausencia/False y las aserciones de duplicados, dominios, sedes y fechas.
- Proyección de los campos reales de `Membership`; no se pasa `partner_delegation` al constructor. El token personal `member` sin organización sigue sin autoridad global.
- Dobles de identidad que implementan el cursor y las funciones vigentes, y auditoría de entrada al cliente comprobada con la membresía exacta.
- Configuración canónica del transporte, incluyendo transporte inválido, Mailgun y producción. El antiguo endpoint Plus devuelve 409 para admin y 403 para Partner; se exige que no ejecute la escritura retirada.
- Navegación actual, selección de un único correo visible y permisos exactos de Guard 0.4.3. Los controles de privacidad y autorización permanecen.
- `pypdf==6.1.1` en `requirements-dev.txt`; las pruebas PDF ya no se omiten por esa dependencia. El SQL de Grafana exige el JOIN por organización/campaña y columnas métricas directas, sin COALESCE en la proyección final. Los COALESCE de nombres y límites del CTE no equivalen a reemplazar métricas nulas por cero.

## Navegador: cambios y límites

Los 26 archivos se ejecutan mediante `run_ui.cjs`. Se sirven los assets reales del checkout, se abortan las fuentes externas y cada arnés conserva sus respuestas API sintéticas. Esto corrige el JSON entregado accidentalmente como JS y el rechazo de assets nuevos. Se actualizaron consentimiento, botón submit preciso, página inicial explícita de herramientas, resumen de productos, categorías, paginación 15–15–3 y preferencia de tema desde Cuenta.

**82 de los 100 casos originales quedaron aprobados; 18 siguen abiertos**, todos de navegador. La revisión comprende los 22 archivos de interfaz fallidos del QA1. No se presenta la suite de navegador como verde.

| ID QA1 | Arnés | Estado | Clasificación final |
|---|---|---|---|
| D13-UI-authorization_renewal_ui | `authorization_renewal_ui.cjs` | TIMEOUT | dependencia del entorno (abierta) |
| D13-UI-campaign_automation_ui | `campaign_automation_ui.cjs` | FAIL | dependencia del entorno (abierta) |
| D13-UI-campaign_creation_ui | `campaign_creation_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-campaign_directory_ui | `campaign_directory_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-local_authorized_tests_ui | `local_authorized_tests_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-manifest_execution_ui | `manifest_execution_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-manifest_schedule_ui | `manifest_schedule_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-operator_approved_ux_ui | `operator_approved_ux_ui.cjs` | FAIL | dependencia del entorno (abierta) |
| D13-UI-operator_consistency_ui | `operator_consistency_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-operator_pending_ui | `operator_pending_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-organization_directory_ui | `organization_directory_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-organization_logos_ui | `organization_logos_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-requests_directory_ui | `requests_directory_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-request_notifications_ui | `request_notifications_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-revision_review_ui | `revision_review_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-operator_post_manual_ui | `operator_post_manual_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-operator_ux_ui | `operator_ux_ui.cjs` | FAIL | test desactualizado (abierta) |
| D13-UI-catalog_research_ui | `catalog_research_ui.cjs` | FAIL | dependencia del entorno (abierta) |

Los arneses de las pantallas retiradas conservan sus aserciones y su salida fallida; no se usan `skip`, `xfail`, aserciones más laxas ni errores de consola filtrados para conseguir verde. Por ejemplo, `campaign_creation_ui.cjs` apunta al alta antigua, mientras que `campaign_create_dialog_ui.cjs` comprueba el diálogo actual, permisos, consentimiento, respuesta perdida e idempotencia. Esa cobertura actual no se cuenta como una segunda aprobación del arnés antiguo.

`campaign_automation_ui.cjs` necesita su fixture de integración generado; `catalog_research_ui.cjs` necesita el reporte offline de catálogo. La ausencia de esos archivos en el archivo limpio de Git se clasifica como dependencia del entorno. Un timeout de otro arnés no prueba por sí solo un bug del flujo real. Cada excepción queda abierta con el error concreto en el detalle, sin certificación de equivalencia donde no se comprobó.

## QA aislado y reproducción

El primer intento de Compose creó solo recursos F4 dentro de `hooklight-pruebas`; quedó esperando en creación/arranque. Se cancelaron únicamente los clientes CLI propios, sin reiniciar Docker Desktop ni intervenir servicios ajenos. La imagen nueva no se da por construida. La configuración versionada usa `network_mode: none`, sin puertos y con datos/socket exclusivos. El build se prepara con un contexto mínimo para no recorrer caches ajenas.

La ejecución efectiva usó un venv y un PostgreSQL portable exclusivos bajo este directorio, únicamente en **127.0.0.1:25484**, base **hooklight_suite_f4**. Se restauró `backup/hooklight-app-antes-mudanza-datos-locales-20261117-234445.dump`, después de verificar `pg_restore --list`. Hash en `respaldo-sha256.json`; restauración sin errores en `restauracion.log`. La copia conserva `defense-seed-20261106-v1` y **25 campañas**, comprobado por SQL de solo lectura en `seed-copia.txt`. No se ejecutaron seeds.

Los binarios PostgreSQL 15.20 provinieron del archivo portable de [EDB enlazado por PostgreSQL](https://www.postgresql.org/download/windows/). Las DLL de WeasyPrint 70.0 provinieron de su [release oficial](https://github.com/Kozea/WeasyPrint/releases/tag/v70.0); se cargan antes de psycopg para evitar colisiones nativas en Windows, mediante la configuración de DLL [documentada por el proyecto](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html). No se instaló un servicio Windows ni se cambió el PATH global. Hashes en `runtimes-sha256.json`, dependencias exactas en `dependencias-qa.txt`.

La receta completa, comandos unitarios/SQL/Node, selección de navegador y prerequisitos de cada arnés están en [scripts/qa_suite/README.md](../../project/hooklight-ai/scripts/qa_suite/README.md). `run.py` borra las variables `HOOKLIGHT_*` heredadas y limita explícitamente el destino SQL. Los temporales son nuevos por pasada y viven bajo evidencia, evitando la ACL del antiguo `pytest-of-marti`.

## LOCAL y recursos al cierre

`local-antes.txt` y `local-despues.txt` coinciden: IDs, imágenes y StartedAt de `hooklight-ai`, `hooklight-web` y `postgres`. No se tocaron sus montajes, datos, migraciones ni transporte. No se abrieron los archivos de credenciales prohibidos ni se usaron las cuentas demo: las pruebas de navegador usan identidades sintéticas interceptadas.

No hubo limpieza Docker ni borrado de imágenes, contenedores, volúmenes o respaldos. Quedan los artefactos de QA, las copias limpias, los runtimes descargados y el venv bajo este directorio. Los recursos Compose creados pertenecen solo a F4: `hooklight-prueba-suite-f4-base`, `hooklight-pruebas_suite-f4-datos` y `hooklight-pruebas_suite-f4-socket`. La base portable fue apagada tras verificar nuevamente el seed y las 25 campañas (`postgres-apagado.txt`, `seed-copia-despues.txt`). El intento de detener la base Compose no pudo arrancar docker.exe: Windows informó que el archivo de paginación era demasiado pequeño. Se frenó ese intento y no se volvió a intervenir Docker; su estado de cierre queda sin confirmar. No se reinició Docker Desktop ni se terminaron procesos ajenos.

Los logs y capturas son evidencia de pruebas sintéticas; no son una instalación ni validación de entrega de correo real.
