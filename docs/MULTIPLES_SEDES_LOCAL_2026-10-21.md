# Múltiples sedes — implementación y pruebas LOCAL

Fecha: 2026-10-21. Alcance aprobado: implementación y prueba LOCAL. Revisión visual manual del intake pendiente de Martina. No se realizó commit, push ni despliegue remoto.

## Resultado

- Una organización conserva nombre, rubro y logo comunes. Sus sedes tienen nombre y País → Provincia → Departamento → Localidad.
- Personas y casillas compartidas referencian una sede de su propia organización. Con una sola sede se asigna automáticamente; con varias se exige elección.
- El domicilio del consentimiento permanece separado. No se usó como fuente de sedes, coordenadas ni dimensiones del mapa.
- Las casillas admiten entre 1 y 1000 personas estimadas. Su tamaño no multiplica destinatarios en las métricas.
- Los datos desconocidos conservan NULL y se presentan como «Sin informar». Una sede sin coordenadas figura en «Sedes sin ubicar».

## Migración y datos anteriores

Migración: `project/sql/schema/060_create_organization_sites.sql`.

SHA-256 instalado: `431ce319e9495c3f75e374b2eef783a4513528441b935543b2a5ddd2601006d4`. No modificar este archivo instalado: cualquier corrección posterior requiere una migración nueva.

La migración es transaccional e idempotente. Crea una sede predeterminada por organización y asigna los destinatarios anteriores. Recupera departamento únicamente cuando existe una única ubicación empresarial inequívoca en una solicitud aprobada. No deduce localidades ni extrae ubicaciones del domicilio personal o de eventos.

Se crearon las organizaciones aprobadas explícitamente, sin inventar rubros ni ubicación:

| Participante histórico | Organización nueva |
| --- | --- |
| Participante Controlado | MVP Prueba |
| Equipo Hooklight | Hooklight |

Estado verificado por lectura tras aplicar LOCAL:

| Dato | Cantidad |
| --- | ---: |
| Organizaciones | 19 |
| Sedes predeterminadas | 19 |
| Destinatarios | 16 |
| Casillas compartidas, incluidas en los 16 | 5 |
| Destinatarios sin sede | 0 |
| Sedes con centroide de departamento de referencia | 6 |
| Sedes sin coordenadas | 13 |

Todas las localidades históricas permanecen desconocidas. Las organizaciones anteriores con datos incompletos se pueden conservar y renovar; una sede nueva requiere los cuatro niveles.

Controles de integridad: FK compuesta organización/sede, no trasladar una sede a otra organización, una sede predeterminada y al menos una sede por organización. El borrado de una organización vacía sigue permitido; una sede referenciada por un destinatario no se borra accidentalmente.

Los UUID de sede incluidos en una solicitud firmada se resuelven mediante alias privados cuando corresponde reutilizar una sede existente. No se reescribe el cuerpo firmado. Se mantienen la idempotencia, los hashes de contratos anteriores y las capacidades de renovación emitidas antes de esta migración cuando su fuente empresarial sigue intacta.

## Archivos afectados

Rutas relativas a la raíz del repositorio:

| Área | Archivos |
| --- | --- |
| Esquema, restricciones, RLS, disparadores, snapshots y catálogo geográfico | `project/sql/schema/060_create_organization_sites.sql` |
| Modelo y lectura autorizada de sedes | `project/hooklight-ai/api/app/organization_sites.py`, `organization_sites_api.py`, `models.py`, `main.py` |
| Ingreso y admisión institucional | `institutional_requests.py`, `intake_drafts.py`, `authorization_renewals.py` |
| Alta manual y comprobantes | `campaign_creation.py`, `pdf_documents.py`, `static/operator-workspace.js` |
| Generación y contratos congelados | `operator_repository.py`, `campaign_generator.py`, `campaign_recipients.py`, `campaign_revisions.py`, `domain_contracts.py` |
| Intake y renovación | `static/intake.html`, `intake.js`, `intake-sites.js`, `intake.css`, `intake-renewal.js`, `renewal-diff.js` |
| Excel | `participant_import.py`, `static/plantilla_participantes_hooklight.xlsx` |
| Navegación al detalle de organización | `static/operator-navigation.js` |
| Grafana | `project/grafana/build_dashboard.py`, `queries/cohort.sql`, `dashboards/Hooklight-Dashboard.json`, `dashboards/hooklight-organization-single.json`, `dashboards/hooklight-organization-multi.json` |

Los archivos Python sin prefijo en la tabla están en `project/hooklight-ai/api/app/`. Los archivos estáticos sin prefijo adicional están en su carpeta `static/`.

