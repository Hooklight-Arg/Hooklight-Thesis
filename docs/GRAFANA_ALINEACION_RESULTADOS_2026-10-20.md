# Grafana y operador: alineación LOCAL de resultados

Implementación aprobada en el chat. Sin migraciones, reescritura de eventos,
reenvíos, cambios de modo, commit ni push.

## Fuentes y significado

- `project/grafana/queries/cohort.sql` selecciona entregas acreditadas dentro
  del rango y del período de resultados de cada campaña. Usa las mismas vistas
  de atribución del operador. Departamento y transporte filtran antes de contar.
- Apertura = unión de eventos open y click por entrega, luego deduplicación por
  destinatario/campaña. Clic se calcula por separado. Se exige
  `0 <= clics <= aperturas <= destinatarios con envío`.
- Individuales y casillas compartidas se separan. En Todas se suman
  participaciones por campaña, sin colapsar destinatarios entre campañas ni
  promediar porcentajes. Las unidades están indicadas en las descripciones.
- Cero denominador produce NULL -> N/D. El tope 100% es secundario; la columna
  Calidad y el panel de diagnóstico conservan señales de inconsistencia.
- El índice usa `api/app/report_queries/campaign_risk.sql`, consumido por el
  informe y por el generador de Grafana. Fórmula histórica del informe intacta:
  25 × aperturas/envíos + 55 × clics/envíos + dificultad 5/10/15, máximo 100.
  Solo individuales, toda la campaña, sin promediar índices. Las campañas sin
  muestra individual acreditada tienen N/D.

## Dashboard

Regenerar desde la raíz, después de editar las fuentes SQL o el generador:

```powershell
& project/hooklight-ai/api/.venv/Scripts/python.exe project/grafana/build_dashboard.py
```

El JSON generado sigue siendo el dashboard provisionado. Conserva UID
`dashboard`. Contiene historial completo, ranking del rango, comparación por
campaña/estado, embudo, evolución por fecha de envío, departamentos con
denominador, edades, índice, reacción y diagnóstico técnico separado.

Rango predeterminado: 90 días. Ver período completo toma la primera fecha real
del historial seleccionado mediante una variable oculta; evita ampliar a 1970.
Las campañas sin actividad permanecen en el inventario con calidad y N/D.

Filtros: organización, estado, modo, transporte, campaña con nombre humano y
departamento. País/navegador afectan solo diagnóstico. Índice y reacción se
rotulan Toda la campaña y explican sus filtros. Consentimiento y campañas en
curso se muestran como contexto administrativo con su alcance explícito.

Nota Grafana: el valor personalizado Todos no se escapa mediante `:sqlstring`;
`allValue` contiene el literal SQL `'__all'`. Los valores reales usan
`:sqlstring`. Esto se comprobó desde Chrome, además del datasource.

## API instalada

Se construyó con ambos Compose:

```powershell
docker compose -f docker-compose.yml -f docker-compose.hooklight-ai.yml build hooklight-ai
& project/hooklight-ai/api/.venv/Scripts/python.exe project/hooklight-ai/scripts/sync_api_report_local.py --apply
```

El helper preserva en memoria el entorno efectivo anterior y lo transmite por
stdin a Compose, sin guardar ni imprimir secretos. Es necesario porque el
Compose de disco resolvería un modo/transporte distinto del contenedor anterior.
Solo se recrea la API. Continúa `local_live_test`/Mailgun y el worker de entregas
permanece deshabilitado. Los avisos institucionales no se habilitaron.

El código, plantillas, consultas y recursos del informe instalado se verifican
por SHA-256. Se generó y revisó un PDF sintético mediante el renderizador nuevo.

## Verificación reproducible

```powershell
$env:HOOKLIGHT_GRAFANA_SQL_TESTS='1'
& project/hooklight-ai/api/.venv/Scripts/python.exe -m pytest project/hooklight-ai/api/tests/test_grafana_dashboard.py -q -p no:cacheprovider
& project/hooklight-ai/api/.venv/Scripts/python.exe project/hooklight-ai/scripts/verify_grafana_alignment.py
```

Los tests SQL usan VALUES/SELECT en conexión de solo lectura; no crean fixtures
persistentes. Verifican clic sin píxel, apertura sin clic, repetición de eventos,
distintas entregas/días, filtros de departamento/transporte, dos campañas con
los mismos destinatarios, N/D, tope con inconsistencia y fórmula del informe.

Evidencia: `outputs/grafana-alignment/verification.json`,
`runtime-report.json`, `ui-verification.json` y capturas en la misma carpeta.

- Cinco campañas terminadas presentes, separadas en dos poblaciones.
- Igualdad con métricas canónicas en las cinco terminadas y una en curso.
- Índice igual al lector del informe para cada campaña comprobada.
- Intervalo que producía 200%: ahora 100% en la población con envío y N/D en
  la población sin denominador.
- Huellas completas de campaigns, campaign_deliveries y events sin cambios.
- Once tests del dashboard y 101 tests del informe pasan. Los tests del informe
  corren en un contenedor efímero de la imagen nueva, con dependencias de prueba
  montadas en solo lectura y sin iniciar el servidor ni sus workers.

Los agregados globales cambian de forma prevista al separar casillas y
participaciones: ocho envíos acreditados, cuatro individuales y cuatro de
casillas compartidas; cuatro individuales con clic y tres casillas con clic.
El envío histórico sin entrega vinculada no se incorpora artificialmente a la
cohorte canónica y queda en diagnóstico/calidad.
