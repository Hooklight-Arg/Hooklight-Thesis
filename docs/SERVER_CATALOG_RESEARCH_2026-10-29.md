# Investigación de referencias en servidor

## Configuración

Con esta versión desplegada y las migraciones hasta `066_create_server_research_worker.sql` aplicadas, basta configurar el entorno y las llaves del servidor y reiniciar el servicio:

```dotenv
HOOKLIGHT_ENVIRONMENT=production
HOOKLIGHT_SEARCH_PROVIDER=brave
BRAVE_SEARCH_API_KEY=<llave de Brave>
HOOKLIGHT_AI_PROVIDER=groq
GROQ_API_KEY=<llave de Groq>
```

`production` puede reemplazarse por otro entorno no local. No hace falta cambiar código, agregar un actor humano ficticio, habilitar otro flag, crear un cron ni activar n8n. El lifespan de la API inicia el worker en segundo plano cuando están presentes las cuatro condiciones de proveedores/llaves y el entorno no es LOCAL. La base de datos, la imagen actualizada y las migraciones son requisitos del despliegue; cambiar variables en una imagen antigua no instala esta funcionalidad.

La migración asigna el rol `hooklight_research_runtime` al usuario migrador, como hace la configuración existente con el rol del panel. Si la conexión de la aplicación usa otro login PostgreSQL, el despliegue debe concederle también ese rol mediante `GRANT hooklight_research_runtime TO nombre_del_login;`. No se requieren permisos sobre Docker ni cambios de transporte.

En `HOOKLIGHT_ENVIRONMENT=local`, vacío o ausente, el worker no consulta la base ni la red, incluso con llaves presentes. Brave también está bloqueado en LOCAL. El descubrimiento curado/keyless manual existente permanece separado de esta corrida automática.

## Circuito

1. La cola lee `brand_catalog` y `brand_research_enrollment`: recorre las 114 marcas actuales, sin fijar ese número en código. El trigger existente inscribe las marcas nuevas con fecha de investigación inmediata.
2. Combina URLs oficiales de `research_discovery_catalog.json`, bibliografía curada y Brave. La búsqueda usa nombres/alias públicos del catálogo. No envía nombres de destinatarios, cargos, áreas, organizaciones clientes ni escenarios privados a Brave.
3. Los resultados del buscador son candidatos. Se valida HTTPS, dominio admitido, redirección final, contenido y fecha de la publicación recuperada. No se infiere una fecha desde el snippet ni la URL. Un catálogo nuevo no amplía por sí solo los dominios admitidos.
4. Groq extrae características respaldadas por testigos transitorios de esa publicación. Una guía general no acredita una campaña concreta. El canal correo exige evidencia explícita del canal en el contenido; un caso SMS/WhatsApp no se convierte en correo.
5. Para marcas argentinas/nacionales se conserva únicamente evidencia argentina compatible. Marcas internacionales/globales admiten molde exterior; la posterior composición conserva siempre es-AR y contexto argentino. La generación mantiene sus validaciones de contexto, originalidad y similitud.
6. Se guardan paráfrasis, localizadores, huellas y fuentes. No se guardan citas de ataque, HTML ni logos. Los testigos literales sólo existen durante el análisis y se descartan antes de persistir.
7. El resultado suficiente se registra como `pending_human_review` en el intento. En el documento, `verification=documented`, sin `reviewed_by` ni `reviewed_at`, conserva el contrato existente. La vista editorial lo presenta pendiente; nunca se escribe `human_reviewed` desde el worker.
8. El selector común continúa exigiendo una aprobación humana vigente y `latest-approved-case-v1`. Prioriza fecha documentada del ataque o publicación verificada; una fecha de revisión/recuperación nueva no rejuvenece un caso viejo. Sin referencia aprobada compatible genera `generic_educational`, con revisión editorial previa a aprobar el correo.

