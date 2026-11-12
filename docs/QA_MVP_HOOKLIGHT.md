# Validacion del MVP Hooklight

Fecha de inicio: 20/08/2026

Este documento registra solamente comprobaciones ejecutadas. Una funcionalidad preparada pero no ejecutada se mantiene como pendiente.

> **Nota de vigencia (actualizada 25/09/2026).** La matriz y las evidencias del 20 y 21/08/2026 son instantáneas históricas y se conservan como registro. **No describen el estado actual.** LOCAL quedó funcionalmente terminado; el despliegue integral al VPS es una etapa posterior. El estado final confirmado está en la sección **"Evidencia del 23/09/2026"** al pie de este documento, sincronizada documentalmente el 25/09 sin ejecutar nuevas pruebas. Ante cualquier discrepancia, prevalece esa última sección.

## Alcance seguro del piloto

- Usar exclusivamente cuentas propias o participantes expresamente autorizados.
- No solicitar ni almacenar contrasenas, codigos 2FA, datos bancarios, documentos reales ni informacion medica.
- Mantener aprobacion humana antes de todo envio.
- Mantener los workflows importados desactivados hasta completar credenciales y pruebas controladas.
- Usar reportes agregados por defecto y justificar todo acceso individual.

## Matriz de resultados histórica (20–21/08/2026)

| Componente | Prueba | Resultado | Evidencia |
|---|---|---|---|
| Repositorio | Secretos, entornos, caches y salidas generadas excluidos | OK | `.gitignore` |
| API | Compilacion Python | OK | `python -m compileall -q app` |
| API | Suite automatizada | OK | 20 pruebas aprobadas, incluidos autenticacion, CORS y contratos estructurales |
| Intake | HTML, CSS, JavaScript, PDF y Excel accesibles | OK | Tests FastAPI |
| Participantes | Lectura de plantilla Excel completada en memoria | OK | Test de importacion |
| Intake | Validacion de autorizacion institucional | OK | Test 422 sin autorizacion |
| Intake | Reenvio al webhook y comprobante PDF | OK simulado | Webhook reemplazado por doble de prueba |
| Campanas | Generacion individual y por lote | OK local | Fallback offline seguro |
| Campanas | Placeholders de tracking y aprobacion humana | OK | Tests de contrato |
| Detector IA | Correo con urgencia, credenciales, URL y adjunto riesgoso | OK | Resultado Critico |
| Aprobacion | Confirmacion de decision | OK simulada | Webhook reemplazado por doble de prueba |
| Workflows | JSON valido y `active=false` | OK | Test de contratos |
| PostgreSQL | Base separada `hooklight_app` | OK local | 16 tablas y 8 vistas |
| Docker | Hooklight IA accesible desde Windows | OK | `GET localhost:8010/health` |
| Docker | Hooklight IA accesible desde n8n | OK | `GET hooklight-ai:8010/health` |
| n8n | Credencial PostgreSQL para `hooklight_app` | OK local | `PostgreSQL Hooklight App Local` asociada a workflows 4/5 y tracking preparado |
| n8n | Workflows 4 y 5 importados desactivados | OK local/VPS | Workflow 4 persistente y Workflow 5 de envio listos en estado inactivo |
| Flujo MVP | Generacion, borrador y aprobacion | OK local | Campana sintetica persistida y aprobada; no se ejecuto envio |
| Mailgun | Envio a cuenta controlada | OK | Workflow 5 aceptado por Mailgun; borrador paso a `sent` |
| Tracking | Registro de `sent`, `open` y `click` | OK | Flujo local 1/1/1 y webhooks publicos QA 200 sobre `hooklight_app` |
| Grafana | Datasource y dashboard sobre `hooklight_app` | OK | Consulta local via Grafana devolvio `sent=1`, `open=1`, `click=1` |
| Produccion | Dominios publicos | OK | API health 200, API privada 403, n8n 200 y dashboard 302 a login |
| Produccion | Respaldo y despliegue | OK | Respaldo fechado, API recreada y workflows 2/3 activos; 4/5 desactivados |
| Gmail | Extension Chrome Manifest V3 sin localhost | OK codigo local | API `/v1`, OAuth/OIDC con PKCE, token corto y habilitacion posterior a la campana; configuracion real del proveedor pendiente |
| Multiempresa | RLS por organizacion | OK en base temporal | Dos organizaciones aisladas; lectura cruzada oculta e insercion cruzada rechazada |

