# Panel operador: incorporación de las pantallas aprobadas

Fecha: 21/10/2026. Inicio, Revisión, Actividad y Organizaciones fueron aprobadas por Martina a partir de la maqueta. Se incorporaron al mismo panel; desarrollo es el lugar de implementación y validación. No se desplegó al servidor remoto.

## Resultado

- **Organizaciones:** Aprobar / Requiere corrección / Rechazar persisten estado, operador, fecha, motivo y versión. El historial conserva cada decisión. Una organización corregida o rechazada sigue en Revisión hasta aprobarse. No se asignaron aprobaciones históricas automáticamente.
- **Revisión:** chips independientes Organizaciones / Campañas / Solicitudes. Se combinan por unión; sin selección se muestran todas. El desplegable global de estado fue retirado. La prioridad usa vencimiento real dentro de 72 horas, luego espera de al menos 3 días y al final sin apuro; desempata por antigüedad, categoría y nombre/identidad. Las fechas de cierre provienen del contrato o campaña, sin inventar vencimientos.
- **Inicio y sidebar:** utilizan la misma lectura canónica paginada y deduplicada que Revisión. Una fuente incompleta produce error y oculta el total; no se presenta como bandeja vacía. Inicio muestra organizaciones dentro de Por revisar.
- **Transporte:** el selector Escenario pertenece únicamente a la maqueta. No se agregó un selector de transporte al producto. `/health/ready` publica el transporte configurado, sanitizado. Mailpit: «Modo seguro · correos capturados»; servidor con Mailgun: «Envío real · Mailgun», discreto; desarrollo con Mailgun: advertencia roja. No se consulta un proveedor para determinarlo. Readiness 503 y transporte se interpretan por separado; un fallo de consulta muestra estado sin confirmar.
- **Sidebar:** se estira hasta el final del contenido en escritorio. Conserva el comportamiento responsive existente.
- **Actividad:** seis grupos de acciones, con fallback para eventos nuevos, sin eliminar hechos del historial. Mantiene organización, fechas, paginación y timestamps exactos. Se retiró de esta pantalla el control global Filtros de organizaciones.
- **Organizaciones y sedes:** nombre + País + Provincia + Departamento + Localidad se combinan en SQL. Todos los lugares elegidos deben coincidir en al menos una misma sede. No se filtra solamente la página visible ni se multiplican organizaciones por sus sedes. Orden por `organizations.employee_count_estimate` ascendente/descendente, con NULL al final dentro de los grupos de ciclo de vida que ya existían. Se conservaron selección, acciones de archivo/papelera/restauración, filtros de columna y paginación.
- El tipo de organización dejó de mostrarse en el directorio, selector y formulario de revisión. La clasificación continúa interna para compatibilidad; no se convierte en una aprobación ni se modifica al decidir.

## Paleta clara

Se aplicaron los valores solicitados: contenido `#ccd4e0`, sidebar `#b7c2d1`, header `#dce2ea`, paneles `#e6eaf1`, superficie secundaria `#d5dce6`, borde `#aeb9c9`, texto `#1b2432`/`#4c586a`, acento `#d9690a`, estados rojo/amarillo/azul/neutro y sombra `0 1px 2px rgba(20,30,50,.08)`.

Las 21 reglas de paleta oscura preexistentes se compararon con los archivos del contenedor anteriores a la sincronización y permanecen idénticas. El nuevo layout y los controles de revisión son compartidos por ambos temas.

## Persistencia y seguridad

Migración nueva: `project/sql/schema/061_create_organization_reviews.sql`. No se editaron 033 ni 060 instaladas.

SHA-256 normalizado: `a888244b7619107cffab7b921c688a3b282b31e2c6e2099af52342d1950f47b7`.

- Tablas `organization_reviews` y `organization_review_history`, con RLS y sin escritura directa para el rol runtime.
- Comando SQL con autoridad humana de administrador validada en la base, bloqueo de fila, versión esperada e inserción atómica de historial y auditoría.
- GET/POST `/v1/operator/organizations/{id}/review`. El GET incluye sector, empleados y sedes para revisar antes de decidir.
- Administradores con contexto de organización mantienen su autoridad administrativa; managers y tokens técnicos no pueden decidir. La revocación efectiva también se comprueba en SQL.
- El nuevo metadato no altera la clasificación, los contratos firmados, las autorizaciones de envío ni la lógica de ejecución. La inspección de dependencias conserva el tratamiento previo de los metadatos para no bloquear accidentalmente las acciones del directorio.

## Validación

- **136 pruebas Python aprobadas:** revisión, directorio, clasificación interna, sesión, lecturas canónicas y configuración runtime.
- **23 pruebas Node aprobadas:** navegación, prioridad, cobertura de todos los eventos por grupo y sesión.
- Integración PostgreSQL en base descartable: aplicación doble, creación de organizaciones, historial/actor/fecha persistidos, conflicto de versión, permisos y revocación, RLS, clasificación intacta, cola de organizaciones, coincidencia por sede, filtros combinados, NULL, orden y paginación.
- Interfaz real con API aislada y datos ficticios: 1440, 1024, 390 y 320 px, claro/oscuro, chips combinados y recuperación por URL, conteos, filtros de sedes, empleados, selección, decisiones simuladas, ausencia del selector de transporte, readiness 503 y fallo de página intermedia. Sin errores JavaScript, rutas inesperadas ni escrituras de negocio reales.
- Inspección de capturas: las cuatro pantallas aprobadas y la ficha de revisión. Se corrigieron superficies blancas heredadas y el esqueleto de carga que permanecía en la ficha de revisión.
- Migración aplicada en desarrollo tras backup, registrada con su hash. **19 organizaciones pendientes y 19 asuntos en la cola**, verificados mediante GET autenticados; historial real de decisiones permanece vacío. Las decisiones de las pruebas se hicieron exclusivamente sobre fixtures o base descartable.
- Los **11 archivos** del alcance se sincronizaron en la API de desarrollo. Los seis recursos HTTP afectados coinciden por SHA-256 con el checkout. Se reinició solo esa API y se comprobó que su entorno efectivo completo se conserva.

## Entorno y preservación

El transporte efectivo de desarrollo sigue siendo el anterior: `local_live_test` / Mailgun. Los workers de entregas y de notificaciones de autoridad permanecen deshabilitados. No se enviaron correos, no se probó un proveedor externo ni se activaron workflows.

No hubo commit, stage, push ni despliegue remoto. El índice Git se conservó. Los cambios de métricas presentes o incorporados concurrentemente por otra tarea se conservaron y no se atribuyen a este trabajo.

Evidencia privada y backup original anterior a 061:

`C:/Users/marti/.codex/visualizations/2026/10/21/01a160db-b99c-7fb1-b510-5a01b00061be/real-implementation/`

Incluye `operator-before-061.sql`, `runtime-files-before/`, `backend-ux.json`, `served-ux.json`, `runtime-read-only.json`, `ui/evidence.json` y capturas por tamaño/tema. No incorporar el backup al repositorio.

La publicación en el servidor requiere aplicar 061 antes de iniciar el código nuevo y desplegar juntos los recursos actualizados. La evidencia de desarrollo no se presenta como despliegue ni validación de producción.