El worker no crea campañas, revisiones, destinatarios, selecciones de ejecución ni entregas. Su rol PostgreSQL no tiene permisos de escritura sobre decisiones de revisión ni envíos. La revisión humana sigue creando su versión aprobada mediante el comando humano existente.

## Continuidad y trazabilidad

El procesamiento es secuencial por proceso. Cada marca tiene un lease de 20 minutos, reclamado con `FOR UPDATE SKIP LOCKED`. Varias instancias no procesan la misma marca simultáneamente. Una finalización con lease reemplazado no puede persistir resultados. Un reinicio recupera leases vencidos.

Después de un resultado suficiente o genérico, la marca vuelve a quedar disponible a las 24 horas. Una falla vuelve a quedar disponible a los 15 minutos, con pausa de 60 segundos del worker tras fallar. Una publicación repetida reutiliza su referencia candidata por huella y conserva las decisiones humanas existentes. Los intentos finalizados son inmutables.

`GET /v1/operator/research/coverage` mantiene su acceso autenticado y agrega `server_research.enabled`, `blocked_in_local` y el estado/fecha de próxima investigación por marca. `brand_catalog_research_runs` conserva los intentos, referencia resultante y código de error sin guardar textos externos ni llaves. Los errores de proveedor no producen evidencia inventada ni habilitan generación documentada.

## Cobertura curada y prueba

La cobertura actual cuenta **114 marcas**, **23 con página oficial directa** en el catálogo keyless (24 URLs, porque ARCA tiene dos) y **25 con emisor curado admitido** al incluir la bibliografía ya existente. Se cubren bancos, fintech, telcos, ARCA/ATM, servicios públicos, correo y grandes comercios. Las marcas sin URL curada siguen entrando al mismo circuito mediante Brave. No se agregaron URLs supuestas para completar huecos: la cobertura detalla las faltantes. Una URL configurada no garantiza disponibilidad permanente ni un caso acreditado.

Fuentes oficiales verificadas incluyen [ARCA](https://www.arca.gob.ar/seguridad/consejos-de-seguridad/phishing/reportes.asp), [BBVA Argentina](https://www.bbva.com.ar/economia-para-tu-dia-a-dia/ciberseguridad/phising.html), [Naranja X](https://www.naranjax.com/centro-de-seguridad), [Ualá](https://www.uala.com.ar/seguridad), [Claro Argentina](https://www.claro.com.ar/negocios/landing/alerta-estafas), [Aguas Mendocinas](https://www.aysam.com.ar/aguas-mendocinas-informa-sobre-estafa-virtual/) y [Carrefour Argentina](https://www.carrefour.com.ar/Contacto). Son entradas de descubrimiento, no aprobaciones.

Artefactos en `outputs/server-research-20261029/`:

- `issuer-coverage.md` / `.json`: listado de las 114 marcas, emisores y URLs.
- `server-simulation.json`: simulación de los adaptadores HTTP Brave y Groq, recuperación/extracción y persistencia reales contra una PostgreSQL descartable. Publicaciones y respuestas de proveedores ficticias; cero tráfico real de proveedores.
- `human-gate-postgres.json`: regresión del circuito humano previo con las nuevas migraciones.

La simulación procesa las 114 marcas, guarda 114 referencias ficticias pendientes, verifica el fallback genérico online y la revisión editorial, y luego incorpora una marca nueva que hereda la cola. También prueba deduplicación, rechazo de aprobación desde el rol automático, historial de intentos, leases, recuperación tras fallo y bloqueo LOCAL. Las bases descartables se eliminan. No se aprobaron referencias reales ni se modificó el runtime de producción.

Resultado final: **266 tests sin fallos**, **25 controles del flujo simulado PostgreSQL** y **24 controles PostgreSQL de regresión del circuito humano**. `unit-tests.xml` y `validation.json` registran los resultados; `manifest.json` identifica las huellas de los archivos de esta entrega. La simulación valida el circuito y los adaptadores; no afirma que existan 114 casos públicos reales ni que las APIs reales hayan sido consultadas.
