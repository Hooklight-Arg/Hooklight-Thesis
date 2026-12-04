from .platform_settings import runtime_value
"""Explicit preparation/review/send boundary for new LOCAL live tests only."""
from .admin_audit import system_connect as audited_connect
import hashlib
import json
import os
import hmac
import time
import urllib.request
import urllib.parse
from contextlib import contextmanager
from dataclasses import replace
from uuid import UUID, uuid4
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, EmailStr, Field

from .auth import AuthPrincipal, issue_access_token, require_platform_admin_access, require_operator_read_access
from .auth_repository import Membership
from .operator_repository import _audit
from .runtime_config import is_local_environment, is_local_live_test_mode, live_campaign_mode, live_test_allowlist, tracking_base_url, auth_signing_secret
from .local_tracking import render_local_delivery_html
from .n8n_orchestrator import orchestrate_delivery, orchestrate_generation

router = APIRouter(prefix="/v1/operator/live-tests", tags=["LOCAL live tests"])


class CreateLiveTest(BaseModel):
    recipient_email: EmailStr
    confirmation: str = Field(pattern="^PREPARAR SIN ENVIAR$")


class ReviewLiveTest(BaseModel):
    content_hash: str = Field(pattern="^[a-f0-9]{64}$")
    confirmation: str = Field(pattern="^APROBAR CONTENIDO$")


class SendLiveTest(BaseModel):
    preview_hash: str = Field(pattern="^[a-f0-9]{64}$")
    confirmation: str = Field(min_length=20, max_length=200)


def require_local():
    if not is_local_environment():
        raise HTTPException(404, "Live test disponible exclusivamente en LOCAL.")


@contextmanager
def database(principal=None):
    import psycopg
    from psycopg.rows import dict_row
    require_local()
    with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"], row_factory=dict_row) as conn:
        if principal:
            conn.execute("SET LOCAL ROLE hooklight_rls_runtime")
            conn.execute("SELECT set_config('hooklight.organization_id',%s,true)", (principal.organization_id,))
        yield conn


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def review_schedule_time():
    now=datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).replace(microsecond=0)
    if now.hour < 7: return now.replace(hour=7,minute=0,second=0)
    if now.hour >= 23: return (now+timedelta(days=1)).replace(hour=7,minute=0,second=0)
    return now+timedelta(seconds=1)


def preflight_signature(timestamp, nonce):
    return hmac.new(auth_signing_secret().encode(),f'public-live-preflight:{timestamp}:{nonce}'.encode(),hashlib.sha256).hexdigest()


def public_preflight(timestamp: int, nonce: str, signature: str):
    if (not live_campaign_mode() or abs(time.time()-timestamp)>60
            or len(nonce)!=32 or not hmac.compare_digest(preflight_signature(timestamp,nonce),signature)):
        raise HTTPException(404)
    proof=hmac.new(auth_signing_secret().encode(),f'public-live-origin:{timestamp}:{nonce}'.encode(),hashlib.sha256).hexdigest()
    return {'challenge':nonce,'tracking_origin':'hooklight-local','proof':proof}


def verify_public_tracking_origin():
    timestamp=int(time.time());nonce=uuid4().hex
    url=tracking_base_url()+'/track/local/preflight?'+urllib.parse.urlencode({
        'timestamp':timestamp,'nonce':nonce,'signature':preflight_signature(timestamp,nonce)})
    try:
        with urllib.request.urlopen(url,timeout=5) as response:
            proof=json.loads(response.read(1024))
        expected=hmac.new(auth_signing_secret().encode(),f'public-live-origin:{timestamp}:{nonce}'.encode(),hashlib.sha256).hexdigest()
        if proof != {'challenge':nonce,'tracking_origin':'hooklight-local','proof':expected}: raise ValueError()
    except Exception:
        raise HTTPException(409,'El túnel no conecta con este Hooklight. No se armó ni envió la entrega.') from None


