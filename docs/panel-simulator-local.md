# Panel interno de Simulator en LOCAL

Este procedimiento opera únicamente contra `hooklight_app` local. No publica, no activa workflows, no usa Mailgun y no entrega correos a Internet.

## 1. Levantar toda la aplicación con doble clic

En la raíz del repositorio, hacer doble clic en:

```text
INICIAR_HOOKLIGHT_LOCAL.cmd
```

El iniciador abre Docker Desktop si hace falta; levanta PostgreSQL, Mailpit, PGAdmin, Grafana, n8n, la landing y la API; aplica las migraciones; y abre el Centro de inicio en el navegador. Si la API ya está lista, la reutiliza sin reconstruirla. En la primera ejecución también solicita el correo y la contraseña para crear la organización interna y el primer `platform_admin`.

El Centro de inicio queda disponible en [http://127.0.0.1:8010/local/](http://127.0.0.1:8010/local/) y ofrece accesos al sitio público, Simulator, Intake, Grafana, Mailpit, n8n y PGAdmin. Iniciar n8n no cambia el estado de activación de sus workflows. Cloudflare y Mailgun no forman parte del inicio LOCAL.

Si las contraseñas no coinciden o no cumplen la longitud requerida, permite reintentarlas sin cerrar la ventana.

### Alternativa desde PowerShell

Desde la raíz del repositorio:

```powershell
.\despliegue\local\levantar-local.ps1
```

El comando:

- inicia únicamente PostgreSQL, Mailpit y la API de Hooklight necesarios para este flujo;
- crea `hooklight_app` si todavía no existe;
- aplica en orden todas las migraciones de `aplicacion/sql/schema`;
- genera una clave de firma aleatoria en `secrets/hooklight_auth_signing_secret` si falta (la carpeta está ignorada por Git);
- construye la imagen, inicia la API y espera que `/health/ready` quede listo.

## 2. Crear el primer administrador

Usar un correo real. La contraseña se pide de forma interactiva, no aparece en el comando, no se imprime y no se guarda en archivos:

```powershell
.\despliegue\local\crear-admin-local.ps1 -Email "tu-correo-real@dominio.com"
```

El bootstrap crea de forma repetible la organización interna `Hooklight`, el usuario LOCAL y su membresía `platform_admin`. PostgreSQL recibe únicamente un hash scrypt con sal aleatoria, nunca la contraseña.

Para cambiar la contraseña del mismo administrador:

```powershell
.\despliegue\local\crear-admin-local.ps1 -Email "tu-correo-real@dominio.com" -ResetPassword
```

## 3. Ingresar

Abrir [http://127.0.0.1:8010/operator/](http://127.0.0.1:8010/operator/) e ingresar el correo y la contraseña configurados.

La sesión usa un token corto guardado sólo en `sessionStorage`, por lo que se elimina al cerrar la pestaña. El selector de organización mantiene todas las consultas bajo una única organización y RLS.

## 4. Envío automático seguro en LOCAL

Cuando una campaña fue autorizada por una persona y llega la hora programada, la API reclama una entrega pendiente por vez y la envía automáticamente a Mailpit. El mensaje no sale a Internet.

El worker solo se inicia cuando coinciden estas tres condiciones:

- `HOOKLIGHT_ENVIRONMENT=local`;
- `HOOKLIGHT_EMAIL_TRANSPORT=mailpit`;
- `HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED=true`.

El intervalo se controla con `HOOKLIGHT_LOCAL_DELIVERY_POLL_SECONDS` y por defecto es de dos segundos. Si Mailpit rechaza el mensaje, la entrega queda registrada como fallida. Si Mailpit lo captura pero la base no puede confirmar el envío, la entrega queda reclamada para evitar un reenvío automático duplicado y permitir una revisión operativa.

Los workflows de n8n no necesitan activarse para este recorrido LOCAL.

## Token técnico LOCAL

Sólo para diagnóstico, se puede emitir un token de 60 a 900 segundos:

```powershell
.\despliegue\local\emitir-token-tecnico-local.ps1 -Email "tu-correo-real@dominio.com" -Seconds 300
```

Pegarlo en “Sesión técnica LOCAL”. El token lleva una marca técnica y la API lo rechaza si el entorno no es exactamente `local` o si `HOOKLIGHT_TECHNICAL_TOKEN_ENABLED` no está habilitado. No guardar el token en archivos.

## Detener sólo la API

```powershell
docker compose --env-file .env -f despliegue/compose.local.yml -f despliegue/compose.aplicacion.yml stop hooklight-ai
```

Mailpit es una captura local. Los workflows permanecen fuera de este procedimiento y no deben activarse para validar el panel.
