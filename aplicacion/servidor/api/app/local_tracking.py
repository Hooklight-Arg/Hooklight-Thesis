from .admin_audit import system_connect as audited_connect
import base64
import hashlib
import hmac
import os
import re
from html import escape
from pathlib import Path
from uuid import UUID

from .educational_templates import validate_safe_email
from .runtime_config import auth_signing_secret, campaign_runtime_enabled, tracking_base_url


LOCAL_PIXEL_GIF = base64.b64decode(
    "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="
)


class LocalTrackingError(RuntimeError):
    pass


def render_local_delivery_html(html_body: str, delivery_id: UUID) -> str:
    if not campaign_runtime_enabled():
        raise LocalTrackingError("El tracking LOCAL no esta disponible fuera de LOCAL.")
    if "{{OPEN_PIXEL}}" not in html_body or "{{TRACKING_LINK}}" not in html_body:
        raise LocalTrackingError("El borrador no contiene los marcadores de tracking requeridos.")

    base_url = tracking_base_url()
    open_url = _signed_url(base_url, delivery_id, "open", "open.gif")
    click_url = _signed_url(base_url, delivery_id, "click", "click")
    rendered = html_body.replace("{{OPEN_PIXEL}}", open_url).replace("{{TRACKING_LINK}}", click_url)
    try:
        validate_safe_email(html_body)
        from .brand_visual_identity import delivery_logos
        from .runtime_config import brand_asset_base_url
        rendered,logo_urls=delivery_logos(rendered,brand_asset_base_url(base_url))
        validate_safe_email(rendered, tracking_link=click_url, open_pixel=open_url,cached_logo_urls=logo_urls)
    except ValueError as exc:
        raise LocalTrackingError(f"El HTML contiene referencias externas o contenido no autorizado. {exc}") from exc
    return rendered


def valid_tracking_signature(delivery_id: UUID, event_type: str, signature: str) -> bool:
    if not campaign_runtime_enabled() or event_type not in {"open", "click"}:
        return False
    expected = _signature(delivery_id, event_type)
    return bool(signature) and hmac.compare_digest(expected, signature)


def record_local_tracking_event(delivery_id: UUID, event_type: str) -> dict[str, object] | None:
    if not campaign_runtime_enabled() or event_type not in {"open", "click"}:
        return None
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise LocalTrackingError("La base de datos LOCAL no esta configurada.")
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM hooklight_record_local_tracking_event(%s::uuid, %s, NOW())",
                    (str(delivery_id), event_type),
                )
                return cursor.fetchone()
    except Exception as exc:
        raise LocalTrackingError("No se pudo registrar el evento LOCAL.") from exc


def safe_local_landing_html(html_body: str, campaign_id: str, delivery_id: UUID | None = None) -> str:
    # Provider content and identifiers never enter the common educational page.
    # Keep the signature for existing tracking callers and stored campaign drafts.
    html=local_awareness_html()
    if delivery_id is not None:
        from .research_reporting import load_delivery_learning,learning_section
        try:
            learning=load_delivery_learning(delivery_id,campaign_id)
            if learning:html=html.replace('</main>',learning_section(learning)+'</main>')
        except Exception:
            # Inconsistent/absent attribution cannot expose a different or latest case.
            html=html.replace('</main>','<section class="learn"><p>No se pudo verificar la referencia específica de este correo. Se conserva la orientación educativa general.</p></section></main>')
    return html


def local_awareness_html() -> str:
    if not campaign_runtime_enabled():
        raise LocalTrackingError("La concientizacion LOCAL no esta disponible fuera de LOCAL.")
    html = (Path(__file__).parent / "static" / "local-awareness.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii") + "'"
        for script in scripts
    )
    policy = (
        f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; "
        "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
    )
    return html.replace("__LOCAL_AWARENESS_CSP__", policy)


def closed_or_invalid_landing_html() -> str:
    return _educational_page(
        "Enlace LOCAL no disponible",
        "La demostracion ya fue cerrada, el enlace no pertenece a este entorno o la ventana autorizada no esta abierta. No se registro ningun evento.",
    )


def _signed_url(base_url: str, delivery_id: UUID, event_type: str, suffix: str) -> str:
    return f"{base_url}/track/local/{delivery_id}/{suffix}?sig={_signature(delivery_id, event_type)}"


def _signature(delivery_id: UUID, event_type: str) -> str:
    secret = auth_signing_secret()
    if len(secret.encode("utf-8")) < 32:
        raise LocalTrackingError("La firma LOCAL no esta configurada de forma segura.")
    digest = hmac.new(
        secret.encode("utf-8"),
        f"hooklight-local-tracking:{event_type}:{delivery_id}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _educational_page(title: str, message: str) -> str:
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{escape(title)}</title><style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef4ff;color:#17263c;font:16px/1.55 Arial,sans-serif}}main{{width:min(680px,calc(100% - 40px));padding:32px;border:1px solid #c8d7ea;border-radius:18px;background:#fff;box-shadow:0 18px 50px rgba(23,38,60,.12)}}strong{{color:#d95700}}h1{{margin-top:8px}}</style></head>
<body><main><strong>HOOKLIGHT LOCAL</strong><h1>{escape(title)}</h1><p>{escape(message)}</p><p>Senal preventiva: verifica siempre el dominio real, el contexto y el pedido antes de abrir un enlace.</p></main></body></html>"""