No fue necesario editar `local_intake_repository.py` ni `intake_service.py`: la serialización del contrato y los disparadores incorporan sedes en sus caminos existentes. No se cambió el formulario de consentimiento.

El Excel conserva el resto de sus entradas OOXML originales; solo cambian las celdas A3 (instrucción) y G5 (Sede). El importador sigue aceptando la plantilla anterior. Con varias sedes, una fila debe identificar por nombre una sede declarada; no se inventan sedes a partir de ubicaciones libres.

## Snapshots y arrastre

Los contratos de destinatarios y las entregas nuevas conservan id, nombre y los cuatro niveles de la sede. Los artefactos de revisión reutilizan el destinatario congelado. Cambiar posteriormente la sede actual de una persona no mueve el historial de una entrega.

Los contratos históricos omiten las claves nuevas ausentes: no se invalidan hashes ni reintentos anteriores por agregar valores nulos. Los borradores v2 conservan sedes parciales y referencias; v1 continúa siendo legible. Recuperar un borrador no firma ni renueva consentimiento.

La migración incorpora el soporte de dimensiones en las funciones de retención solo si esas funciones ya existen. No instala ni activa el mantenimiento programado de 058. La compatibilidad se probó también instalando esas definiciones únicamente en una base descartable.

## Grafana

El operador consulta `/v1/operator/organizations/{id}/sites` con autoridad humana de administrador y lectura RLS para elegir el dashboard de sede única o de varias sedes. No se amplían permisos ni se reutilizan funciones privadas revocadas.

Con una sede se ocultan el selector Sede y «Resultados por sede». Con dos o más aparecen ambos. El mapa y la lista de sedes sin coordenadas están disponibles en ambos casos.

Los filtros País de la sede → Provincia → Departamento → Localidad y Sede se aplican a la población antes de calcular tasas. Las dimensiones históricas provienen de snapshots de entrega. País y navegador de eventos continúan siendo diagnósticos separados.

El mapa muestra sucursales asignadas, incluidas las que aún no tuvieron envíos:

- Tamaño: destinatarios actuales activos y con consentimiento asignados a la sede; una casilla cuenta como un destinatario.
- Color: destinatarios con clic / destinatarios con envío en el rango. Sin envío, N/D; no se inventa 0%.
- Punto: coincidencia de los cuatro niveles en el catálogo; si no hay coordenadas exactas de localidad, se admite el centroide aproximado documentado de su departamento. El tooltip identifica su precisión y fuente.
- Sin coincidencia verificable: lista «Sedes sin ubicar», sin punto.

`organization_site_geo` reutiliza el catálogo `mendoza_departments_geo` y las referencias de departamentos ya presentes en el repositorio. No sobrescribe coordenadas instaladas. Actualmente su cobertura es Mendoza; declarar otra ubicación no crea coordenadas automáticamente.

Limitación de Grafana 11.1 instalado: su ajuste automático de extensión ignora la capa nativa `VectorImage` de marcadores. La vista inicial se centra en la cobertura del catálogo actual (Mendoza), con desplazamiento y zoom disponibles. Esto solo configura la cámara; nunca asigna coordenadas a una sede. Ampliar el catálogo fuera de esta región requerirá revisar esa vista inicial o actualizar Grafana en una tarea autorizada.

El acceso desde el detalle conserva los controles de filtro visibles. Las pruebas visuales bloquearon todo tráfico externo: por eso las capturas de QA del mapa no incluyen teselas del mapa base. Los puntos, colores, tamaños y consultas se renderizan en Grafana real. Los dashboards temporales de QA se eliminaron al terminar.

## Verificación

1. **249 pruebas Python aprobadas**, incluidas 10 pruebas SQL reales de Grafana. Cubren contratos, renovaciones, snapshots, generación, ingreso institucional, borradores, perfil y mínimo 1.
2. `project/hooklight-ai/scripts/validate_organization_sites.py`: base descartable con rollback inducido de la migración completa; aplicación doble; asignación de personas/casillas; residencia intacta; integridad entre organizaciones; múltiples sedes; alias de solicitudes firmadas; disparador real de intake; alta manual y replay; lectura RLS; retención que conserva localidad/sede.
3. `project/hooklight-ai/scripts/validate_sites_backup.py`: restauración del backup real anterior en otra base descartable, comparación de todas las columnas anteriores en **85 tablas**, aplicación doble, compatibilidad de fuentes antiguas de renovación, métricas de las 19 sedes y snapshot histórico intacto tras un traslado de prueba. Ambas bases se eliminaron en `finally`.
4. `api/tests/intake_sites_ui.cjs --served`: intake realmente servido por `127.0.0.1:8010`, anchos 1440, 390 y 320. Elección explícita múltiple, asignación única, localidad, borrador v2, casilla de 1, eliminación protegida de sede asignada y ausencia de desborde. Solo GET LOCAL; no se envió ninguna solicitud.
5. `authorization_renewal_ui.cjs`: escritorio y móvil, decisiones explícitas, fechas y firma nuevas, diferencias y revisión del operador. También pasaron los controles existentes de usabilidad y recuperación privada de borrador.
6. `project/grafana/verify_sites_ui.cjs`: Grafana real con CTEs SELECT de datos ficticios; una y varias sedes; selector realmente visible/oculto; población filtrada por sede; dos puntos de 3 y 1 destinatarios con tasas 0% y 100%; lista sin coordenadas; cero errores SQL. No inserta registros de negocio.
7. Coincidencia SHA-256 de **9/9 recursos HTTP** con el checkout. API lista; lectura anónima de sedes rechazada con 401; lectura de administrador existente comprobada bajo RLS.
8. Índice Git intacto. De los 738 archivos preexistentes registrados al iniciar, cambiaron 28 archivos del alcance; no se eliminó ninguno. Las nuevas fuentes y pruebas permanecen sin stage.

