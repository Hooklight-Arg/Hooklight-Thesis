"""B12 HTTP contracts. UI/context navigation belongs to B13/B14."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .auth import AuthPrincipal, require_operator_read_access, global_operator_context
from .models import OIDCExchangeResponse
from .operator_repository import OperatorRepositoryError
from . import canonical_reads as reads
from .final_report import FinalReportError

router = APIRouter()
Scope = Literal['global','organization']
Classification = Literal['operational','demo','qa','live_test','unclassified']


def result(call):
    try:
        return call()
    except (OperatorRepositoryError,FinalReportError) as exc:
        raise HTTPException(status_code=exc.status_code,detail=str(exc)) from exc


def filters(scope: Scope = 'organization', include_tests: bool = False, include_archived: bool = False,
            classification: Classification | None = None, organization_id: UUID | None = None,
            campaign_id: str | None = Query(None,max_length=240), email_id: UUID | None = None):
    return dict(scope=scope,include_tests=include_tests,include_archived=include_archived,
                classification=classification,organization_id=organization_id,campaign_id=campaign_id,email_id=email_id)


def pagination(limit: int = Query(50,ge=1,le=100), cursor: str | None = Query(None,max_length=4096)):
    return dict(limit=limit,cursor=cursor)


def list_filters(search: str = Query('',max_length=160), state: str | None = Query(None,max_length=40)):
    return dict(search=search,state=state)


@router.post('/v1/auth/context/global', response_model=OIDCExchangeResponse)
def global_context(principal: AuthPrincipal = Depends(require_operator_read_access)):
    return global_operator_context(principal)


@router.get('/v1/operator/resources/context')
def context(scope: Scope = 'organization', principal: AuthPrincipal = Depends(require_operator_read_access)):
    def load():
        with reads.read_cursor(principal,scope):
            return {'scope':scope,'organization_id':None if scope=='global' else principal.organization_id,
                    'organization_name':None if scope=='global' else principal.organization_name,
                    'role':principal.role,'global_available':principal.role=='platform_admin',
                    'global_writes':False,'content_available':principal.role in reads.INTERNAL_ROLES}
    return result(load)


@router.get('/v1/operator/resources/summary')
def summary(options: dict = Depends(filters),principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.summary(principal,**options))


@router.get('/v1/operator/resources/search')
def search(options: dict = Depends(filters),page: dict = Depends(pagination),
           search: str = Query(...,min_length=1,max_length=160),
           principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.list_resources(principal,search=search,**options,**page))


@router.get('/v1/operator/resources/activity')
def activity(options: dict = Depends(filters),page: dict = Depends(pagination),
             principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.activity(principal,**options,**page))


@router.get('/v1/operator/resources/pending')
def pending(options: dict = Depends(filters),page: dict = Depends(pagination),
            kind: Literal['intake','revision','campaign'] | None = None,
            reason: Literal['intake_review','editorial_review_pending','live_test_attention'] | None = None,
            include_requests: bool = False,
            principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.pending(principal,kind=kind,reason=reason,include_requests=include_requests,**options,**page))


@router.get('/v1/operator/resources/organizations')
def organizations(options: dict = Depends(filters),page: dict = Depends(pagination),
                  query: dict = Depends(list_filters),principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.list_resources(principal,kind='organization',**options,**page,**query))


@router.get('/v1/operator/resources/campaigns')
def campaigns(options: dict = Depends(filters),page: dict = Depends(pagination),
              query: dict = Depends(list_filters),principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.list_resources(principal,kind='campaign',**options,**page,**query))


@router.get('/v1/operator/resources/emails')
def emails(options: dict = Depends(filters),page: dict = Depends(pagination),
           query: dict = Depends(list_filters),principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.list_resources(principal,kind='email',**options,**page,**query))


@router.get('/v1/operator/resources/revisions')
def revisions(options: dict = Depends(filters),page: dict = Depends(pagination),
              query: dict = Depends(list_filters),principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.list_resources(principal,kind='revision',**options,**page,**query))


@router.get('/v1/operator/resources/organizations/{organization_id}')
def organization(organization_id: UUID,scope: Scope = 'organization',
                 principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.detail(principal,'organization',organization_id,scope=scope))


@router.get('/v1/operator/resources/campaigns/{campaign_id}')
def campaign(campaign_id: str,scope: Scope = 'organization',organization_id: UUID | None = None,
             metrics: bool = False,principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.detail(principal,'campaign',campaign_id,scope=scope,
                  organization_id=organization_id,metrics=metrics))


@router.get('/v1/operator/resources/emails/{email_id}')
def email(email_id: UUID,scope: Scope = 'organization',organization_id: UUID | None = None,
          campaign_id: str | None = None, metrics: bool = False,
          principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.detail(principal,'email',email_id,scope=scope,
                  organization_id=organization_id,campaign_id=campaign_id,metrics=metrics))


@router.get('/v1/operator/resources/revisions/{revision_id}')
def revision(revision_id: UUID,scope: Scope = 'organization',organization_id: UUID | None = None,
             campaign_id: str | None = None,email_id: UUID | None = None,metrics: bool = False,
             principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.detail(principal,'revision',revision_id,scope=scope,
                  organization_id=organization_id,campaign_id=campaign_id,email_id=email_id,metrics=metrics))


@router.get('/v1/operator/resources/intakes/{intake_id}')
def intake(intake_id: UUID,scope: Scope = 'organization',organization_id: UUID | None = None,
           principal: AuthPrincipal = Depends(require_operator_read_access)):
    return result(lambda: reads.intake_detail(principal,intake_id,scope=scope,organization_id=organization_id))


@router.get('/v1/operator/resources/campaigns/{campaign_id}/report.pdf')
def report(campaign_id: str,scope: Scope = 'organization',organization_id: UUID | None = None,
           principal: AuthPrincipal = Depends(require_operator_read_access)):
    content=result(lambda: reads.report(principal,campaign_id,scope=scope,organization_id=organization_id))
    return Response(content,media_type='application/pdf')


# B01 hierarchy aliases use the exact same resolver/identity as direct access.
@router.get('/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}')
def owned_campaign(organization_id: UUID,campaign_id: str,scope: Scope = 'organization',metrics: bool = False,
                   principal: AuthPrincipal = Depends(require_operator_read_access)):
    return campaign(campaign_id,scope,organization_id,metrics,principal)


@router.get('/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}/emails/{email_id}')
def owned_email(organization_id: UUID,campaign_id: str,email_id: UUID,scope: Scope = 'organization',
                metrics: bool = False,principal: AuthPrincipal = Depends(require_operator_read_access)):
    return email(email_id,scope,organization_id,campaign_id,metrics,principal)


@router.get('/v1/operator/organizations/{organization_id}/campaigns/{campaign_id}/emails/{email_id}/revisions/{revision_id}')
def owned_revision(organization_id: UUID,campaign_id: str,email_id: UUID,revision_id: UUID,
                   scope: Scope = 'organization',metrics: bool = False,
                   principal: AuthPrincipal = Depends(require_operator_read_access)):
    return revision(revision_id,scope,organization_id,campaign_id,email_id,metrics,principal)
