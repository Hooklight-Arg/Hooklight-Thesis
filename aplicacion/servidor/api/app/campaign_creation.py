"""B03: explicit contextual creation. No organization factory or execution effects."""
from .admin_audit import system_connect as audited_connect
import unicodedata
from contextlib import nullcontext
from uuid import UUID, uuid5

from pydantic import Field, field_validator, model_validator, model_serializer

from .domain_commands import COMMANDS, CreateCampaignRequest
from .domain_contracts import Contract, document_hash
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor
from .runtime_config import hooklight_mode, is_local_environment


class _LegacyOrganizationInput(Contract):
    name: str
    industry: str
    idempotency_key: UUID


class OrganizationCreateInput(Contract):
    locality: str | None = Field(default=None,min_length=1,max_length=120,strict=True)
    name: str = Field(min_length=1, max_length=240, strict=True)
    industry: str = Field(default='Sin informar', min_length=1, max_length=240, strict=True)
    idempotency_key: UUID
    country: str | None = Field(default=None,min_length=1,max_length=80,strict=True)
    province: str | None = Field(default=None,min_length=1,max_length=120,strict=True)
    department: str | None = Field(default=None,min_length=1,max_length=120,strict=True)
    logo_data_url: str | None = None

    @field_validator('name','industry', mode='before')
    @classmethod
    def visible_text(cls, value):
        from .campaign_emails import human_text
        return human_text(value)

    @field_validator('country','province','department','locality',mode='before')
    @classmethod
    def location_text(cls,value):
        from .campaign_emails import human_text
        return None if value is None else human_text(value)

    @field_validator('logo_data_url')
    @classmethod
    def logo(cls,value):
        from .organization_logos import normalize_logo
        return normalize_logo(value)

    @model_validator(mode='after')
    def complete_profile(self):
        # Existing command receipts remain replayable. New profile submissions
        # must contain the complete, consistent country/province/locality chain.
        if any(value is not None for value in (self.country,self.province,self.department,self.locality,self.logo_data_url)):
            from .organization_form import organization_form_options
            locations=organization_form_options()['locations']
            if not all((self.country,self.province,self.department)) or self.industry=='Sin informar':
                raise ValueError('Completá nombre, sector, país, provincia y localidad.')
            if self.country not in locations or self.province not in locations[self.country] or self.department not in locations[self.country][self.province]:
                raise ValueError('Seleccioná una localidad que corresponda al país y la provincia.')
        return self

    @model_serializer(mode='wrap')
    def historical_receipts(self,handler):
        data=handler(self)
        if self.locality is None:data.pop('locality',None)
        return data


def create_manual_organization(principal, payload):
    if principal.role != 'platform_admin' or principal.token_kind != 'user':
        raise OperatorRepositoryError('El alta requiere un administrador humano.',status_code=403)
    if not is_local_environment():
        raise OperatorRepositoryError('En el servidor las empresas llegan por el formulario.', status_code=403)
    import os
    import psycopg
    # Keep the original digest for pre-profile retries.
    legacy=payload.country is None
    digest_payload=_LegacyOrganizationInput(**payload.model_dump(exclude={'country','province','department','locality','logo_data_url'})) if legacy else payload
    digest=document_hash('create_organization',digest_payload)
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as connection:
            connection.execute('SET LOCAL ROLE hooklight_rls_runtime')
            connection.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.command','create_organization',true),set_config('hooklight.token_kind',%s,true)",
                               (principal.user_id,principal.token_kind))
            args=(principal.user_id,str(payload.idempotency_key),digest,payload.name,payload.industry)
            if legacy:
                return connection.execute('SELECT hooklight_create_manual_organization(%s::uuid,%s::uuid,%s,%s,%s)',args).fetchone()[0]
            result=connection.execute('SELECT hooklight_create_manual_organization_profile(%s::uuid,%s::uuid,%s,%s,%s,%s,%s,%s,%s)',
                (*args,payload.country,payload.province,payload.department,payload.logo_data_url)).fetchone()[0]
            if payload.locality is not None:
                result['organization']=connection.execute('SELECT hooklight_complete_manual_site(%s,%s,%s,%s)',
                    (principal.user_id,payload.idempotency_key,payload.locality,digest)).fetchone()[0]
            return result
    except Exception as exc:
        code=getattr(exc,'sqlstate',None)
        status={'42501':403,'23505':409,'40001':409,'22023':422}.get(code,503)
        message='Ya existe una organización con ese nombre. Revisá la existente.' if code=='23505' else 'No se pudo crear la organización; revisá el permiso o reintentá la misma operación.'
        raise OperatorRepositoryError(message,status_code=status) from exc


