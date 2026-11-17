# Hooklight Guard para Gmail

La dirección de API se define en `guard_config.js`. La configuración de este checkout apunta a `http://127.0.0.1:8010/v1` (LOCAL). La extensión no contiene claves privadas. Una copia de QA debe apuntar a su propia API y declarar únicamente los destinos de prueba necesarios en su manifiesto.

## Versión 0.4.1 (P4)

El botón se vuelve a montar después del arranque de Gmail y los cambios de vista sin recarga. Un observador de cambios estructurales acotado, eventos de navegación y avisos de sesión del background mantienen una única instancia; los errores de conexión tienen hasta seis reintentos. El contenido del correo se recoge únicamente cuando la persona pulsa «Analizar con Hooklight».

El panel agrupa las señales por código, muestra primero las de mayor peso y presenta un solo consejo formal según el nivel final. El motor considera únicamente enlaces HTTP/HTTPS, deduplica cada tipo de señal por host y aplica topes de +15 por HTTP, +20 por acortadores y +25 por IP. La solicitud explícita de datos sensibles mediante un enlace de acción suma +15 adicionales por el contexto del pedido.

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
