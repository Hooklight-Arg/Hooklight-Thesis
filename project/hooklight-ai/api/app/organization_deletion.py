"""Permanent deletion, with current PostgreSQL authority and a timed signed confirmation."""
import time
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from .auth import require_operator_read_access
from .canonical_reads import read_cursor
from .organization_directory import command_cursor, _sign, _verify
from .organization_reviews import administrator
from .operator_repository import OperatorRepositoryError

router=APIRouter(prefix='/v1/operator/organizations',tags=['organization-deletion'])

class Confirmation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirmation_token:str=Field(min_length=40,max_length=5000)
    consequences_accepted:StrictBool

def result(call):
    try:return call()
    except OperatorRepositoryError as e:raise HTTPException(e.status_code,str(e)) from e

def prepare(principal,oid):
    principal=administrator(principal)
    with read_cursor(principal,'global') as c:
        c.execute('''SELECT o.id::text,o.name,NOT coalesce((SELECT hooklight_platform_role(%s::uuid)='platform_admin'),false) AS protected
          FROM organizations o WHERE o.id=%s''',(principal.user_id,oid))
        org=c.fetchone()
        if not org:raise OperatorRepositoryError('La organización ya no está disponible.',status_code=404)
        from .local_admin_bootstrap import INTERNAL_ORGANIZATION_ID
        if org['protected'] or str(oid)==str(INTERNAL_ORGANIZATION_ID):
            raise OperatorRepositoryError('La organización de administración de la plataforma no se puede eliminar.',status_code=409)
    now=time.time()
    return dict(organization_id=str(oid),organization_name=org['name'],hold_seconds=2,
      confirmation_token=_sign(dict(version=1,actor=principal.user_id,action='permanent_delete',
       organization_id=str(oid),name=org['name'],not_before=now+2,expires=now+300)))

def execute(principal,oid,body):
    principal=administrator(principal)
    if body.consequences_accepted is not True:
        raise OperatorRepositoryError('Confirmá que entendés las consecuencias.',status_code=422)
    signed=_verify(body.confirmation_token,principal)
    now=time.time()
    if signed.get('action')!='permanent_delete' or signed.get('organization_id')!=str(oid) or not signed.get('not_before',now+1)<=now<=signed.get('expires',0):
        raise OperatorRepositoryError('La confirmación no está vigente. Volvé a abrirla y mantené presionado el botón.',status_code=422)
    from .auth import global_operator_context
    new_context=global_operator_context(principal).model_dump(mode='json')
    with command_cursor(principal) as c:
        try:
            c.execute('SELECT hooklight_delete_organization(%s::uuid,%s::uuid,%s) AS result',
              (principal.user_id,str(oid),signed['name']))
            answer=c.fetchone()['result']
        except Exception as e:
            code={'P0002':404,'22023':409,'40001':409,'42501':403}.get(getattr(e,'sqlstate',None))
            if code:raise OperatorRepositoryError('La organización cambió o tu autoridad ya no está disponible. No se confirmó la eliminación.',status_code=code) from e
            raise
    answer['global_context']=new_context
    return answer

@router.post('/{oid}/permanent-deletion/prepare')
def prepare_deletion(oid:UUID,principal=Depends(require_operator_read_access)):
    return result(lambda:prepare(principal,oid))

@router.delete('/{oid}/permanent-deletion')
def delete_organization(oid:UUID,body:Confirmation,principal=Depends(require_operator_read_access)):
    return result(lambda:execute(principal,oid,body))
