# Registro y acceso público de Hooklight

La migración [105](../project/sql/schema/105_self_service_accounts.sql) agrega el registro personal. Las cuentas nuevas reciben el plan `free` al completar el alta. Las identidades de Operativo, Partner y las integraciones OIDC existentes conservan sus rutas.

## Configuración

Aplicá la migración antes de habilitar el registro. El sitio público tiene que servir el frontend y reenviar `/v1/*` al API de Hooklight. El callback OAuth puede usar el dominio del API. Configurá los dos orígenes por separado, sin rutas ni barra final. En LOCAL se admiten orígenes HTTP en loopback.

| Parámetro | Valor esperado |
| --- | --- |
| `HOOKLIGHT_ACCOUNT_WEB_ORIGIN` | Origen del sitio público, por ejemplo `https://hooklight.org`. |
| `HOOKLIGHT_ACCOUNT_CALLBACK_ORIGIN` | Origen HTTPS que recibe callbacks, por ejemplo `https://api.hooklight.org`. |
| `HOOKLIGHT_ACCOUNT_GOOGLE_CLIENT_ID` / `_CLIENT_SECRET` | ID y secreto de un cliente OAuth web. Registrá `/v1/auth/account/oauth/google/callback` en el origen de callbacks. |
| `HOOKLIGHT_ACCOUNT_MICROSOFT_CLIENT_ID` / `_CLIENT_SECRET` | ID y valor del secreto de una aplicación web con cuentas personales y de organizaciones. Registrá `/v1/auth/account/oauth/microsoft/callback`. |
| `HOOKLIGHT_ACCOUNT_APPLE_CLIENT_ID` / `_CLIENT_SECRET` | Services ID y JWT de cliente emitido con la clave privada de Sign in with Apple. Registrá el dominio y `/v1/auth/account/oauth/apple/callback` como URL de retorno. Rotá el JWT antes de su vencimiento. |
| `HOOKLIGHT_ACCOUNT_MAIL_MODE` | `smtp` en producción. `mailpit` en LOCAL con `HOOKLIGHT_MAILPIT_HOST` en loopback o `mailpit` y el puerto de la instancia de pruebas. |
| `HOOKLIGHT_ACCOUNT_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, `_FROM` | Servidor de correo transaccional con TLS implícito, puerto 465 por defecto, cuenta y remitente autorizado para verificación y recuperación. |
| `HOOKLIGHT_GUARD_INSTALL_URL` | Ficha real de Guard en Chrome Web Store. Su ID debe estar en `HOOKLIGHT_EXTENSION_IDS`. La ficha se muestra después de autenticar una cuenta con Guard habilitado. |

Los secretos se inyectan con variables privadas. El API también acepta `_CLIENT_SECRET_FILE` para cada proveedor y `HOOKLIGHT_ACCOUNT_SMTP_PASSWORD_FILE` para SMTP. Si usás archivos, montá los secretos y pasá sus rutas al contenedor en un override privado de Compose. La configuración del repo deja estos valores vacíos.

## Comportamiento

- El alta por correo empieza con un enlace temporal. La persona elige la contraseña después de confirmar el buzón. La creación de identidad y suscriptor ocurre en una sola transacción.
- Google puede acreditar un correo de Gmail o de su dominio Workspace. Si el proveedor informa una dirección externa, Hooklight confirma ese buzón. Para una cuenta Microsoft nueva Hooklight confirma siempre el buzón, incluso si Microsoft proporciona una dirección sugerida.
- Las colisiones se muestran después de comprobar el correo y apuntan al método original. El acceso recurrente por SSO se resuelve por proveedor y sujeto verificado.
- El botón «Probá Guard» vuelve al paso de instalación después del alta o el login. El ingreso de la extensión con cuenta personal usa un código de canje temporal ligado a la extensión y al navegador que lo solicitó. La extensión conserva el acceso institucional que ya ofrecía.
- Verify permite una consulta por identificador de visitante y después ofrece el alta. La cuenta nueva usa la cuota configurada para Gratis.
- Un reset de contraseña invalida las sesiones personales emitidas antes del cambio.

Referencias de proveedores para configurar los clientes y sus callbacks. [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect) · [Microsoft Entra y los datos del ID token](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference) · [Apple Sign in with Apple para web](https://developer.apple.com/documentation/signinwithapple/configuring-your-webpage-for-sign-in-with-apple).