## Respaldos previos

Antes de modificar el estado local de Docker se genero un respaldo de PostgreSQL y una exportacion de los seis workflows existentes. Los archivos se conservan bajo `tmp/backups/`, ruta ignorada por Git.

## Comandos de validacion local

```powershell
cd project\hooklight-ai\api
.\.venv\Scripts\python.exe -m pytest
```

```powershell
docker compose -f docker-compose.yml -f docker-compose.hooklight-ai.yml ps
curl.exe http://localhost:8010/health
```

## Criterio de cierre del MVP definido en agosto (histórico)

El MVP se considerara validado de punta a punta cuando una carga institucional controlada produzca borradores persistidos, una aprobacion explicita habilite el envio, Mailgun entregue un correo a una cuenta autorizada, los eventos queden registrados en `hooklight_app` y Grafana muestre las metricas correspondientes.

## Evidencia adicional del 21/08/2026

- `20 passed` en la suite de la API; permanece una advertencia externa de ReportLab para Python 3.14.
- Extension: cero coincidencias de `localhost` y `127.0.0.1`; manifiesto y tres archivos JavaScript validos.
- Endpoint productivo preparado en `POST /v1/emails/analyze`; sin token devuelve `401` y con `analysis_enabled=false` devuelve `403`.
- OAuth/OIDC: Authorization Code con PKCE, URI Chrome exacta, intercambio en backend y token Hooklight de cinco minutos.
- CORS limitado a identificadores exactos configurados; una extension desconocida es rechazada.
- Migraciones `001` a `015` ejecutadas desde cero en una base temporal; RLS mostro una sola organizacion y rechazo una insercion cruzada.
- La base y el rol temporales se eliminaron al finalizar la prueba.
- Imagen Docker `hooklight-ai:latest` construida y carga de rutas API comprobada sin reiniciar servicios.
- Ninguno de estos cambios fue desplegado al VPS ni publicado en GitHub.

## Evidencia del 20/08/2026

- `13 passed` en la suite de la API.
- API local: `GET /health` devolvio `200`.
- PostgreSQL local: 16 tablas, 8 vistas y base separada `hooklight_app`.
- Flujo previo al envio: generacion `offline_fallback`, aprobacion humana requerida, placeholders de tracking presentes y borrador persistido.
- Grafana local: datasource principal `Hooklight-Postgres` conectado a `hooklight_app`; dashboard HTTP `200`.
- Publico: `api.hooklight.org/health` `200`; ruta privada `403`; `n8n.hooklight.org` `200`; `dashboard.hooklight.org` `302` a login.
- Extension Gmail: `project/hooklight-ai/extensions/gmail/`, sin secretos ni acciones automaticas sobre mensajes.
- Envio controlado: Mailgun informo ejecucion exitosa; borrador y evento `sent` persistidos.
- Tracking local: webhooks `open` y `click` devolvieron 200 y Grafana consulto `sent=1`, `open=1`, `click=1`.
- Respaldo VPS: `/opt/hooklight/backups/20260821T024048Z`, con ambas bases, configuracion y checksums.
- Despliegue VPS: API/Grafana actualizados; workflows 2/3 activos sobre `hooklight_app`; workflows 4/5 desactivados.
- Tracking publico QA: endpoints `open` y `phishing-click` devolvieron 200 y persistieron un evento cada uno.

## Evidencia del 23/09/2026

