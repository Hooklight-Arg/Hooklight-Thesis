from types import SimpleNamespace

import pytest

from app import research_service
from app.operator_repository import OperatorRepositoryError


@pytest.mark.parametrize(
    ('signed_name', 'expected'),
    [('Nombre local', True), ('Nombre de otra empresa', False), (None, False)],
)
def test_brand_consent_uses_only_the_campaign_organizations_approved_system_names(
    monkeypatch, signed_name, expected,
):
    monkeypatch.setattr(research_service, '_campaign', lambda *_: None)
    monkeypatch.setattr(research_service, '_email', lambda *_: None)

    class Cursor:
        def execute(self, query, args):
            self.query = query
            self.args = args

        def fetchone(self):
            assert 'a.authorization_confirmed' in self.query
            assert '(a.organization_id, a.id)=(c.organization_id, c.authorization_id)' in self.query
            assert self.args == ('campaña', 'organización')
            return {'authorized_brand_names': signed_name} if signed_name else None

        def fetchall(self):
            if 'SELECT b.*' in self.query:
                return [{'canonical_name': 'Marca de prueba', 'id': 'marca'}]
            if 'brand_aliases' in self.query:
                return []
            assert 'organization_id=%s' in self.query
            assert self.args == ('organización', 'marca')
            return [{'submitted_name': 'Nombre local'}]

    arguments = (Cursor(), SimpleNamespace(organization_id='organización'), 'campaña', 'correo', 'marca')
    if expected:
        assert research_service.authorized_brand(*arguments)['id'] == 'marca'
    else:
        with pytest.raises(OperatorRepositoryError) as denied:
            research_service.authorized_brand(*arguments)
        assert denied.value.status_code == 403
