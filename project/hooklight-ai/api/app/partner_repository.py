from .admin_audit import connect as audited_connect
import json
import os
from contextlib import contextmanager
from uuid import uuid4

from .auth import AuthPrincipal
from .runtime_config import is_local_environment
from .passwords import hash_password
from .models import (
    PartnerAuthorizationCreateRequest,
    PartnerClientCreateRequest,
    PartnerOnboardingUpdateRequest,
    PartnerProductUpdateRequest,
    PartnerTeamMemberRequest,
)


class PartnerRepositoryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


def load_partner_overview(principal: AuthPrincipal, *, scoped_cursor=None, client_id=None) -> dict[str, object]:
    from contextlib import nullcontext

    with (nullcontext(scoped_cursor) if scoped_cursor is not None else _partner_cursor(principal)) as cursor:
        cursor.execute("""
            SELECT COUNT(*) AS clients,
                   COUNT(*) FILTER (WHERE onboarding_status = 'active') AS active_clients,
                   COUNT(*) FILTER (WHERE onboarding_status IN ('draft', 'contacted', 'collecting', 'authorization_pending')) AS onboarding_clients
            FROM partner_clients
        """)
        counts = dict(cursor.fetchone())
        cursor.execute("""
            SELECT COUNT(*) AS products,
                   COUNT(*) FILTER (WHERE status IN ('trial', 'active')) AS enabled_products
            FROM partner_client_products
        """)
        counts.update(dict(cursor.fetchone()))
        cursor.execute("SELECT COUNT(*) AS pending_authorizations FROM partner_client_authorizations WHERE status = 'pending'")
        counts.update(dict(cursor.fetchone()))
        cursor.execute("SELECT COUNT(*) AS active_team_members FROM partner_team_members WHERE status = 'active'")
        counts.update(dict(cursor.fetchone()))
        cursor.execute("""
            SELECT client.id::text, client.legal_name, client.trade_name, client.industry,
                   client.size_band, client.contact_name, client.contact_email,
                   client.contact_phone, client.onboarding_status, client.notes,
                   client.created_at, client.updated_at, client.operational_organization_id::text,
                   COALESCE(jsonb_agg(DISTINCT jsonb_build_object(
                     'product_code', product.product_code, 'status', product.status,
                     'commercial_reference', product.commercial_reference,
                     'starts_at', product.starts_at, 'ends_at', product.ends_at
                   )) FILTER (WHERE product.id IS NOT NULL), '[]'::jsonb) AS products,
                   COUNT(DISTINCT auth_record.id) FILTER (WHERE auth_record.status = 'approved') AS approved_authorizations,
                   COUNT(DISTINCT auth_record.id) FILTER (WHERE auth_record.status = 'pending') AS pending_authorizations
            FROM partner_clients client
            LEFT JOIN partner_client_products product ON product.client_id = client.id
              AND product.partner_organization_id = client.partner_organization_id
            LEFT JOIN partner_client_authorizations auth_record ON auth_record.client_id = client.id
              AND auth_record.partner_organization_id = client.partner_organization_id
            WHERE (%s::uuid IS NULL OR client.id=%s::uuid)
            GROUP BY client.id
            ORDER BY client.updated_at DESC, client.legal_name
        """, (client_id, client_id))
        clients = list(cursor.fetchall())
        cursor.execute("""
            SELECT id::text, email, display_name, role, status, created_at, updated_at
            FROM partner_team_members ORDER BY status, display_name
        """)
        team = list(cursor.fetchall()) if principal.role in {'partner_admin', 'platform_admin'} else []
        cursor.execute("""
            SELECT auth_record.id::text, auth_record.client_id::text, client.legal_name AS client_name,
                   auth_record.product_code, auth_record.authority_name, auth_record.authority_role,
                   auth_record.authority_email, auth_record.authorized_scope, auth_record.status,
                   auth_record.valid_from, auth_record.valid_until,
                   auth_record.institutional_request_id::text AS receipt_id,
                   auth_record.created_at
            FROM partner_client_authorizations auth_record
            JOIN partner_clients client ON client.id = auth_record.client_id
              AND client.partner_organization_id = auth_record.partner_organization_id
            WHERE (%s::uuid IS NULL OR auth_record.client_id=%s::uuid)
            ORDER BY auth_record.created_at DESC
        """, (client_id, client_id))
        if principal.role == 'partner_analyst':
            for client in clients:
                for field in ('contact_name', 'contact_email', 'contact_phone', 'notes', 'approved_authorizations', 'pending_authorizations'):
                    client.pop(field, None)
        if principal.role not in {'platform_admin', 'partner_admin'}:
            counts.pop('active_team_members', None)
        if principal.role == 'partner_analyst':
            counts.pop('pending_authorizations', None)
        authorizations = list(cursor.fetchall()) if principal.role != 'partner_analyst' else []
        from .institutional_receipts import archived_receipt_ids

        archived = archived_receipt_ids([row['receipt_id'] for row in authorizations if row['receipt_id']])
        for row in authorizations:
            row['receipt_available'] = row.pop('receipt_id') in archived
        return {
            "partner": {"organization_id": principal.organization_id, "organization_name": principal.organization_name},
            "metrics": counts,
            "clients": clients,
            "team": team,
            "authorizations": authorizations,
        }


