# Hooklight IA

Modulo de inteligencia defensiva para Hooklight.

## Capacidades

- Generacion de campanas simuladas por organizacion para cuentas individuales y casillas compartidas.
- Detector defensivo de correos sospechosos.
- Validacion etica de contenido generado por IA.
- Base para integracion con n8n, Gmail y Outlook.
- Formulario institucional para responsables autorizados.
- Catalogo de marcas con coincidencias, investigacion web y fallback local.
- Entrega automatica de campanas programadas hacia Mailpit exclusivamente en LOCAL.

## Ejecutar localmente

```powershell
cd project\hooklight-ai\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8010
```

## Proveedores IA

El generador puede funcionar de tres formas:

- `HOOKLIGHT_AI_PROVIDER=groq`
- `HOOKLIGHT_AI_PROVIDER=openai`
- `HOOKLIGHT_AI_PROVIDER=none`

Si no hay API key configurada, usa `offline_fallback` para demos tecnicas. El fallback no debe habilitarse en una campana productiva.

Variables sugeridas:

```env
HOOKLIGHT_AI_PROVIDER=groq
HOOKLIGHT_AI_MODEL=llama-3.3-70b-versatile
GROQ_API_KEY=
OPENAI_API_KEY=
HOOKLIGHT_SEARCH_PROVIDER=none
BRAVE_SEARCH_API_KEY=
HOOKLIGHT_INTAKE_WEBHOOK_URL=
HOOKLIGHT_INTAKE_WEBHOOK_SECRET=
HOOKLIGHT_EXTENSION_IDS=
HOOKLIGHT_OIDC_ISSUER=
HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT=
HOOKLIGHT_OIDC_TOKEN_ENDPOINT=
HOOKLIGHT_OIDC_USERINFO_ENDPOINT=
HOOKLIGHT_OIDC_CLIENT_ID=
HOOKLIGHT_OIDC_CLIENT_SECRET=
HOOKLIGHT_AUTH_SIGNING_SECRET=
HOOKLIGHT_DATABASE_URL=
HOOKLIGHT_EMAIL_TRANSPORT=mailpit
HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED=true
HOOKLIGHT_LOCAL_DELIVERY_POLL_SECONDS=2
```

El worker local procesa una entrega vencida por vez y solo se habilita con entorno `local`, transporte `mailpit` y el interruptor explicito activo. Nunca usa Mailgun ni entrega correos a Internet.

## Endpoints

- `GET /health`
- `POST /campaigns/generate`
- `POST /campaigns/generate-from-row`
- `POST /campaigns/generate-variants-from-row`
- `POST /campaigns/generate-batch`
- `GET /v1/auth/config`
- `POST /v1/auth/exchange`
- `GET /v1/auth/me`
- `POST /v1/emails/analyze` (token corto y `analysis_enabled=true` obligatorios)
- `GET /intake`
- `POST /intake/submissions`
- `POST /brands/match`
- `POST /brands/enrich`

La investigacion web admite `HOOKLIGHT_SEARCH_PROVIDER=brave`. Si no hay proveedor o clave, el endpoint conserva `local_context` como `effective_context` y responde con estado `fallback`.

La extension defensiva no se distribuye durante una simulacion. Se habilita despues del cierre solamente si la organizacion contrata el servicio, para no advertir a los participantes ni alterar las metricas.
