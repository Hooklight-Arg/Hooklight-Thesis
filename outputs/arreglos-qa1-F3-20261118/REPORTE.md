# F3 — Campañas de defensa: contenido y correo en el informe

18/11/2026, Argentina. **Candidato terminado y probado en QA propio. Sin push ni instalación o modificaciones de esta tarea en LOCAL.**

## Resultado

- Seed vigente del clon: `defense-seed-20261118-v2`.
- **25 correos distintos**, uno por campaña; **996 borradores vigentes** validados con el contexto autorizado y el validador actual.
- Las cuatro campañas sin borradores recibieron **112 borradores**: clínica, escuela, software y contable, todos conservados como `draft` y pendientes de revisión humana.
- Los **9 informes cerrados** proyectan un correo acreditado con señales. Se entregan tres informes completos.
- **25/25 comparaciones de métricas idénticas**. Se conservan las **672 entregas y 899 eventos**, sus IDs, estados, fechas y resultados; también organizaciones y participantes.
- Aplicación idempotente, rollback exacto a v1, rollback repetido y reaplicación comprobados.
- **Sin migración 101**. La actualización se realiza con un importador de datos reversible.

## Commit y archivos

Código y documentación: **`810eb93f1e0af3142cc9e13759a1e901a7e29990`** — `Se diversificó el contenido de defensa v2 con atribución y rollback verificable (F3)`.

Cinco archivos propios: `content_v2.py`, `upgrade_v2.py`, `verify_v2.py`, `test_defense_content_v2.py` y `docs/DEFENSE_SEED_V2.md`. El reporte, arnés y evidencia textual se guardan en un segundo commit de F3. Los PDF, capturas, base, binarios, dependencias y journals operativos permanecen locales e ignorados por Git.

El checkout inicial era `1cb749a`; el cierre de QA registró `bb0c9c2`, después de los commits concurrentes de F1/F2/F4. Se preservaron los cambios ajenos de Compose, Workflow 5L, interfaces y demás archivos. Los commits de F3 seleccionan rutas explícitas con `git commit --only`.

## Casos del QA #1

| ID de resultados.csv | Corrección y resultado |
|---|---|
| `D04-KNOWN-SEED-VALIDATOR` | Los 996 borradores vigentes pasan HTML seguro y `_validate_content(..., enforce_context=True)` con el catálogo y la autorización reales del clon. |
| `D05-CORREO-REPETIDO` | Se sustituyó el HTML genérico compartido por 25 pretextos, asuntos y cuerpos distintos, con cuatro identidades funcionales y cuatro plantillas vigentes. |
| `D05-SENT-EVIDENCE` | Se agregó la cadena de revisión, selección, agenda, artefacto, payload y unidad terminal que exige el proyector. Los 9 informes cerrados devuelven un correo con señales. |
| `D05-REPORT-*` — 9 cerrados | Se conserva la disponibilidad del informe y sus cifras; ahora incorpora el correo acreditado. |

Campañas cerradas verificadas: `defensa-clinica-baseline`, `defensa-clinica-mejora`, `defensa-contable-previa`, `defensa-cooperativa-previa`, `defensa-escuela-previa`, `defensa-fintech-previa`, `defensa-logistica-previa`, `defensa-retail-rebotes` y `defensa-software-previa`. Sus IDs de caso llevan el prefijo `D05-REPORT-`.

## Contenido y validación

Se utilizó el generador OFFLINE actual (`generate_researched_content`), composición editorial mediante `EducationalEmail`/`render_email`, y los validadores actuales de contenido, contexto y HTML seguro. La base de investigación es `generic_educational`: no se atribuyen casos reales documentados ni revisiones humanas reales.

Los pretextos siguen los procesos de cada rubro: turnos/admisión, conciliaciones/pagos, portal docente/planificación, repositorios, facturación de servicios, tareas fiscales, compras/proveedores y documentación de entregas. El remitente técnico es `no-reply@mg.hooklight.org`; los enlaces usan los marcadores controlados del producto y se resuelven por entrega. La evidencia de correo neutraliza el píxel y usa un enlace local de muestra diferente por campaña.

Las dos mediciones de la clínica conservan **dificultad media** y un pretexto comparable de acceso. Los cuatro borradores tienen dificultad baja, con un aviso no solicitado explícito; las cuatro campañas en curso tienen dificultad alta y contexto operativo específico. **Ocho filas de campaña cambian únicamente `difficulty`**; las otras 17 conservan íntegra su fila. No se modifican métricas para justificar la dificultad.

