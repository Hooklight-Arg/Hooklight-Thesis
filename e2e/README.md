# Pruebas E2E de Hooklight

Recorren los flujos completos de usuario contra un Hooklight **real y nativo** (sin Docker):
navegador (Edge) + API FastAPI + PostgreSQL + Mailpit (+ Grafana y n8n si están disponibles).
No usan respuestas simuladas: cada paso pega en la API y la base de verdad, y los correos se leen de Mailpit.

## Regla de los resultados

- Un test **falla** cuando un flujo deja de funcionar (regresión).
- Lo que funciona pero no cumple lo esperado se registra como **hallazgo** con severidad
  (crítico, alto, medio, bajo) y queda en `hallazgos.json` y en el reporte HTML.

## Requisitos (una sola vez)

Todo va en `datos-locales/qa-nativo/` (ignorado por git):

| Carpeta | Contenido |
|---|---|
| `postgresql/` | PostgreSQL 15 portátil (binarios de EDB) |
| `mailpit/mailpit.exe` | Mailpit 1.31 |
| `weasyprint/` | DLL de WeasyPrint 70 para Windows (PDF) |
| `grafana/` (opcional) | Grafana 11.1.0 OSS para Windows |
| `n8n/` (opcional) | `npm install n8n` |

Además: el venv de `project/hooklight-ai/api/.venv` con `requirements-dev.txt`, Node 20+ y Microsoft Edge.

```powershell
cd e2e
npm install          # instala @playwright/test y @axe-core/playwright (no descarga navegadores: usa Edge)
```

## Correr

```powershell
# 1) Levantar el entorno (base nueva en cada arranque). -Producto apunta al Hooklight a probar.
powershell -ExecutionPolicy Bypass -File entorno/arrancar-qa-nativo.ps1 -Producto <raíz del repo o de un clon limpio>
# 2) Pruebas
$env:QA_PASADA = 'pasada-1'
npx playwright test                 # todo
npx playwright test --project=journeys
npx playwright test --project=barridos
# 3) Apagar
powershell -ExecutionPolicy Bypass -File entorno/detener-qa-nativo.ps1
```

Salidas en `outputs/qa/<pasada>/` (fuera de git): `reporte-html/`, `resultados/` (capturas, trazas, videos),
`casos.json`, `hallazgos.json` y `entorno-probado.json`. Las referencias visuales quedan en
`outputs/qa/referencias-visuales/`: la primera pasada las crea y las siguientes comparan contra ellas.

Para comparar dos pasadas: `node comparar-pasadas.js pasada-1 pasada-2`.

## Suite existente sin Docker

`entorno/suite_postgres.py` corre los tests de PostgreSQL de `api/tests` que se saltean sin base,
cada familia en su propio cluster portátil descartable con todas las migraciones.

## Puertos

API 8010 · sitio 8765 · PostgreSQL 25490 · SMTP 11025 · Mailpit 18025 · Grafana 13000 · n8n 15678.
Son los de LOCAL para la API y el sitio (el sitio los usa fijos), así que LOCAL tiene que estar apagado.
