"""B13.2 visible metadata only; exact ownership, optimistic write and audit retry."""
from uuid import UUID
from pydantic import Field, field_validator
from .campaign_emails import human_text
from .domain_contracts import Contract, document_hash
from .operator_repository import OperatorRepositoryError, _organization_cursor, _audit


class ResourceRenameInput(Contract):
    name: str = Field(min_length=1, max_length=240, strict=True)
    expected_name: str = Field(min_length=1, strict=True)
    idempotency_key: UUID
    _name = field_validator('name', mode='before')(human_text)


def rename_resource(principal, kind, identity, payload):
    if (principal.token_kind != 'user' or not principal.organization_id
            or principal.role not in ({'platform_admin'} if kind == 'organization' else {'platform_admin','campaign_manager'})):
        raise OperatorRepositoryError('No tenés permiso para editar este nombre.', status_code=403)
    if kind not in {'organization','campaign'}:
        raise OperatorRepositoryError('Recurso no disponible.', status_code=404)
    if kind == 'organization' and str(identity) != principal.organization_id:
        raise OperatorRepositoryError('Organización no disponible en este contexto.', status_code=404)
    class RenameCommand(ResourceRenameInput):
        organization_id: UUID
        identity: str
    command=RenameCommand(organization_id=principal.organization_id,identity=str(identity),**payload.model_dump())
    digest = document_hash('rename_'+kind, command)
    with _organization_cursor(principal) as cursor:
        cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(principal.user_id,))
        cursor.execute('SELECT hooklight_read_authority(%s::uuid,%s) AS allowed',(principal.organization_id,principal.role))
        if not cursor.fetchone()['allowed']:
            raise OperatorRepositoryError('El permiso fue revocado.', status_code=403)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                       (f'names:{principal.organization_id}:{kind}:{identity}',))
        cursor.execute('''SELECT details FROM security_audit_logs WHERE actor_user_id=%s::uuid
            AND action=%s AND resource_id=%s AND details->>'idempotency_key'=%s ORDER BY occurred_at DESC LIMIT 1''',
            (principal.user_id,'rename_'+kind,str(identity),str(payload.idempotency_key)))
        previous = cursor.fetchone()
        if previous:
            if previous['details']['request_hash'] != digest:
                raise OperatorRepositoryError('Este intento ya se usó con otro nombre.',status_code=409)
            return {'id':str(identity),'name':previous['details']['name'],'replayed':True}
        if kind == 'organization':
            cursor.execute('SELECT name FROM organizations WHERE id=%s::uuid FOR UPDATE',(str(identity),))
        else:
            cursor.execute('SELECT name FROM campaigns WHERE id=%s AND organization_id=%s::uuid FOR UPDATE',
                           (str(identity),principal.organization_id))
        row=cursor.fetchone()
        if row is None:
            raise OperatorRepositoryError('Recurso inexistente en esta organización.',status_code=404)
        if row['name'] != payload.expected_name:
            raise OperatorRepositoryError('El nombre cambió. Actualizá antes de editar.',status_code=409)
        if kind == 'organization':
            cursor.execute('UPDATE organizations SET name=%s WHERE id=%s::uuid',(payload.name,str(identity)))
        else:
            cursor.execute('UPDATE campaigns SET name=%s WHERE id=%s AND organization_id=%s::uuid',
                           (payload.name,str(identity),principal.organization_id))
        _audit(cursor,principal,'rename_'+kind,kind,str(identity),{'previous_name':row['name'],
            'name':payload.name,'idempotency_key':str(payload.idempotency_key),'request_hash':digest,
            **({'campaign_id':str(identity)} if kind=='campaign' else {})})
        return {'id':str(identity),'name':payload.name,'replayed':False}
