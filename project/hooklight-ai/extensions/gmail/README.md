# Hooklight Guard para Gmail

La configuración de publicación está en `manifest.json` y `guard_config.js` y usa `https://api.hooklight.org/v1`. El ZIP para Chrome Web Store lleva `manifest.json` en la raíz, junto con los archivos de la extensión y `icons/`. Para prepararlo, incluí `manifest.json`, `guard_config.js`, `background.js`, `content.js`, `popup.html`, `popup.js`, `popup.css`, `styles.css` e `icons/`.

## Desarrollo LOCAL

Desde la raíz del repositorio, ejecutá estos comandos en PowerShell para generar una carpeta cargable con la API LOCAL y permisos para `127.0.0.1:8010` y `localhost:8010`.

```powershell
$extension = 'project/hooklight-ai/extensions/gmail'
$local = 'outputs/guard-gmail-local'
New-Item -ItemType Directory -Path $local -Force | Out-Null
Copy-Item -Path "$extension/*.js", "$extension/*.html", "$extension/*.css" -Destination $local
Copy-Item -LiteralPath "$extension/icons" -Destination $local -Recurse -Force
Copy-Item -LiteralPath "$extension/dev/manifest.json", "$extension/dev/guard_config.js" -Destination $local -Force
```

En `chrome://extensions`, activá el modo de desarrollador y elegí **Cargar descomprimida** para cargar `outputs/guard-gmail-local`. Para QA con otra API, actualizá `guard_config.js` y `host_permissions` en la copia cargada con el destino de prueba correspondiente.

## Versión 0.4.3 (P4: lenguaje formal, seguimiento y recuperación)

Se evalúan solicitudes explícitas de datos sensibles en español (usted/voseo) e inglés; una mención informativa o una advertencia negada no activa `sensitive_request`. La urgencia y las acciones incluyen revisión/acceso pendiente y verbos formales. Los nombres que combinan seguridad/soporte/equipo con una empresa no catalogada pueden producir `uncatalogued_brand_claim` (+30) si no guardan relación con las etiquetas del dominio remitente. Es una inferencia que requiere verificación, no un dominio oficial inventado.

Los enlaces a infraestructuras de túnel/hosting temporal reconocidas suman `temporary_hosting` (+55, con tope de destinos). Los proveedores de seguimiento reconocidos no suman `brand_link_mismatch` cuando el remitente pertenece al dominio oficial de la marca. Los subdominios em/click/links/mkt personalizados sólo reciben ese tratamiento dentro de una raíz oficial; no basta un prefijo sobre un dominio ajeno. Los destinos visibles engañosos, túneles, dominios parecidos y adjuntos activos siguen evaluándose.

Si la cabecera visible y acotada del mensaje expone un rótulo accesible reconocido de remitente verificado, se informa `gmail_verified_sender` como evidencia verde con peso cero. No se usa un logo, una imagen azul ni una tilde en el cuerpo. No equivale a verificar BIMI/SPF/DKIM/DMARC desde Hooklight y no cancela señales fuertes. Si Gmail no expone ese rótulo, se declara no disponible.

Cuando se invalida el contexto de la extensión, el panel muestra «Guard se actualizó. Recargá Gmail para seguir analizando.» con «Recargar». El botón recarga sólo la pestaña actual. Los errores del panel y popup se traducen a mensajes predefinidos en español, sin mostrar diagnósticos técnicos del backend o del navegador.

El botón se vuelve a montar después del arranque de Gmail y los cambios de vista sin recarga. Un observador de cambios estructurales acotado, eventos de navegación y avisos de sesión del background mantienen una única instancia; los errores de conexión tienen hasta seis reintentos. El contenido del correo se recoge únicamente cuando la persona pulsa «Analizar con Hooklight».

El panel agrupa las señales por código, muestra primero las de mayor peso y presenta un solo consejo formal según el nivel final. El motor considera únicamente enlaces HTTP/HTTPS, deduplica cada tipo de señal por host y aplica topes de +15 por HTTP, +20 por acortadores y +25 por IP. La solicitud explícita de datos sensibles mediante un enlace de acción suma +15 adicionales por el contexto del pedido.

La API acepta `link_details` (texto visible y href) y `reply_to`, ambos opcionales y compatibles con clientes anteriores. La extensión recoge hasta 100 enlaces del único mensaje seleccionado y Reply-To únicamente si ya existe una fila de cabecera visible dentro de ese mensaje. No abre detalles de Gmail ni toma cabeceras del cuerpo. Un dato ausente se devuelve como no disponible.

Se decodifican localmente hasta cinco redireccionadores reconocidos (Google, Safe Links y Proofpoint v2), sin visitar destinos. Se evalúan texto/destino, homoglifos con mezcla de alfabetos, dominios parecidos y subdominios engañosos, identidad antes de @, contenido activo, doble extensión y controles bidi de nombres de adjuntos. Un dominio internacionalizado por sí solo no se considera fraude.

Los topes por categoría son contenido 75, identidad 70, destinos 70, transporte 15, adjuntos 65, metadatos 15 y presencia de enlaces 5; la segunda opinión IA conserva un máximo de 20. El score total queda limitado a 100. La API explica contribuciones aplicadas y topes en `category_scores`, `category_limits` y la evidencia de cada señal.

La alineación remitente/destinos y Reply-To coherente se muestran en verde con peso cero: no autentican al remitente ni restan riesgo a un adjunto o enlace malicioso. El popup conserva sólo nivel, puntaje y mensaje del último análisis en memoria de sesión, sin texto del correo, dominios, remitente ni asunto. Se elimina al cerrar sesión o cambiar de cuenta.

SPF/DKIM/DMARC quedan como futura integración: no se leen de forma estable desde el DOM del mensaje y no se infiere autenticación a partir de texto, imágenes ni cabeceras pegadas en el cuerpo. Esta versión no añade permisos de Gmail API ni OAuth de lectura de correo.

## Momento de distribución

No se instala ni se muestra durante una campaña de simulación: advertir a los participantes alteraría la medición. Hooklight puede ofrecerla después del cierre de la campaña como servicio defensivo adicional.

Aunque esté instalada, el botón de análisis sólo aparece cuando se cumplen las tres condiciones:

1. La persona inició sesión en Guard (LOCAL u OAuth/OIDC, según el entorno).
2. La cuenta tiene permiso vigente para Guard según su plan y contexto.
3. No hay una campaña de Simulator activa que obligue a pausar Guard.

## Configuración previa

1. Cargar la extensión descomprimida y copiar su identificador desde `chrome://extensions`.
2. Registrar `https://<extension-id>.chromiumapp.org/oidc` como URI de retorno en el proveedor OIDC.
3. Configurar ese identificador en `HOOKLIGHT_EXTENSION_IDS` dentro del servidor.
4. Configurar los endpoints OIDC y el identificador público del cliente en el servidor.

El secreto del proveedor OIDC y `HOOKLIGHT_AUTH_SIGNING_SECRET` permanecen únicamente en el VPS. La sesión corta de Hooklight se conserva en `chrome.storage.session` y se elimina al vencer o cerrar sesión.