Pruebas amplias ajenas al alcance que siguen fallando y no se presentan como aprobadas:

- `test_api.py::test_final_report_endpoint_returns_pdf_after_results_close`: Windows no dispone del motor/bibliotecas requeridos para ese PDF; responde 503. Sus fuentes y pruebas no se modificaron en esta tarea.
- `test_operator_api.py::test_operator_static_assets_are_available`: espera el identificador antiguo `header-navigation`, ausente antes de este trabajo. `operator.html` y esa prueba permanecen intactos.
- El harness general `operator_post_manual_ui.cjs` no completa su fixture antiguo: no simula `/v1/operator/campaign-directory`. Se ajustó su campo de localidad, pero no se atribuye una ejecución exitosa al harness completo.

## Evidencia y recuperación

Directorio de evidencia privado de esta sesión:

`C:/Users/marti/.codex/visualizations/2026/10/21/01a15f3c-2ef8-7b12-ba33-715cc67b0416/`

Contiene `sites-before-full.sql` (backup anterior, privado), `sites-schema-before.sql`, `sites-migration-result.json`, `served-assets-sites.json`, `repository-preservation-final.json`, `intake-sites-served/`, `grafana-sites-real/` y evidencias de regresión. No subir el backup al repositorio.

El rollback transaccional y la restauración del backup fueron comprobados antes de instalar LOCAL. No se ejecutó una migración inversa destructiva sobre la base de trabajo. Una recuperación posterior debe conservar primero cualquier alta nueva y coordinar la restauración del backup con la versión de aplicación correspondiente; no borrar sedes para intentar deshacer esta migración.

El modo existente sigue siendo `local_live_test`; no se cambió a otro. El worker efectivo de entregas y las notificaciones de autoridad continúan deshabilitados. No se envió correo, no se probó un proveedor externo ni se activaron workflows o mantenimiento.

## Revisión visual pendiente

Formulario real: `http://127.0.0.1:8010/intake/`.

Capturas reales del servicio, con datos ficticios no enviados: `intake-sites-served/real-intake-single-1440.png`, `real-intake-multi-1440.png`, `real-intake-recipient-1440.png`, `real-intake-mailbox-1440.png`, y variantes 390/320.

La implementación está disponible para revisión LOCAL. Las pruebas automatizadas no reemplazan la aceptación visual manual de Martina; no se considera fijado el diseño por haberlas aprobado.

## Corrección del fondo del mapa: OpenStreetMap estándar

La capa base de los dos dashboards de organización usa ahora el proveedor nativo `osm-standard` de Grafana, con nombre `OpenStreetMap` y configuración vacía. Reemplaza la capa `default` que resolvía a CARTO. El constructor `project/grafana/build_dashboard.py` conserva esta elección al regenerar los JSON.

Verificado sobre los dos dashboards provisionados reales de Grafana LOCAL con `project/grafana/verify_osm_ui.cjs`: mosaicos PNG de `tile.openstreetmap.org` con HTTP 200, cargados por OpenLayers, sin parámetros de API key ni solicitudes a CARTO. Esta prueba permite exclusivamente los mosaicos OSM externos y adjunta las credenciales de Grafana solo a localhost. No crea dashboards temporales ni modifica datos de negocio.

Capturas y resultado: `grafana-osm-real/osm-single.png`, `osm-multi.png` y `osm-results.json` dentro del directorio de evidencia de esta sesión. La comparación de JSON confirma que solo cambió `options.basemap` del panel 201 en ambos dashboards; consultas, filtros y marcadores permanecen idénticos. El dashboard general y el índice Git permanecen intactos.