def create_partner_client(principal: AuthPrincipal, payload: PartnerClientCreateRequest) -> dict[str, object]:
    if not is_local_environment():
        raise PartnerRepositoryError('En el servidor las empresas llegan por el formulario.', 403)
    client_id = str(uuid4())
    with _partner_cursor(principal) as cursor:
        cursor.execute("""
            INSERT INTO partner_clients (
              id, partner_organization_id, legal_name, trade_name, industry, size_band,
              contact_name, contact_email, contact_phone, notes, created_by
            ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s::uuid)
            RETURNING id::text, legal_name, onboarding_status, created_at
        """, (
            client_id, principal.organization_id, payload.legal_name.strip(),
            payload.trade_name.strip() if payload.trade_name else None, payload.industry.strip(), payload.size_band,
            payload.contact_name.strip(), str(payload.contact_email).lower(), payload.contact_phone, payload.notes,
            principal.user_id,
        ))
        result = dict(cursor.fetchone())
        _audit(cursor, principal, "partner.client.created", "partner_client", client_id, {"legal_name": payload.legal_name})
        return result


def update_partner_onboarding(principal: AuthPrincipal, client_id: str, payload: PartnerOnboardingUpdateRequest) -> dict[str, object]:
    with _partner_cursor(principal) as cursor:
        cursor.execute("""
            UPDATE partner_clients SET onboarding_status = %s,
              notes = COALESCE(%s, notes), updated_at = NOW()
            WHERE id = %s::uuid RETURNING id::text, legal_name, onboarding_status, notes, updated_at
        """, (payload.status, payload.notes, client_id))
        row = cursor.fetchone()
        if not row:
            raise PartnerRepositoryError("La organizacion cliente no existe en este Partner.", 404)
        _audit(cursor, principal, "partner.onboarding.updated", "partner_client", client_id, {"status": payload.status})
        return dict(row)


def update_partner_product(principal: AuthPrincipal, client_id: str, payload: PartnerProductUpdateRequest) -> dict[str, object]:
    with _partner_cursor(principal) as cursor:
        cursor.execute("SELECT operational_organization_id FROM partner_clients WHERE id = %s::uuid", (client_id,))
        client = cursor.fetchone()
        if not client:
            raise PartnerRepositoryError("La organizacion cliente no existe en este Partner.", 404)
        if payload.status in {'active', 'trial'}:
            if not client['operational_organization_id']:
                raise PartnerRepositoryError('Primero vinculá una organización operativa desde administración de plataforma.', 409)
            cursor.execute("""SELECT 1 FROM partner_client_authorizations WHERE client_id=%s::uuid
                AND product_code=%s AND status='approved' AND valid_from <= CURRENT_DATE AND valid_until >= CURRENT_DATE""", (client_id,payload.product_code))
            if not cursor.fetchone():
                raise PartnerRepositoryError('El producto requiere una autorización aprobada y vigente.', 409)
        cursor.execute("""
            INSERT INTO partner_client_products (
              id, partner_organization_id, client_id, product_code, status,
              commercial_reference, starts_at, ends_at
            ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s)
            ON CONFLICT (partner_organization_id, client_id, product_code) DO UPDATE SET
              status = EXCLUDED.status, commercial_reference = EXCLUDED.commercial_reference,
              starts_at = EXCLUDED.starts_at, ends_at = EXCLUDED.ends_at, updated_at = NOW()
            RETURNING id::text, client_id::text, product_code, status, commercial_reference, starts_at, ends_at
        """, (str(uuid4()), principal.organization_id, client_id, payload.product_code, payload.status,
              payload.commercial_reference, payload.starts_at, payload.ends_at))
        result = dict(cursor.fetchone())
        _audit(cursor, principal, "partner.product.updated", "partner_client", client_id,
               {"product_code": payload.product_code, "status": payload.status})
        return result


