# Diseño de correos del catálogo

La empresa destinataria y las personas de un ensayo pueden ser ficticias. La marca simulada se selecciona entre los sistemas declarados y aprobados de esa empresa y debe estar incluida en la autorización de la campaña. Un perfil visual no concede autorización para usar una marca ni para enviar mensajes.

El catálogo de la planilla revisada el 02/12/2026 contiene 114 marcas. Todas tienen logo cacheado. El paquete visual incluye 138 entradas al contar las incorporaciones posteriores. `api/app/brand_visual_profiles.json` las conecta con el generador: logo verificado por SHA-256, color, tipografía del sistema, contexto público del servicio y disposición por sector.

Se utilizan seis familias de composición: formal, institucional, comercial, tarjeta, digital y servicio. Cada marca conserva su propio logo y paleta. Las ocho paletas explícitas anteriores se conservan; para las demás se toma el color del logo cacheado. El color del texto del CTA se elige para obtener un contraste mínimo de 4,5:1; los enlaces sobre blanco reciben un color legible. Las fuentes tienen alternativas del sistema: no se descargan tipografías.

Son composiciones originales de Hooklight. No se presentan como plantillas oficiales de correo de las marcas. El origen de la paleta y de la composición queda registrado por revisión, junto con la URL pública de procedencia y la huella del logo. El texto se adapta mediante Groq al rubro, área y cargo; el diseño se aplica localmente, sin permitir HTML libre del proveedor. Los casos documentados de phishing y su aprobación se gestionan por el circuito de investigación existente.

La vista de revisión incorpora el PNG cacheado. Al preparar una entrega, el renderizador lo convierte en una URL del propio Hooklight bajo `/intake/brand-logos/`; solo acepta imágenes previamente verificadas. Se mantienen el CTA firmado y el píxel firmado. Las URLs de los logos no contienen identificadores de participantes ni registran aperturas. No se admiten imágenes externas aportadas por el proveedor o por un borrador.

Por defecto, los logos usan el origen de tracking. `HOOKLIGHT_BRAND_ASSET_BASE_URL` permite configurar un origen HTTPS estable que publique esos mismos archivos, sin ruta, parámetros ni credenciales. La QA con un túnel temporal utiliza el origen público estable de Hooklight para los logos; el seguimiento continúa en su túnel aislado. En una instalación local segura, el valor vacío mantiene todos los recursos en el propio kit.

Para regenerar los perfiles sin modificar la planilla ni consultar Internet, ejecutar en un contenedor del proyecto `hooklight-pruebas`, con el directorio API en `PYTHONPATH`:

```text
python scripts/build_brand_visual_profiles.py --workbook /ruta/al/catalogo.xlsx
```

El script solo extrae campos públicos del catálogo y lee los PNG cacheados. No incluye contactos de participantes ni claves en el archivo generado. Se rechazan faltantes y cambios de huella. Las marcas no catalogadas conservan la composición genérica; no se inventa un logo ni una identidad oficial.

El contexto de generación incluye el área, cargo, objetivo, dificultad y escenario revisado. La dificultad orienta la persuasión y la relevancia de la tarea; no habilita inventar hechos sensibles. Si un revisor pide corrección, las observaciones de la revisión padre se minimizan y pasan a Groq en la regeneración, con comprobación de contexto concurrente antes de persistir. El revisor conserva la responsabilidad de aprobar el resultado: el proveedor puede introducir errores y no sustituye ese control.

Validación del cambio: render seguro de las 138 marcas, protección frente a imágenes ajenas y logos alterados, contraste del CTA, generación tipada para una marca fuera de las ocho iniciales, separación de logos y tracking, y barrido de ancho de 390 px. Las capturas de navegador no sustituyen una comprobación de recepción en Gmail u Outlook. La nueva tanda real requiere una autorización independiente.