def get_run(conn, campaign_id, *, lock=False):
    row = conn.execute("SELECT * FROM live_test_runs WHERE campaign_id=%s" + (" FOR UPDATE" if lock else ""), (campaign_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No existe esta prueba en la organización seleccionada.")
    return row


def draft_content(conn, campaign_id):
    rows = conn.execute("SELECT hooklight_live_content(id) AS content FROM ai_campaign_drafts WHERE campaign_id=%s ORDER BY variant_number", (campaign_id,)).fetchall()
    if len(rows) != 1:
        raise HTTPException(409, "La prueba requiere exactamente un borrador generado y revisable.")
    return rows[0]["content"]


@router.get("")
def list_tests(principal: AuthPrincipal = Depends(require_operator_read_access)):
    # The platform administrator can discover newly created organizations; the
    # client always uses its actual membership and tenant RLS.
    with database(None if principal.role == "platform_admin" else principal) as conn:
        rows = conn.execute("""SELECT r.campaign_id,r.organization_id,c.name,c.status,r.state
          FROM live_test_runs r JOIN campaigns c ON c.id=r.campaign_id ORDER BY r.created_at DESC""").fetchall()
    return {"items": rows}


@router.post("", status_code=201)
def create_test(payload: CreateLiveTest, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    recipient = str(payload.recipient_email).lower()
    if recipient not in live_test_allowlist():
        raise HTTPException(409, "El destinatario debe estar autorizado en Local → Pruebas autorizadas.")
    org, authz, person, client = (str(uuid4()) for _ in range(4))
    campaign_id = "live-" + str(uuid4())
    name = "HOOKLIGHT LIVE TEST LOCAL · " + campaign_id[-8:]
    with database() as conn:
        conn.execute("INSERT INTO organizations(id,name,industry,corporate_domain) VALUES (%s,%s,'Organización ficticia de prueba','example.com')", (org, name))
        conn.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
          authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,notes)
          VALUES (%s,%s,'Responsable','de prueba','Responsable de simulación','responsable@example.com',
          'Un correo a destinatario explícitamente autorizado',NOW(),NOW()+INTERVAL '7 days','Datos ficticios; preparación sin envío')""", (authz,org))
        conn.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,
          processing_status,processed_at,operator_review_status) VALUES (%s,%s,'Responsable ficticio','Prueba',
          'responsable@example.com','{}','completed',NOW(),'approved')""", (authz,org))
        conn.execute("""INSERT INTO campaigns(id,name,description,organization_id,authorization_id,campaign_goal,
          difficulty,status,is_active,start_date,end_date,execution_mode,emails_per_participant,activation_status,tracking_status)
          VALUES (%s,%s,'LIVE TEST: una entrega, revisión humana, sin activación automática',%s,%s,
          'Reconocer señales de phishing en un aviso de un portal interno ficticio','media','draft',false,NOW(),
          NOW()+INTERVAL '7 days','local_live_test',1,'pending','pending')""", (campaign_id,name,org,authz))
        conn.execute("""INSERT INTO participants(id,email,organization_id,intake_submission_id,consent,first_name,last_name,area,role,recipient_type)
          VALUES (%s,%s,%s,%s,true,'Persona','de prueba','Administración ficticia','Colaborador','individual')""", (person,recipient,org,authz))
        conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES (%s,'hooklight-local',%s,'Cliente ficticio · lectura')", (client,f"cliente.{client[:8]}@example.com"))
        conn.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,'analyst')", (str(uuid4()),client,org))
        conn.execute("INSERT INTO live_test_runs(campaign_id,organization_id,recipient_email,created_by,client_user_id) VALUES (%s,%s,%s,%s,%s)", (campaign_id,org,recipient,principal.user_id,client))
        _audit(conn, replace(principal, organization_id=org), "live_test_created_without_sending", "campaign", campaign_id, {"recipient":recipient})
    return {"campaign_id":campaign_id,"organization_id":org,"name":name,"execution_enabled":False}


@router.post("/{campaign_id}/generate")
def generate_test(campaign_id: str, authorization: str = Header(), principal: AuthPrincipal = Depends(require_platform_admin_access)):
    with database(principal) as conn:
        row = get_run(conn, campaign_id)
        if row["state"] != "draft":
            raise HTTPException(409, "El contenido aprobado no se regenera. Creá una prueba nueva.")
    return orchestrate_generation(campaign_id, authorization)