def create_partner_authorization(principal: AuthPrincipal, client_id: str, payload: PartnerAuthorizationCreateRequest) -> dict[str, object]:
    authorization_id = str(uuid4())
    with _partner_cursor(principal) as cursor:
        cursor.execute("SELECT 1 FROM partner_clients WHERE id = %s::uuid", (client_id,))
        if not cursor.fetchone():
            raise PartnerRepositoryError("La organizacion cliente no existe en este Partner.", 404)
        cursor.execute("""
            INSERT INTO partner_client_authorizations (
              id, partner_organization_id, client_id, product_code, authority_name, authority_role,
              authority_email, authorized_scope, status, valid_from, valid_until, evidence_reference, recorded_by
            ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::uuid)
            RETURNING id::text, client_id::text, product_code, status, valid_from, valid_until, created_at
        """, (authorization_id, principal.organization_id, client_id, payload.product_code,
              payload.authority_name.strip(), payload.authority_role.strip(), str(payload.authority_email).lower(),
              payload.authorized_scope.strip(), payload.status, payload.valid_from, payload.valid_until,
              payload.evidence_reference, principal.user_id))
        result = dict(cursor.fetchone())
        _audit(cursor, principal, "partner.authorization.recorded", "partner_authorization", authorization_id,
               {"client_id": client_id, "product_code": payload.product_code, "status": payload.status})
        return result


def upsert_partner_team_member(principal: AuthPrincipal, payload: PartnerTeamMemberRequest) -> dict[str, object]:
    member_id = str(uuid4())
    invited_user_id = str(uuid4())
    invited_membership_id = str(uuid4())
    invited_issuer = os.getenv("HOOKLIGHT_OIDC_ISSUER", "").strip().rstrip("/") or "hooklight-local"
    with _partner_cursor(principal) as cursor:
        cursor.execute("""
            INSERT INTO partner_team_members (
              id, partner_organization_id, app_user_id, email, display_name, role, status, invited_by
            ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s::uuid)
            ON CONFLICT (partner_organization_id, email) DO UPDATE SET
              app_user_id = COALESCE(EXCLUDED.app_user_id, partner_team_members.app_user_id),
              display_name = EXCLUDED.display_name, role = EXCLUDED.role,
              status = EXCLUDED.status, updated_at = NOW()
            RETURNING id::text, email, display_name, role, status, app_user_id::text, updated_at
        """, (member_id, principal.organization_id, None, str(payload.email).lower(),
              payload.display_name.strip(), payload.role, payload.status, principal.user_id))
        result = dict(cursor.fetchone())
        cursor.execute(
            "SELECT hooklight_partner_provision_member(%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s)",
            (
                principal.user_id, invited_user_id, invited_membership_id,
                str(payload.email).lower(), payload.display_name.strip(), invited_issuer,
                payload.role, payload.status == "active",
            ),
        )
        linked_user_id = str(cursor.fetchone()["hooklight_partner_provision_member"])
        if linked_user_id == principal.user_id and (payload.status != 'active' or payload.role != principal.role):
            raise PartnerRepositoryError('No podés retirar o cambiar tu propio acceso desde esta pantalla.', 409)
        cursor.execute(
            "UPDATE partner_team_members SET app_user_id = %s::uuid WHERE id = %s::uuid",
            (linked_user_id, result["id"]),
        )
        result["app_user_id"] = linked_user_id
        if is_local_environment():
            cursor.execute("SELECT hooklight_partner_initialize_local_password(%s::uuid,%s::uuid,%s) AS ready",
                (principal.user_id, linked_user_id, hash_password(payload.initial_password.get_secret_value()) if payload.initial_password else None))
            ready = cursor.fetchone()["ready"]
            if payload.status == "active" and not ready:
                raise PartnerRepositoryError("Para activar una cuenta LOCAL nueva, indicá su contraseña inicial de al menos 12 caracteres.", 409)
        elif payload.initial_password:
            raise PartnerRepositoryError("Produccion usa OIDC; no acepta contraseñas LOCAL.", 409)
        _audit(cursor, principal, "partner.team.updated", "partner_team_member", result["id"],
               {"role": payload.role, "status": payload.status})
        return result


