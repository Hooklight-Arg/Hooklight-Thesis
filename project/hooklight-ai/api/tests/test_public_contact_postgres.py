"""Opt-in against a disposable contact QA database with migration 107 applied."""
import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict


@pytest.fixture()
def database():
    dsn = os.getenv('HOOKLIGHT_CONTACT_TEST_DSN', '')
    if not dsn:
        pytest.skip('Requiere PostgreSQL aislado de contacto con la migración 107.')
    config = conninfo_to_dict(dsn)
    assert config.get('host') in {'127.0.0.1', 'localhost'}
    assert config.get('dbname') == 'hooklight_contacto_qa'
    assert config.get('port') == '55485'
    with psycopg.connect(dsn) as connection:
        yield connection
        connection.rollback()


@pytest.mark.parametrize('need,size', [('plus', None), ('guard', None), ('pro', None),
    ('pro', 135), ('partner_referred', None), ('partner_reseller', None)])
def test_sql_accepts_acquisition_with_optional_size(database, need, size):
    row = database.execute('''INSERT INTO public_contact_leads
        (id,name,email,need,pro_size,message,privacy_accepted)
        VALUES (%s,'Contacto QA','contacto-qa@example.com',%s,%s,%s,true)
        RETURNING delivery_status,delivered_at''',
        (uuid4(), need, size, "Consulta de prueba: '; DROP TABLE app_users; --")).fetchone()
    assert row == ('pending', None)
    assert database.execute("SELECT to_regclass('app_users')").fetchone()[0] == 'app_users'


@pytest.mark.parametrize('need,size', [('guard', 135), ('pro', 0), ('pro', 1000001)])
def test_sql_rejects_invalid_size(database, need, size):
    with pytest.raises(psycopg.errors.CheckViolation):
        database.execute('''INSERT INTO public_contact_leads
            (id,name,email,need,pro_size,message,privacy_accepted)
            VALUES (%s,'Contacto QA','contacto-qa@example.com',%s,%s,'Consulta de prueba',true)''',
            (uuid4(), need, size))
