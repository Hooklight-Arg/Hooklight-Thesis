# Evidencia de entrega MVP Hooklight

Fecha: 20/08/2026

## Validado

- API Hooklight IA local saludable.
- 13 pruebas automatizadas aprobadas.
- Generacion segura de campana con fallback local.
- Borrador persistido en `hooklight_app` con aprobacion humana obligatoria.
- Workflows 4 y 5 importados y desactivados.
- Tracking configurado para `n8n.hooklight.org` y datasource Grafana para `hooklight_app`.
- Dashboard local disponible por HTTP 200.
- Dominios publicos disponibles: API 200, n8n 200 y dashboard con redireccion 302 al login.
- Rutas privadas de la API publica protegidas con HTTP 403.
- Prototipo Chrome Manifest V3 para analizar el correo abierto en Gmail mediante accion explicita.
- Envio controlado aceptado por Mailgun; estado del borrador `sent` y evento `sent=1`.
- Flujo local consultado mediante Grafana: `sent=1`, `open=1`, `click=1`.
- Respaldo VPS: `/opt/hooklight/backups/20260821T024048Z` con checksums.
- Workflows productivos 2/3 activos contra `hooklight_app`; 4/5 importados y desactivados.
- Tracking publico QA: `open=200`, `phishing-click=200`, ambos eventos persistidos en producción.

## Pendiente manual no bloqueante

- Confirmar visualmente la llegada del correo en la bandeja controlada.
- Cargar la carpeta de la extension desde `chrome://extensions` para la demostracion.

## Limites del piloto

- Sin credenciales reales, adjuntos peligrosos ni captura de datos sensibles.
- Workflows de envio desactivados salvo durante la prueba autorizada.
- Sin cambios ni publicaciones en GitHub.