class CampaignCreateInput(Contract):
    name: str = Field(min_length=1, max_length=240, strict=True)
    authorization_id: UUID
    idempotency_key: UUID

    @field_validator("name", mode="before")
    @classmethod
    def human_name(cls, value):
        if not isinstance(value, str):
            raise ValueError("Escribí un nombre para la campaña.")
        value = value.strip()
        if not value or any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("Escribí un nombre visible sin caracteres de control.")
        return value


def _scope(principal, organization_id, *, manage=False):
    roles = COMMANDS["create_campaign"].roles if manage else {"platform_admin", "campaign_manager", "approver", "analyst"}
    if principal.role not in roles or str(organization_id) != principal.organization_id:
        raise OperatorRepositoryError("Seleccioná una organización autorizada para esta acción.", status_code=403)


def _organization(cursor, organization_id):
    cursor.execute("SELECT id::text, name FROM organizations WHERE id=%s::uuid", (str(organization_id),))
    result = cursor.fetchone()
    if result is None:
        raise OperatorRepositoryError("La organización ya no está disponible.", status_code=404)
    return result


# Consent is selected by the operator, never inferred from the organization name.
# Existing intake id == authorization id is the legacy relationship, not a new intake.
AUTHORIZATIONS = """
    SELECT a.id::text, a.authority_first_name, a.authority_last_name,
           a.allowed_start_date, a.allowed_end_date, a.authorized_scope,
           a.authorized_brand_names, a.notes,
           i.id::text AS intake_submission_id,COALESCE(i.payload->>'campaign_difficulty','media') AS difficulty
    FROM organization_authorizations a
    LEFT JOIN intake_submissions i ON i.id=a.id AND i.organization_id=a.organization_id
    WHERE a.organization_id=%s::uuid AND a.authorization_confirmed
      AND a.accepts_no_real_credentials AND a.accepts_educational_use
      AND a.accepts_aggregate_reporting AND a.accepts_data_minimization
      AND a.authorized_scope='simulacion_controlada_de_phishing'
      AND a.allowed_start_date IS NOT NULL AND a.allowed_end_date >= CURRENT_TIMESTAMP
      AND a.allowed_end_date >= a.allowed_start_date
      AND (i.id IS NULL OR i.operator_review_status='approved')
"""


def campaign_creation_options(principal, organization_id):
    _scope(principal, organization_id, manage=True)
    with _organization_cursor(principal, read_only=True) as cursor:
        organization = _organization(cursor, organization_id)
        cursor.execute(AUTHORIZATIONS + " ORDER BY a.allowed_end_date, a.id", (str(organization_id),))
        authorizations = list(cursor.fetchall())
        availability = {'code': 'ready'}
        if not authorizations:
            cursor.execute('''SELECT count(*) AS total,
                count(*) FILTER(WHERE a.authorization_confirmed) AS confirmed,
                count(*) FILTER(WHERE a.allowed_end_date<CURRENT_TIMESTAMP) AS expired,
                max(a.allowed_end_date) AS latest_end,
                count(*) FILTER(WHERE i.operator_review_status IS NOT NULL AND i.operator_review_status<>'approved') AS unreviewed
                FROM organization_authorizations a LEFT JOIN intake_submissions i
                  ON i.id=a.id AND i.organization_id=a.organization_id
                WHERE a.organization_id=%s::uuid''', (str(organization_id),))
            facts = cursor.fetchone()
            code = ('missing' if not facts['total'] else 'expired' if facts['expired']==facts['total']
                    else 'review_required' if facts['unreviewed'] else 'unavailable')
            availability = {'code': code, 'latest_end': facts['latest_end'] if code=='expired' else None,
                            'renewal_available': bool(facts['confirmed'])}
        return {"organization": organization, "authorizations": authorizations, 'authorization_availability': availability}