Verificaciones ejecutadas en la etapa de auditoría y correcciones (rama `dev/despliegue-produccion-hooklight`), consolidadas documentalmente el 25/09/2026 según `AUDITORIA_FINAL.md` §8.4 y §8.7–§8.9 y la confirmación de la usuaria. No se tocó VPS/DNS/GitHub/`master`, no se hizo commit/push y no se realizó ningún nuevo envío real. La actualización documental no repitió tests, rebuild ni consultas al stack.

- **Suite de la API: `145 passed` (0 fallos)**, resultado final registrado tras agregar los 3 tests de rate limiting de endpoints públicos a los 142 previos. La ejecución se realizó con Python 3.10 y las dependencias de `requirements.txt`, sin base de datos; no se repitió para esta actualización documental.
- **Esquema real:** `project/sql/schema` contiene **29 migraciones (001–029)** y `project/sql/views` **9 vistas**. (Las cifras "16 tablas / 8 vistas" y "migraciones 001–015" de agosto quedaron desactualizadas por el avance de Simulator/Verify/Academy/Partner y los modos LOCAL/live-test.)
- **Rate limiting endurecido (`app/rate_limit.py`):** por defecto se ignora el encabezado `X-Forwarded-For` (falsificable) y se usa el par de socket directo; detrás de un reverse proxy en producción se activa con `HOOKLIGHT_TRUSTED_PROXY_HOPS=1`, tomando la entrada agregada por el proxy. El comportamiento LOCAL (loopback) no cambia. Se agregó `tests/test_rate_limit.py` (5 casos) que cubre el nuevo comportamiento. Pendiente para producción: respaldo del contador fuera de memoria de proceso si se corre multi-worker.
- **Rate limiting en endpoints públicos:** aplicado a `/intake/submissions`, `/intake/participants/parse` y `/brands/match`, con 3 tests incorporados al total de 145.
- **Campaña real `intake-d47f72f5-a289-4136-b6ed-1a60d6e96adf`:** confirmada **cerrada** (`completed` / `tracking_status=closed`) en Operator sobre Docker LOCAL real, con **1 entrega / 1 apertura / 1 clic / 0 rebotes**. Generación por `offline_fallback` (Groq respondió 404). El guard del único envío real permanece consumido e intacto, sin reenvío ni reinicio.
- **PDF final generado:** `output/local-completion-20260923/informe-final-campana-real.pdf` (5265 bytes), con evidencia de cierre en `cierre-real.json`. El `execution_mode=local_live_test` del informe corresponde al envío histórico de la campaña; el entorno retornó a `local_safe`.
- **Retorno/estado `local_safe` confirmado:** entorno LOCAL con Mailpit y sin URL pública de tracking, según los checks de readiness registrados.
- **Rebuild realizado:** la usuaria reconstruyó y recreó `hooklight-ai` en Docker Compose real; el rate limiting nuevo quedó activo.
- **Salud posterior al rebuild confirmada:** `GET /health/ready` devolvió **`status: ready`**, `environment: local`, `mode: local_safe` y todos los checks `ok`, incluido **`database_connectivity: ok`**. Esta comprobación contra Docker real es independiente de la suite sin base de datos.
- **Cierre funcional LOCAL completado:** no quedan pendientes el cierre de campaña, el PDF, el retorno a `local_safe`, el rebuild ni su validación. La limpieza opcional continúa sin ejecutar y no bloquea la funcionalidad; producción queda para una etapa separada.

### Cómo reproducir la suite

Con el `.venv` del proyecto en Windows:

```powershell
cd project\hooklight-ai\api
.\.venv\Scripts\python.exe -m pytest
```

La suite no requiere base de datos: `tests/conftest.py` fija variables de entorno de prueba y sustituye la resolución de membresía; las pruebas de "contrato" leen los archivos reales de `project/sql`, `project/workflows`, `scripts` y la extensión.