def link_partner_organization(principal: AuthPrincipal, client_id: str, organization_id: str) -> dict:
    if principal.role != 'platform_admin':
        raise PartnerRepositoryError('La vinculación requiere administración de plataforma.', 403)
    with _partner_cursor(principal) as cursor:
        cursor.execute('SELECT operational_organization_id FROM partner_clients WHERE id=%s::uuid FOR UPDATE', (client_id,))
        client = cursor.fetchone()
        if not client:
            raise PartnerRepositoryError('El cliente no existe en este Partner.', 404)
        if client['operational_organization_id'] and str(client['operational_organization_id']) != organization_id:
            raise PartnerRepositoryError('El cliente ya está vinculado. No se reasignan datos entre organizaciones.', 409)
        # The platform administrator may choose an existing organization, but
        # Partner queries retain their original RLS scope and do not gain access.
        cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (organization_id,))
        cursor.execute('SELECT name FROM organizations WHERE id=%s::uuid', (organization_id,))
        organization = cursor.fetchone()
        if not organization:
            raise PartnerRepositoryError('La organización operativa no existe.', 404)
        cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (principal.organization_id,))
        cursor.execute('SELECT 1 FROM partner_clients WHERE operational_organization_id=%s::uuid AND id<>%s::uuid', (organization_id,client_id))
        if cursor.fetchone():
            raise PartnerRepositoryError('La organización ya está vinculada a otro cliente.', 409)
        cursor.execute('UPDATE partner_clients SET operational_organization_id=%s::uuid,updated_at=NOW() WHERE id=%s::uuid', (organization_id,client_id))
        _audit(cursor, principal, 'partner.organization.linked', 'partner_client',client_id,{'organization_id':organization_id})
        return {'operational_organization_id':organization_id,'organization_name':organization['name']}


def _audit(cursor, principal: AuthPrincipal, action: str, resource_type: str, resource_id: str, details: dict[str, object]) -> None:
    cursor.execute("""
        INSERT INTO partner_audit_logs (
          id, partner_organization_id, actor_user_id, actor_email, actor_role,
          action, resource_type, resource_id, details
        ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s::uuid, %s::jsonb)
    """, (str(uuid4()), principal.organization_id, principal.user_id, principal.email, principal.role,
          action, resource_type, resource_id, json.dumps(details)))


@contextmanager
def _partner_cursor(principal: AuthPrincipal):
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise PartnerRepositoryError("La base de datos de Partner no está configurada.")
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("""SELECT set_config('hooklight.organization_id', %s, true),
                    set_config('hooklight.actor_user_id', %s, true), set_config('hooklight.token_kind', %s, true)""",
                    (principal.organization_id or '', principal.user_id or '', principal.token_kind))
                yield cursor
    except PartnerRepositoryError:
        raise
    except Exception as exc:
        code = getattr(exc, 'sqlstate', None)
        if code == 'P0002':
            raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404) from exc
        conflicts = {
            '23505': 'Ya existe un registro con esos datos o con la misma clave de solicitud.',
            '40001': 'Otra operación modificó el registro. Actualizá y volvé a intentar.',
            '23514': 'Revisá las fechas, la vigencia y los datos de la solicitud.',
        }
        if code in conflicts:
            raise PartnerRepositoryError(conflicts[code], 409) from exc
        if code == "42501":
            raise PartnerRepositoryError(
                "La cuenta de Partner no tiene permiso para realizar esta operación.", 403
            ) from exc
        raise PartnerRepositoryError("No se pudo completar la operación de Partner para la organización autenticada.") from exc
