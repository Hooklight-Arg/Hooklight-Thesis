"""Authorized site detail and compatible Grafana view resolution."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from .auth import require_operator_read_access
from .canonical_reads import read_cursor
from .operator_repository import OperatorRepositoryError

router=APIRouter(prefix='/v1/operator/organizations',tags=['organization-sites'])


@router.get('/{organization_id}/sites')
def list_sites(organization_id:UUID,principal=Depends(require_operator_read_access)):
    if principal.role!='platform_admin' or principal.token_kind!='user':
        raise HTTPException(status_code=403,detail='El detalle requiere un administrador humano.')
    try:
        with read_cursor(principal,'global') as cursor:
            cursor.execute('''SELECT o.id FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id
                WHERE o.id=%s AND m.deleted_at IS NULL AND m.purged_at IS NULL''',(organization_id,))
            if cursor.fetchone() is None:raise HTTPException(status_code=404,detail='Organización no disponible.')
            cursor.execute('SELECT id::text,name,country,province,department,locality,is_default,legacy_incomplete,lat,lon,coordinates_precision FROM organization_sites_geo WHERE organization_id=%s ORDER BY is_default DESC,name,id',(organization_id,))
            rows=cursor.fetchall()
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code,detail=str(exc)) from exc
    return {'organization_id':str(organization_id),'items':rows,'count':len(rows),
            'dashboard_uid':'hooklight-organization-multi' if len(rows)>1 else 'hooklight-organization-single'}
