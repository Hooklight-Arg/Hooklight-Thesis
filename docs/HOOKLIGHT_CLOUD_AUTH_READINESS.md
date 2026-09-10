# Hooklight: autenticacion y programador preparados para nube

## Estado implementado

- La API conserva `GET /health` para vida del proceso y agrega `GET /health/ready` para comprobar PostgreSQL, OIDC, HTTPS, allowlist de extension y secretos sin mostrar valores.
- El programador se publica en `POST /v1/campaigns/schedule/preview` y `POST /v1/campaigns/schedule/commit`.
- Ambos endpoints requieren un token Hooklight de rol `platform_admin`, `campaign_manager` o `approver`.
- La confirmacion solo acepta campanas aprobadas, cuatro borradores aprobados por participante y siempre guarda `is_active=false`.
- En produccion, el proceso falla cerrado cuando falta una configuracion requerida.
- Los secretos OIDC y de firma se montan como Docker secrets de solo lectura; no pertenecen al repositorio ni a la extension.

## Preparacion en el servidor

1. Crear el cliente OAuth/OIDC en el proveedor elegido. La configuracion actual esta preparada para Google OIDC.
2. Registrar como redirect URI de la extension `https://EXTENSION_ID.chromiumapp.org/oidc`.
3. Copiar `.env.production.example` a `.env.production` solo en el VPS y completar dominios, client ID, base PostgreSQL y allowlist de extensiones.
4. Ejecutar en el VPS:

   ```bash
   python3 project/hooklight-ai/scripts/generate_runtime_secrets.py /opt/hooklight/secrets
   ```

5. Reemplazar el contenido de `/opt/hooklight/secrets/hooklight_oidc_client_secret` por el client secret entregado por el proveedor, conservando permisos `600`.
6. Validar antes de publicar:

   ```bash
   docker compose --env-file .env.production -f docker-compose.production.yml config --quiet
   docker compose --env-file .env.production -f docker-compose.production.yml up -d --build hooklight-ai
   curl --fail https://api.hooklight.org/health/ready
   ```

El endpoint readiness solo devuelve nombres de controles y estados `ok` o `missing_or_invalid`; nunca devuelve secretos, client IDs, URLs privadas ni credenciales.

## Lo que no habilita esta preparacion

- No activa workflows n8n.
- No configura Mailgun ni envia correos.
- No concede acceso a una persona hasta crear su `app_user`, membresia organizacional y rol.
- No despliega automaticamente los cambios locales al VPS.