def list_context_campaigns(principal, organization_id, *, limit=50, offset=0):
    _scope(principal, organization_id)
    with _organization_cursor(principal) as cursor:
        organization = _organization(cursor, organization_id)
        cursor.execute("""SELECT id, name, status, is_active, created_at,
            organization_id::text, start_date, end_date FROM campaigns
            WHERE organization_id=%s::uuid ORDER BY created_at DESC, id LIMIT %s OFFSET %s""",
                       (str(organization_id), limit + 1, offset))
        rows = list(cursor.fetchall())
        return {"organization": organization, "items": rows[:limit], "has_more": len(rows) > limit,
                "limit": limit, "offset": offset}


def create_context_campaign(principal, organization_id, payload: CampaignCreateInput, *, _cursor=None):
    _scope(principal, organization_id, manage=_cursor is None)
    # Adapt the public form to B01: IDs/context/version are owned by the server.
    command = CreateCampaignRequest(
        organization_id=organization_id,
        campaign_id=str(uuid5(UUID(str(organization_id)), str(payload.idempotency_key))),
        expected_version=1, **payload.model_dump(),
    )
    digest = document_hash("create_campaign", command)
    with (nullcontext(_cursor) if _cursor is not None else _organization_cursor(principal)) as cursor:
        _organization(cursor, organization_id)
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                       (f"b03:{organization_id}:{payload.idempotency_key}",))
        cursor.execute("""SELECT r.request_hash, r.actor_user_id::text, c.id, c.name,
            c.organization_id::text, c.authorization_id::text, c.status, c.is_active
            FROM campaign_creation_requests r JOIN campaigns c ON c.id=r.campaign_id
            WHERE r.organization_id=%s::uuid AND r.idempotency_key=%s::uuid""",
                       (str(organization_id), str(payload.idempotency_key)))
        previous = cursor.fetchone()
        if previous:
            if previous.pop("request_hash") != digest or previous.pop("actor_user_id") != principal.user_id:
                raise OperatorRepositoryError("Este intento ya se usó con otros datos. Revisá la campaña creada.", status_code=409)
            return {"campaign": previous, "replayed": True}
        # Lock consent while checking it and inserting the draft in the same transaction.
        cursor.execute("SELECT id FROM organization_authorizations WHERE id=%s::uuid FOR SHARE",
                       (str(payload.authorization_id),))
        if cursor.fetchone() is None:
            raise OperatorRepositoryError("La autorización no está disponible en esta organización.", status_code=404)
        cursor.execute("SELECT id FROM intake_submissions WHERE id=%s::uuid FOR SHARE", (str(payload.authorization_id),))
        cursor.execute(AUTHORIZATIONS + " AND a.id=%s::uuid", (str(organization_id), str(payload.authorization_id)))
        consent = cursor.fetchone()
        if consent is None:
            raise OperatorRepositoryError("Elegí una autorización institucional vigente y aprobada para esta organización.", status_code=409)
        cursor.execute("""INSERT INTO campaigns (id,name,organization_id,authorization_id,
            start_date,end_date,campaign_goal,difficulty,status,is_active,activation_status,tracking_status,execution_mode)
            VALUES (%s,%s,%s::uuid,%s::uuid,%s,%s,%s,%s,'draft',false,'pending','pending',%s)
            RETURNING id,name,organization_id::text,authorization_id::text,status,is_active""",
                       (command.campaign_id, command.name, str(organization_id), str(command.authorization_id),
                        consent["allowed_start_date"], consent["allowed_end_date"], consent["notes"],consent.get('difficulty','media'),hooklight_mode()))
        campaign = cursor.fetchone()
        cursor.execute("""INSERT INTO campaign_creation_requests
            (organization_id,idempotency_key,actor_user_id,request_hash,campaign_id,authorization_id,intake_submission_id)
            VALUES (%s::uuid,%s::uuid,%s::uuid,%s,%s,%s::uuid,%s::uuid)""",
                       (str(organization_id), str(command.idempotency_key), principal.user_id, digest,
                        command.campaign_id, str(command.authorization_id), consent["intake_submission_id"]))
        _audit(cursor, principal, "campaign_created", "campaign", command.campaign_id,
               {"authorization_id": str(command.authorization_id), "intake_submission_id": consent["intake_submission_id"]})
        return {"campaign": campaign, "replayed": False}