El validador vigente examina también etiquetas/CSS y detecta `<meta>` y `max-width` como las marcas Meta y Max. Se omiten esas dos decoraciones opcionales del HTML generado y se declara la normalización en la metadata. El validador permanece igual; las pruebas incluyen ambas marcas en el catálogo conocido.

Las barreras operativas impiden generar sobre campañas cerradas, como corresponde. El importador histórico toma sus datos autorizados mediante el mismo adaptador tipado de solicitudes y ejecuta los validadores de contenido; conserva los estados. Las cuatro revisiones v1 inmutables permanecen como historia; la revisión nueva y los borradores vigentes son los que se evalúan como v2.

## Preservación y atribución

Se comparan las filas completas de organizaciones, participantes y eventos; las campañas completas salvo `difficulty`; y las entregas completas salvo el puntero nuevo `execution_unit_id`. Además se comparan los totales y tasas del servicio de métricas, sus bases, reacción temporal, segmentos e índices del informe final. En las campañas abiertas, el instante de observación generado por la consulta se separa de los números; las fechas originales siguen dentro del control de integridad.

Las 17 campañas con entregas reciben una revisión y selección sintéticas, agenda e intención para cada entrega existente. Las **457 unidades** agregadas son terminales (`sent`/`failed`), con payload/hash y notas sintéticas; las entregas `planned` no reciben una unidad ejecutable. La configuración lleva un marcador sintético incompatible con el despacho normal. El cierre verifica hashes de agendas y payloads, ausencia de unidades ejecutables y ausencia de notificaciones de envío pendientes.

Los triggers de admisión histórica se envuelven dentro de la transacción con permisos temporales para una fila exacta por sentencia. Antes del commit se restauran y verifican sus definiciones originales, junto con FKs, CHECKs, triggers y RLS. No queda una capacidad de importación en el esquema público. El rollback restaura las filas originales y elimina únicamente las filas añadidas, respetando sus dependencias.

Los journals de reversión quedan ignorados en esta carpeta y sus SHA-256 se registran en la auditoría. El rollback exige checksum y coincidencia exacta del snapshot v2, para rechazar cambios posteriores.

## Métricas antes y después

La [tabla completa de 25 campañas](metricas-antes-despues.csv) tiene valores antes/después, no solo hashes. También se conservan los JSON completos [antes](metricas-antes.json) y [después](metricas-despues.json).

| Campaña | Aceptados antes → después | Clicks únicos | Tasa de click | Mediana, segundos | Índice |
|---|---:|---:|---:|---:|---:|
| Clínica baseline | 60 → 60 | 28 → 28 | 46,67% → 46,67% | 2370 → 2370 | 56 → 56 |
| Clínica mejora | 60 → 60 | 5 → 5 | 8,33% → 8,33% | 3660 → 3660 | 37 → 37 |
| Retail rebotes | 56 → 56 | 14 → 14 | 25% → 25% | 2400 → 2400 | 40 → 40 |

## Evidencia visual

- [Galería de los 25 correos y los tres informes](index.html). Cada correo tiene PDF, captura, asunto, remitente, dificultad y estado conservado.
- [Informe clínica baseline](informes/defensa-clinica-baseline.pdf): correo y señales en la página física 5.
- [Informe clínica mejora](informes/defensa-clinica-mejora.pdf): página física 6.
- [Informe retail rebotes](informes/defensa-retail-rebotes.pdf): página física 6.
- [Inspección de 28 PDF y 55 páginas](inspeccion-pdf.json), [contacto de 25 correos](revision-pdf/correos-contacto-1.png) y [contactos de informes](revision-pdf/informes-contacto-1.png).

Se inspeccionaron las páginas renderizadas con Poppler, incluidos los correos y las señales destacadas de los tres informes, sin recortes o superposiciones de ese contenido. La extracción confirma texto, asunto acreditado, sección del correo y datos personales omitidos.

**Límite del entorno:** los PDF de evidencia usan Chromium sobre el HTML real del producto y datos reales del clon; no acreditan una ejecución del motor WeasyPrint de la API. La paginación puede diferir: Chromium dejó una página con el bloque de continuidad aislado en el baseline. No se modificó la plantilla del producto para disimularlo.

## Huellas v1 → v2 e instalación futura

