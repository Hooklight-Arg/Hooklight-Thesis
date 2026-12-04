# Aceptación manual: casos documentados de phishing

Usar una Organization/Campaign nuevas y ficticias con destinatarios `example.org`, `example.com` o `example.net`. No usar el Email actual ni modificar QA previo. El catálogo sigue siendo el Excel existente, importado a PostgreSQL y vinculado por `brand_id`.

1. Prepará el perfil de captura LOCAL con `despliegue/local/perfil-investigacion-mailpit.ps1`. Cambia sólo el entorno técnico de la API a Mailpit, deja worker/envíos reales deshabilitados y no genera, aprueba ni envía mensajes. Abrí Operator y Mailpit (`http://127.0.0.1:8025`).
2. Creá una solicitud ficticia con ARCA del catálogo, admití la organización, creá una campaña y un Email con escenario tributario. Elegí y guardá su destinatario ficticio. Son pasos existentes; no reutilices tu Email actual.
3. En el Email, elegí **ONLINE** y la marca autorizada. Pulsá **Investigar casos documentados**. Con proveedor `none` se consultan publicaciones bibliográficas verificables y la fuente del catálogo; no se simula una búsqueda Brave. Brave es opcional y requiere configuración propia con permisos de almacenamiento, sin necesidad de modificar el catálogo.
4. Revisá el caso encontrado. Para ARCA puede utilizarse un caso histórico de AFIP, identificado como tal; no se presenta como una campaña ARCA/VEP no acreditada. Si falta evidencia, debe aparecer **Escenario educativo genérico**.
5. Pulsá **Generar contenido** y confirmá. ONLINE requiere Groq disponible; un fallo de proveedor/validación no guarda una versión ni se presenta como generación real. El cuerpo debe recrear el patrón del caso, con CTA de Hooklight, sin adjuntos ni datos faltantes inventados.
6. Inspeccioná fuentes, fechas, nivel de verificación y **Características utilizadas en esta versión**. Compará todas las versiones directamente en **Versión que estás viendo**. Regenerar agrega una versión al mismo Email; mirar no genera ni registra tracking.
7. Con rol aprobador, aprobá la revisión concreta y su conjunto de destinatarios. En la campaña, seleccioná expresamente ese Email para programación; aprobación, selección y envío son acciones distintas.
8. Prepará y confirmá una agenda dentro de la ventana autorizada, con el primer horario próximo. Activá la agenda revisada y, cuando esté vencido el horario, ejecutá **Capturar en Mailpit**. Si Mailpit falla, debe bloquear antes del claim. No uses controles de envío real.
9. Abrí la captura en Mailpit y seguí el CTA firmado. La concientización debe explicar el caso y las señales de la revisión entregada, aunque después exista una versión más nueva. No debe pedir credenciales ni mostrar datos privados.
10. Revisá aperturas/clics y métricas por Email/Revisión. Cerrá resultados mediante el control existente y descargá el PDF: debe conservar los indicadores B11 y añadir las fuentes/rasgos del caso efectivamente utilizado.
11. Probá **OFFLINE** en un Email ficticio aún editable: debe generar localmente, sin investigación/Groq y sin atribución al caso. Las versiones anteriores deben permanecer intactas.

No eliminar mensajes/datos QA preexistentes ni reenviar entregas con resultado incierto. La aceptación visual/funcional final corresponde a Martina; los tests automatizados no sustituyen esa decisión.

Endpoints aditivos: `GET/POST /v1/operator/campaigns/{campaign_id}/emails/{email_id}/research`. La generación conserva la ruta B05 e incorpora `generation_strategy`, `brand_id`, `reference_id` y `reference_hash` como intención explícita. No se atribuyen casos a revisiones históricas.
