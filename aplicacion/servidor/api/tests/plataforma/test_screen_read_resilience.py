"""Regression: read capability matches the mutation guard, including legacy modes."""
from contextlib import contextmanager
from io import BytesIO
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.campaign_emails import email_changes_allowed, _campaign
from app.operator_repository import OperatorRepositoryError
from app.main import app, STATIC_DIR


@pytest.mark.parametrize('detail,status,mode,active,closed,deliveries,allowed', [
    (False,'draft','local_safe',False,None,False,True),
    (False,'draft','local_safe',False,None,True,False),
    (False,'draft','local_safe',True,None,False,False),
    (False,'scheduled','local_safe',False,None,False,False),
    (False,'running','local_live_test',True,None,True,False),
    (True,'scheduled','local_safe',True,None,True,True),
    (True,'running','local_safe',True,None,True,True),
    (True,'approved','local_safe',False,None,False,True),
    (True,'scheduled','local_live_test',False,None,False,False),
    (True,'completed','local_safe',False,None,False,False),
    (True,'cancelled','local_safe',False,None,False,False),
    (True,'draft','local_safe',False,'closed',False,False),
])
def test_capability_and_write_guard_agree(monkeypatch,detail,status,mode,active,closed,deliveries,allowed):
    monkeypatch.setenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED',str(detail).lower())
    campaign=dict(id='example',status=status,execution_mode=mode,is_active=active,results_closed_at=closed)
    class Cursor:
        def execute(self,sql,params):self.sql=sql
        def fetchone(self):return campaign if 'FROM campaigns' in self.sql else {'exists':deliveries}
    cursor=Cursor()
    assert email_changes_allowed(cursor,campaign) is allowed
    if allowed:assert _campaign(cursor,'example',editable=True)==campaign
    else:
        with pytest.raises(OperatorRepositoryError) as error:_campaign(cursor,'example',editable=True)
        assert error.value.status_code==409


@pytest.mark.parametrize('role,allowed',[('platform_admin',True),('campaign_manager',True),('approver',False)])
def test_read_recipients_exposes_server_capability_without_preview(monkeypatch,role,allowed):
    import app.campaign_recipients as recipients
    @contextmanager
    def cursor(_):yield object()
    monkeypatch.setattr(recipients,'_organization_cursor',cursor)
    monkeypatch.setattr(recipients,'_campaign',lambda *a,**k:{'id':'example'})
    monkeypatch.setattr(recipients,'_email',lambda *a:{'email_id':'example'})
    monkeypatch.setattr(recipients,'email_changes_allowed',lambda *a:True)
    monkeypatch.setattr(recipients,'current_set',lambda *a:None)
    monkeypatch.setattr(recipients,'authorized_rows',lambda *a:[])
    result=recipients.load_email_recipients(SimpleNamespace(role=role),'example','example')
    assert result['editable'] is allowed
    assert result['can_review_references'] is (role == 'approver')
    assert result['recipient_set'] is None
    assert result['execution_enabled'] is False


def test_unapproved_roster_blocks_edit_but_keeps_recipient_read(monkeypatch):
    import app.campaign_recipients as recipients
    @contextmanager
    def cursor(_):yield object()
    monkeypatch.setattr(recipients,'_organization_cursor',cursor)
    monkeypatch.setattr(recipients,'_campaign',lambda *a,**k:{'id':'example'})
    monkeypatch.setattr(recipients,'_email',lambda *a:{'email_id':'example'})
    monkeypatch.setattr(recipients,'email_changes_allowed',lambda *a:True)
    monkeypatch.setattr(recipients,'current_set',lambda *a:None)
    def blocked(*_):raise OperatorRepositoryError('Falta aprobar la solicitud.',status_code=409)
    monkeypatch.setattr(recipients,'authorized_rows',blocked)
    result=recipients.load_email_recipients(SimpleNamespace(role='platform_admin'),'example','example')
    assert result['editable'] is False
    assert result['edit_block_reason']=='Falta aprobar la solicitud.'
    assert result['recipient_set'] is None


def test_favicon_and_page_links():
    response=TestClient(app).get('/favicon.ico')
    assert response.status_code==200
    assert response.headers['content-type']=='image/x-icon'
    assert response.content[:4]==b'\x00\x00\x01\x00'
    image_count=int.from_bytes(response.content[4:6],'little')
    assert image_count>=1
    with Image.open(BytesIO(response.content)) as icon:
        assert icon.format=='ICO'
        sizes=icon.ico.sizes()
        assert len(sizes)==image_count
        for size in sizes:
            decoded=icon.ico.getimage(size)
            decoded.load()
            assert decoded.size==size
    for page in STATIC_DIR.glob('*.html'):
        text=page.read_text(encoding='utf-8')
        if '<head' in text:assert re.search(r'href="/favicon\.ico(?:\?[^\"]*)?"',text),page.name


@pytest.mark.parametrize('path',['/intake/renewal-diff.js','/operator/renewal-diff.js'])
def test_favicon_route_keeps_renewal_scripts(path):
    response=TestClient(app).get(path)
    assert response.status_code==200
    assert response.headers['content-type'].startswith('text/javascript')
    assert response.content==(STATIC_DIR/'renewal-diff.js').read_bytes()
