# Hooklight Guard para Gmail

La extensión consume exclusivamente `https://api.hooklight.org/v1` y no contiene claves privadas.

## Momento de distribución

No se instala ni se muestra durante una campaña de simulación: advertir a los participantes alteraría la medición. Hooklight puede ofrecerla después del cierre de la campaña como servicio defensivo adicional.

Aunque esté instalada, el botón de análisis sólo aparece cuando se cumplen las tres condiciones:

1. La persona inició sesión mediante OAuth/OIDC.
2. La cuenta pertenece a una organización autorizada.
3. Hooklight activó el detector para toda esa organización después de la simulación y del acuerdo comercial.

## Configuración previa

1. Cargar la extensión descomprimida y copiar su identificador desde `chrome://extensions`.
2. Registrar `https://<extension-id>.chromiumapp.org/oidc` como URI de retorno en el proveedor OIDC.
3. Configurar ese identificador en `HOOKLIGHT_EXTENSION_IDS` dentro del servidor.
4. Configurar los endpoints OIDC y el identificador público del cliente en el servidor.

El secreto del proveedor OIDC y `HOOKLIGHT_AUTH_SIGNING_SECRET` permanecen únicamente en el VPS. La sesión corta de Hooklight se conserva en `chrome.storage.session` y se elimina al vencer o cerrar sesión.
