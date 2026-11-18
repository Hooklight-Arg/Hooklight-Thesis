# Suite F4 aislada

Desde la raíz del repositorio. No usa `.env`, cuentas demo ni servicios de LOCAL.
`run.py` borra las variables `HOOKLIGHT_*` heredadas antes de iniciar pytest.
SQL solo admite el socket privado del Compose F4 o la base portable F4 en
`127.0.0.1:25484/hooklight_suite_f4`. Los temporales se crean bajo la evidencia.

## Python y SQL con Docker Compose

```powershell
& project/hooklight-ai/scripts/qa_suite/prepare.ps1
$env:COMPOSE_IGNORE_ORPHANS='true'
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml build suite-f4-cerebro
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml up -d suite-f4-base
```

La base tiene volumen y socket exclusivos, `network_mode: none` y ningún puerto
publicado. Restaurar un dump verificado de LOCAL **solo en suite-f4-base**:

```powershell
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml exec -T suite-f4-base pg_restore --list /respaldo/<respaldo>.dump
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml exec -T suite-f4-base psql -U suite_f4 -d hooklight_suite_f4 -v ON_ERROR_STOP=1 -c "CREATE ROLE hooklight_rls_runtime NOLOGIN; CREATE ROLE hooklight_research_runtime NOLOGIN; CREATE ROLE hooklight_system_data_reader NOLOGIN;"
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml exec -T suite-f4-base pg_restore -U suite_f4 -d hooklight_suite_f4 --no-owner --no-privileges --exit-on-error /respaldo/<respaldo>.dump
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml run --rm --no-deps suite-f4-cerebro
docker compose -p hooklight-pruebas -f project/hooklight-ai/scripts/qa_suite/compose.yml run --rm --no-deps suite-f4-cerebro python /repo/project/hooklight-ai/scripts/qa_suite/run.py --integration
```

La creación de roles es para una base nueva; una segunda ejecución debe usar la
base ya restaurada. No ejecutar este procedimiento contra `postgres`.

## Alternativa Windows sin Docker

Crear un venv exclusivo, instalar `api/requirements-dev.txt` y disponer de las
DLL de WeasyPrint 70.0. `WEASYPRINT_DLL_DIRECTORIES` apunta al directorio con sus
DLL. El runner las carga antes de psycopg para evitar colisiones de bibliotecas.
No modifica el PATH global ni instala servicios de Windows.

```powershell
<venv>/Scripts/python.exe project/hooklight-ai/scripts/qa_suite/run.py
$env:F4_DATABASE_URL='postgresql://suite_f4@127.0.0.1:25484/hooklight_suite_f4'
<venv>/Scripts/python.exe project/hooklight-ai/scripts/qa_suite/run.py --integration
```

La alternativa SQL requiere un cluster PostgreSQL exclusivo, iniciado únicamente
en ese puerto, y la misma restauración verificada. El reporte F4 documenta los
binarios, dump, versiones y comandos empleados en esta pasada.

## Node y navegador

```powershell
node --test project/hooklight-ai/api/tests/*.test.cjs
node project/hooklight-ai/scripts/qa_suite/run_ui.cjs
# Repetir casos concretos:
node project/hooklight-ai/scripts/qa_suite/run_ui.cjs outputs/repeticion-f4 operator_login_ui intake_sites_ui
```

El navegador requiere Playwright resoluble por Node (`NODE_PATH` si corresponde)
y Edge instalado. Para Chromium portable, definir `HOOKLIGHT_QA_BROWSER` con la
ruta absoluta del ejecutable. No se descargan navegadores automáticamente.

Los 26 arneses seleccionados usan respuestas sintéticas o documentos offline.
El runner registra el PID y el vencimiento de cada arnés. En Windows, al vencer
el plazo termina solo ese proceso y sus descendientes, para no dejar Chromium
huérfano. Un fallo al iniciar el proceso también queda registrado como error.
`support/offline_assets.cjs` sirve los JS/CSS/HTML reales del checkout y aborta
las fuentes externas; cada escenario conserva sus propios fixtures API y
aserciones. No son una certificación del flujo real por API ni de correo real.

`campaign_automation_ui.cjs` necesita `integration/ui-fixture.json`, generado por
`scripts/validate_campaign_automation.py` en otra ejecución aislada. Copiar ese
fixture al directorio de salida de ese arnés. `catalog_research_ui.cjs` necesita
`outputs/catalog-research-20261029/{coverage.json,index.html}` del generador del
catálogo. Si faltan, se registra dependencia del entorno, nunca PASS ni skip
silencioso. Los arneses históricos que aún apuntan a pantallas retiradas se
ejecutan y sus fallos se conservan en el reporte; no se borran aserciones.
