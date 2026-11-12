# Referencias documentadas para todo el catálogo · LOCAL

Implementado el 29/10/2026. La inscripción abarca el catálogo completo, con sus IDs persistentes. Las semillas curadas son bibliografía opcional; no delimitan las marcas admitidas. No se creó ninguna marca ni se aprobaron referencias.

## Contrato

- Migración aditiva `065_enroll_catalog_research.sql`: inscribe las marcas existentes y agrega un trigger que inscribe cada nueva marca. La inscripción no ejecuta envíos ni aprueba contenido.
- Todas las marcas usan `discover_candidates` y el mismo comando de investigación asistida, con autorización de marca/campaña vigente. Se aceptan únicamente publicaciones HTTPS de emisores admitidos; la recuperación valida también el dominio final. La lista de emisores no se amplía automáticamente por incorporar una marca.
- El descubrimiento registra URL, emisor, recuperación, huella, fecha publicada verificada o ausencia de fecha. No persiste el contenido recuperado, HTML ni logos. La extracción del caso sigue guardando paráfrasis, localizadores y huellas; exige revisión humana para generar un `documented_case`.
- El selector común consulta todas las referencias con aprobación vigente, sin el antiguo límite de 40 revisiones. Exige `human_reviewed`, caso concreto, canal correo y país compatible. Prioriza la fecha del ataque; si no consta, la publicación verificada. Fechas futuras y ausentes no acreditan recencia. La fecha de recuperación o revisión no convierte un caso antiguo en reciente. La afinidad por rubro/área/cargo sólo desempata fechas iguales.
- Una referencia elegida explícitamente conserva su ID/hash para reproducibilidad y registra `explicit_reference`. La selección automática registra `latest-approved-case-v1`, fecha y fundamento. El historial inmutable previo no se reescribe.
- Las marcas con origen internacional y alcance internacional/global admiten molde exterior. Filiales argentinas, alcance nacional, origen argentino/Mendoza o metadatos insuficientes exigen caso argentino. La decisión se deriva del catálogo y queda en la evidencia de generación; no depende de una lista de ocho nombres. Todo cuerpo sigue en es-AR/contexto AR.
- Sin referencia compatible aprobada: `generic_educational`. Se conservan controles de originalidad/similitud, revisión editorial, renderer propio, logos cacheados y perfiles visuales existentes. Este cambio no incorpora nuevos activos visuales.
- `GET /v1/operator/research/coverage`: lectura autenticada para roles internos de gestión/revisión. Contrato `hooklight.catalog-research.v1`. La cobertura se deriva del catálogo vigente, incluidas marcas sin fuentes.

## Cobertura relevada

114 marcas inscriptas, 114 con intento de descubrimiento. 8 marcas con 8 referencias pendientes, 0 aprobadas utilizables. Banco Nación y Netflix tienen publicaciones recuperadas candidatas; todavía no acreditan un caso concreto. Santander Argentina tiene una URL candidata no recuperable en este intento. Las otras 103 marcas no tienen una publicación recuperada en este relevamiento.

Los feeds tienen una ventana limitada de publicaciones; con el proveedor de búsqueda deshabilitado se utilizan feeds de emisores admitidos y bibliografía curada. No es una búsqueda exhaustiva de Internet ni una afirmación de que no existan casos para esas marcas. El operador puede aportar publicaciones admitidas mediante el comando existente de investigación de cada correo; incorporar una marca nueva no requiere modificar código ni semillas.

La cobertura navegable está en `outputs/catalog-research-20261029/index.html`, con filtro incremental por marca/estado, fuentes y huellas. `coverage.json` conserva los datos; no incluye textos de ataque. No hay controles de aprobación en esta muestra.

## Verificación

- 242 pruebas unitarias/de regresión aprobadas en los módulos de investigación, generación, contratos, revisión, destinatarios y selección.
- 24 verificaciones PostgreSQL en base descartable: incluyen inscripción por INSERT real, lectura con RLS, nueva marca genérica y caso más reciente frente a revisión más reciente. Las decisiones ficticias se limitaron a la base descartable, que fue eliminada.
- Playwright: 114 filas, filtro incremental, vista móvil sin desborde de página y cero solicitudes externas.
- Instalación selectiva de 11 archivos con verificación de las huellas del runtime anterior y respaldo. Se aplicó la migración con registro de SHA-256.
- Runtime `ready`, `local_safe`, Mailpit, worker deshabilitado y endpoint protegido por sesión.
- Referencias, decisiones humanas, revisiones de correo, revisiones editoriales, entregas, eventos y atribuciones históricas preservados por conteo + huella. Cero aprobaciones automáticas y cero envíos nuevos.

La aceptación humana de referencias y la revisión editorial de correos siguen pendientes y separadas.
