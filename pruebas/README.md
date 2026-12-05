# Pruebas E2E de Hooklight

## Entorno autorizado actual: Docker

Todas las pruebas nuevas se ejecutan en `docker compose -p hooklight-pruebas`, con base, volumen y red propios. El camino reproducible para evaluadores es:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File pruebas/instalar-evaluador.ps1
```

Para personas sin terminal, el mismo kit se instala con doble clic en `INSTALAR_HOOKLIGHT.cmd` (asistente en `asistente-instalacion.ps1`).

La guía de acceso y pruebas está en [Guía de evaluadores](../docs/PRUEBAS_REALIZADAS.md). No se necesita una `.env` privada ni archivos de otra instalación: las migraciones 116, la configuración ficticia y el generador de cuentas están versionados. Los secretos y cuentas generados quedan en `outputs/`, fuera de Git. El correo de este kit solo llega a Mailpit.

La Pasada #1 se conserva en `outputs/qa/pasada-1-e2e`; las correcciones tienen carpetas separadas. **No usar `pasada-1` ni borrar su contenido**, que es la línea base de la Parte C. No usar `--remove-orphans`, `compose down` ni comandos `prune`.

## Referencia histórica del entorno nativo

Los comandos siguientes documentan el entorno anterior. No son el camino autorizado para iniciar pruebas nuevas en esta entrega.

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

Además: el venv de `aplicacion/servidor/api/.venv` con `requirements-dev.txt`, Node 20+ y Microsoft Edge.

```powershell
cd pruebas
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