def preview_test(campaign_id, principal):
    with database(principal) as conn:
        run = get_run(conn,campaign_id)
        content = draft_content(conn,campaign_id)
        campaign = conn.execute("SELECT name,status,end_date FROM campaigns WHERE id=%s",(campaign_id,)).fetchone()
        delivery = conn.execute('SELECT scheduled_for FROM campaign_deliveries WHERE id=%s',(run['delivery_id'],)).fetchone()
        gate = not conn.execute('SELECT hooklight_live_slot_available() AS available').fetchone()['available']
    reasons=["Circuito anterior conservado como historial. Las nuevas pruebas se ejecutan desde la campaña normal, con B08–B10."]
    if not is_local_live_test_mode() or runtime_value('HOOKLIGHT_EMAIL_TRANSPORT') != "mailgun":
        reasons.append("local_safe: envío real deshabilitado")
    if runtime_value('HOOKLIGHT_LIVE_TEST_SEND_ENABLED') != "true":
        reasons.append("Falta habilitación explícita del transporte real")
    if os.getenv('HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY') != 'true':
        reasons.append('Falta confirmar la configuración externa de webhooks de esta sesión')
    if os.getenv("HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID") != campaign_id:
        reasons.append("Esta campaña no es la seleccionada para la sesión live")
    if run["recipient_email"] not in live_test_allowlist() or content["recipient"] != run["recipient_email"]:
        reasons.append("Destinatario fuera de allowlist")
    if content["generation_mode"] != "ai_provider": reasons.append("Se requiere generación IA real; el fallback no habilita esta prueba")
    if run["state"] != "approved" or run["approved_content"] != content:
        reasons.append("Contenido pendiente de aprobación, modificado o reserva ya utilizada")
    if gate: reasons.append("Existe una reserva pendiente o el límite de un envío cada diez minutos está vigente")
    from datetime import datetime, timezone
    if datetime.now(timezone.utc) >= campaign["end_date"]: reasons.append("Ventana de prueba vencida: creá otra campaña")
    if delivery and datetime.now(timezone.utc) < delivery['scheduled_for']: reasons.append('La agenda todavía no llegó a la hora habilitada')
    public_url = None
    html = content["html_body"]
    if is_local_live_test_mode():
        try:
            public_url = tracking_base_url()
            if run["delivery_id"]:
                html = render_local_delivery_html(html,run["delivery_id"])
        except Exception:
            reasons.append("Falta una URL HTTPS temporal válida")
    else:
        reasons.append("URL de tracking pública pendiente; todavía no hay túnel")
    preview_hash = digest({"campaign":campaign_id,"content":content,"delivery":run["delivery_id"],"url":public_url,"html":html})
    return {"campaign_id":campaign_id,"campaign_name":campaign["name"],"state":run["state"],
      "content":content,"content_hash":digest(content),"preview_hash":preview_hash,"html_preview":html,
      "tracking_base_url":public_url,"delivery_id":run["delivery_id"],"transport":"MAILGUN REAL",
      "send_enabled":not reasons,"blocking_reasons":reasons,"runtime_mode":"local_live_test" if is_local_live_test_mode() else "local_safe"}


@router.get("/{campaign_id}/preview")
def get_preview(campaign_id: str, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    return preview_test(campaign_id,principal)


@router.post("/{campaign_id}/approve")
def approve_test(campaign_id: str, payload: ReviewLiveTest, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    with database(principal) as conn:
        run = get_run(conn,campaign_id,lock=True)
        content = draft_content(conn,campaign_id)
        if run["state"] != "draft" or digest(content) != payload.content_hash:
            raise HTTPException(409,"El contenido cambió o ya fue aprobado. Recargá la revisión.")
        if content["recipient"] != run["recipient_email"] or content["recipient"] not in live_test_allowlist():
            raise HTTPException(409,"Destinatario no autorizado.")
        if content["generation_mode"] != "ai_provider":
            raise HTTPException(409,"Esta prueba exige contenido de IA real; regenerá cuando Groq esté disponible.")
        # A local review never arms delivery. The preview's CSP prevents pixel loads.
        delivery=str(uuid4())
        scheduled=review_schedule_time()
        conn.execute("""UPDATE ai_campaign_drafts SET approval_status='approved',approved_by=%s,approved_at=NOW(),
          reviewed_by=%s,reviewed_at=NOW() WHERE id=%s""", (principal.email,principal.user_id,content["draft_id"]))
        conn.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,
          sequence_number,scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute)
          VALUES (%s,%s,%s,%s,%s,1,%s,%s,%s,%s)""", (delivery,principal.organization_id,campaign_id,content["participant_id"],content["draft_id"],
          scheduled,scheduled.date(),scheduled.time().replace(tzinfo=None),scheduled.hour*60+scheduled.minute))
        conn.execute("""UPDATE campaigns SET status='scheduled',results_close_at=end_date,
          first_scheduled_email_at=%s,last_scheduled_email_at=%s WHERE id=%s""",(scheduled,scheduled,campaign_id))
        conn.execute("""UPDATE live_test_runs SET state='approved',approved_content=%s::jsonb,
          approved_by=%s,approved_at=NOW(),delivery_id=%s WHERE campaign_id=%s""",(json.dumps(content),principal.user_id,delivery,campaign_id))
        _audit(conn,principal,"live_test_content_approved_no_send","campaign",campaign_id,{"content_hash":payload.content_hash})
    return {"approved":True,"execution_enabled":False}


@router.post("/{campaign_id}/send")
def send_test(campaign_id: str, payload: SendLiveTest, authorization: str = Header(), principal: AuthPrincipal = Depends(require_platform_admin_access)):
    raise HTTPException(409,'El envío real legado fue reemplazado. Usá la campaña normal: aprobación, destinatarios, selección B08, programación B09 y confirmación B10.')


@router.post("/{campaign_id}/client-session")
def client_session(campaign_id: str, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    with database(principal) as conn:
        run=get_run(conn,campaign_id)
        _audit(conn,principal,"live_test_client_session_opened","campaign",campaign_id)
    client_id = str(run['client_user_id'])
    member=Membership(client_id,f'cliente.{client_id[:8]}@example.com',principal.organization_id,principal.organization_name,"analyst",False)
    return {"access_token":issue_access_token(member,lifetime=900),"role":"analyst","campaign_id":campaign_id}
