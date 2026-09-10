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
.\project\hooklight-ai\start-local.ps1
```

El comando:

- inicia únicamente PostgreSQL, Mailpit y la API de Hooklight necesarios para este flujo;
- crea `hooklight_app` si todavía no existe;
- aplica en orden todas las migraciones de `project/sql/schema`;
- genera una clave de firma aleatoria en `secrets/hooklight_auth_signing_secret` si falta (la carpeta está ignorada por Git);
- construye la imagen, inicia la API y espera que `/health/ready` quede listo.

## 2. Crear el primer administrador

Usar un correo real. La contraseña se pide de forma interactiva, no aparece en el comando, no se imprime y no se guarda en archivos:

```powershell
.\project\hooklight-ai\bootstrap-local-admin.ps1 -Email "tu-correo-real@dominio.com"
```

El bootstrap crea de forma repetible la organización interna `Hooklight`, el usuario LOCAL y su membresía `platform_admin`. PostgreSQL recibe únicamente un hash scrypt con sal aleatoria, nunca la contraseña.

Para cambiar la contraseña del mismo administrador:

```powershell
.\project\hooklight-ai\bootstrap-local-admin.ps1 -Email "tu-correo-real@dominio.com" -ResetPassword
```

## 3. Ingresar

Abrir [http://127.0.0.1:8010/operator/](http://127.0.0.1:8010/operator/) e ingresar el correo y la contraseña configurados.

La sesión usa un token corto guardado sólo en `sessionStorage`, por lo que se elimina al cerrar la pestaña. El selector de organización mantiene todas las consultas bajo una única organización y RLS.

## Token técnico LOCAL

Sólo para diagnóstico, se puede emitir un token de 60 a 900 segundos:

```powershell
.\project\hooklight-ai\issue-local-technical-token.ps1 -Email "tu-correo-real@dominio.com" -Seconds 300
```

Pegarlo en “Sesión técnica LOCAL”. El token lleva una marca técnica y la API lo rechaza si el entorno no es exactamente `local` o si `HOOKLIGHT_TECHNICAL_TOKEN_ENABLED` no está habilitado. No guardar el token en archivos.

## Detener sólo la API

```powershell
docker compose -f docker-compose.yml -f docker-compose.hooklight-ai.yml stop hooklight-ai
```

Mailpit es una captura local. Los workflows permanecen fuera de este procedimiento y no deben activarse para validar el panel.
