"""Persisted human administrative decisions; no classification or send changes."""
from dataclasses import replace
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .auth import require_operator_read_access
from .canonical_reads import read_cursor
from .organization_directory import command_cursor
from .operator_repository import OperatorRepositoryError

router = APIRouter(prefix='/v1/operator/organizations', tags=['organization-review'])


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    expected_version: int = Field(ge=1)
    decision: Literal['approved', 'correction_requested', 'rejected']
    reason: str = Field(min_length=10, max_length=1000)


def administrator(principal):
    if principal.role != 'platform_admin' or principal.token_kind != 'user':
        raise OperatorRepositoryError('La revisión requiere un administrador humano.', status_code=403)
    # Administrative review always checks current authority in the database.
    return replace(principal, organization_id=None, organization_name=None)


def load_review(principal, organization_id):
    principal = administrator(principal)
    with read_cursor(principal, 'global') as cur:
        cur.execute('''SELECT r.*,o.name AS organization_name,o.industry,o.employee_count_estimate
            FROM organization_reviews r JOIN organizations o ON o.id=r.organization_id
            LEFT JOIN organization_classifications m ON m.organization_id=o.id
            WHERE o.id=%s AND m.deleted_at IS NULL AND m.purged_at IS NULL''', (organization_id,))
        row = cur.fetchone()
        if row is None:
            raise OperatorRepositoryError('Organización no disponible.', status_code=404)
        cur.execute('''SELECT h.* FROM organization_review_history h
            WHERE organization_id=%s ORDER BY version DESC''', (organization_id,))
        history = [dict(item) for item in cur.fetchall()]
        cur.execute('''SELECT name,country,province,department,locality FROM organization_sites
            WHERE organization_id=%s ORDER BY is_default DESC,name,id''', (organization_id,))
        return {**dict(row), 'history': history, 'sites': [dict(item) for item in cur.fetchall()]}


def decide(principal, organization_id, payload):
    with command_cursor(administrator(principal)) as cur:
        try:
            cur.execute('SELECT hooklight_review_organization(%s::uuid,%s::uuid,%s,%s,%s) AS review',
                        (principal.user_id, str(organization_id), payload.expected_version, payload.decision, payload.reason))
            return cur.fetchone()['review']
        except Exception as exc:
            code = {'42501':403, '40001':409, 'P0002':404, '22023':422}.get(getattr(exc, 'sqlstate', None))
            if code:
                raise OperatorRepositoryError('La revisión no se guardó. Verificá el permiso y actualizá la organización antes de decidir.', status_code=code) from exc
            raise


def result(call):
    try:
        return call()
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get('/{organization_id}/review')
def get_review(organization_id: UUID, principal=Depends(require_operator_read_access)):
    return result(lambda: load_review(principal, organization_id))


@router.post('/{organization_id}/review')
def post_review(organization_id: UUID, body: ReviewDecision, principal=Depends(require_operator_read_access)):
    return result(lambda: decide(principal, organization_id, body))
