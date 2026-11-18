# Cabeceras y RLS — candidato F2

La migración `100_protect_organization_memberships.sql` habilita y fuerza RLS. El rol de consultas ve el tenant activo; el alcance global requiere la autoridad administrativa existente. La resolución de identidad y la administración conservan sus conexiones privilegiadas. El rollback vuelve a los flags anteriores, sin borrar membresías.

La API aplica CSP, `nosniff`, `DENY`, `strict-origin-when-cross-origin` y Permissions-Policy. Las páginas con capacidades mantienen `no-referrer` y `no-store`. La CSP autoriza por hash el contenido estático distribuido; los valores variables de gráficos y colores se aplican mediante propiedades CSS tipadas, sin ejecutar declaraciones del servidor. No se autoriza `unsafe-inline` ni `unsafe-eval`. Las fuentes de Google y las imágenes HTTPS se permiten; los scripts de CDN se permiten únicamente en la documentación de FastAPI.

Las vistas de correo usan `inert-preview.js`: retiran contenido activo, enlaces y recursos externos antes de insertarlo, y conservan los estilos mediante CSSOM en el documento aislado. El sandbox permite el mismo origen para que el código del panel aplique esos estilos, pero **nunca permite scripts**. La política del documento de vista previa parte de `default-src 'none'`, con imágenes raster embebidas como única excepción. La regresión de navegador se ejecuta con `HOOKLIGHT_CSP_QA_BASE=<URL de QA aislado> node project/hooklight-ai/api/tests/inert_preview_csp_ui.cjs`, con Playwright disponible; `HOOKLIGHT_QA_BROWSER` permite indicar el ejecutable de Chromium.

## Imagen web y próxima instalación

`docker build -f project/Dockerfile.web -t <imagen-web> project` prepara una imagen con el servidor de cabeceras. Su entrada es `python /app/serve_public_web.py --directory /web --port 8765`. En una instalación aprobada hay que **retirar el override `python -m http.server`** del servicio web; ese servidor anterior no aplica cabeceras. F2 no cambió el Compose LOCAL ni instaló ninguna imagen.

Los orígenes separados de API y web se declaran con `HOOKLIGHT_PUBLIC_WEB_BASE_URL`, `HOOKLIGHT_LOCAL_BASE_URL` y, para el servidor web, `HOOKLIGHT_BROWSER_API_ORIGIN`. Solo se acepta la parte de origen HTTP/HTTPS, sin credenciales. La CSP permite esos orígenes para `connect-src`.

HSTS requiere las tres condiciones: `HOOKLIGHT_ENVIRONMENT=production`, `HOOKLIGHT_HSTS_ENABLED=true` y HTTPS. La API usa el esquema de la solicitud ASGI; detrás del proxy HTTPS debe estar correctamente configurada la confianza del proxy. El servidor web usa un `HOOKLIGHT_PUBLIC_WEB_BASE_URL` HTTPS. En LOCAL queda apagado aunque se active accidentalmente el flag.

Los enlaces nuevos de recupero usan `/operator/recupero#token=…` o `/partner/recupero#token=…`. El cliente quita la capacidad de la barra de direcciones y la envía en el cuerpo del POST. El formato anterior con token en el path sigue aceptándose, sujeto al mismo vencimiento y uso único.