[huellas-v1-v2.json](huellas-v1-v2.json) conserva la huella de la fila de campaña y la de su alcance completo antes/después, con los campos cambiados. Las huellas completas varían por contenido y atribución; la fila de campaña cambia solo en las ocho dificultades indicadas.

**Desde la instalación conjunta debe usarse** [huellas-contenido-v2.json](huellas-contenido-v2.json) con:

```text
python project/hooklight-ai/scripts/defense_seed/verify_v2.py --check outputs/arreglos-qa1-F3-20261118/huellas-contenido-v2.json
```

El verificador es de solo lectura. Incluye fechas/estados originales, contenido, destinatarios y atribución; excluye timestamps administrativos nuevos y HMAC de transporte, que dependen del entorno. También se entrega [huellas-campanas-v2.txt](huellas-campanas-v2.txt) para la comprobación de filas.

La marca actual se consulta por el último recibo con `resource_type='defense_seed'` y `resource_id='defense-seed-20261118-v2'`, cuyo `details.state` debe ser `applied`. El recibo v1 permanece como historia. La instalación de este candidato es otro pedido y requiere el OK explícito y los respaldos de AGENTS.md.

## Pruebas y reproducción

| Control | Resultado |
|---|---|
| Pruebas nuevas de contenido, diversidad, dificultad y destinos | 27 aprobadas |
| Regresiones existentes del proyector/informe | 8 aprobadas |
| Artefactos persistidos contra hashes y validación vigente | 996 aprobados |
| Informes cerrados con correo y señales | 9/9 |
| Comparación numérica de métricas | 25/25 idénticas |
| Aplicación repetida | `already_applied`, snapshot idéntico |
| Rollback | `rolled_back`, snapshot v1 exacto |
| Rollback repetido | `already_v1` |
| Reaplicación | `applied`; controles repetidos aprobados |
| Verificador de huellas v2 | PASS, 25 campañas |

[idempotencia-rollback.json](idempotencia-rollback.json), [evidencia.json](evidencia.json), [cierre-qa.json](cierre-qa.json), [fuentes-qa.json](fuentes-qa.json), `tests-finales.log` y `tests-proyector-validado.log` conservan los resultados y fuentes.

El arnés de impresión inicialmente buscaba una etiqueta interna del DTO. Se corrigió para exigir el encabezado visible **«El correo que recibieron y sus señales»** y el asunto acreditado del correo. La aserción anterior no describía la plantilla del producto; la nueva comprueba la sección visible y su contenido.

Reproducción con el servidor descartable preparado: `ejecutar_nativo.ps1 before`, `exercise`, `tests`; `resume` permite continuar la verificación a partir del recibo de una aplicación ya completada, conservando las comprobaciones de idempotencia y rollback. `renderizar.cjs` bloquea solicitudes HTTP y `inspeccionar.py` revisa/rasteriza los PDF.

## Entorno y sobrantes

Docker devolvió 500/502 y no completó el arranque de los servicios F3. Se cancelaron únicamente los clientes pendientes de esta tarea. El QA se completó con PostgreSQL **15.20 nativo**, aislado en `127.0.0.1:25483`, base `hooklight_f3`, directorio `base-nativa`, sin registrar un servicio Windows. Binarios obtenidos de la [distribución oficial enlazada por PostgreSQL/EDB](https://productsdl.enterprisedb.com/download-postgresql-binaries).

Restauración con `pg_restore --exit-on-error --no-owner`, conservando ACL y creando roles técnicos sin LOGIN ni BYPASSRLS. Respaldo utilizado: `backup/hooklight-app-antes-mudanza-datos-locales-20261117-234445.dump`, producido por PostgreSQL 15.17; **2114 entradas** verificadas con `pg_restore --list`. SHA-256: `26246406177819095c90d5e4924d7703147efd475674b73047e8e6ee06273305`.

El PostgreSQL nativo F3 quedó **apagado correctamente** al terminar; su base y evidencia se conservaron. Los posibles sobrantes del intento Docker están identificados como `hooklight-prueba-f3-contenido-base`, `hooklight-prueba-f3-contenido-cerebro` y los volúmenes `hooklight-pruebas_f3-contenido-datos`/`hooklight-pruebas_f3-contenido-socket`. No se eliminaron imágenes, respaldos o recursos de otros cambios. No se creó una imagen candidate nueva ni se tocó el auxilio.

La evidencia fue producida en el clon; no representa instalación, correos reales enviados ni validación del runtime de LOCAL.
