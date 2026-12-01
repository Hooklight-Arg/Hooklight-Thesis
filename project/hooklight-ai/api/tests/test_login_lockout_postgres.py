"""Bloqueo temporal y escalonado por cuenta con PostgreSQL real descartable (migración 115)."""
import os

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.real_lockout


@pytest.fixture()
def lockout(monkeypatch):
    dsn = os.getenv('HOOKLIGHT_LOCKOUT_TEST_DSN')
    if not dsn:
        pytest.skip('Requiere PostgreSQL descartable con la migración 115.')
    from psycopg.conninfo import conninfo_to_dict
    config = conninfo_to_dict(dsn)
    assert config.get('host') in {'127.0.0.1', 'localhost'} and config.get('dbname') == 'hooklight_bloqueo_qa'
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', dsn)
    import psycopg
    from app import login_lockout
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute('DELETE FROM login_lockouts')
    yield login_lockout


def fail(lockout, email, times):
    result = None
    for _ in range(times):
        result = lockout.register_failure('panel', email)
    return result


def test_five_failures_lock_the_account_for_three_minutes(lockout):
    assert fail(lockout, 'ana@example.com', 4) is None
    lockout.ensure_unlocked('panel', 'ana@example.com')
    assert fail(lockout, 'ana@example.com', 1) == 180
    with pytest.raises(HTTPException) as error:
        lockout.ensure_unlocked('panel', 'ANA@example.com ')
    assert error.value.status_code == 429
    assert 170 <= int(error.value.headers['Retry-After']) <= 180
    assert 'bloqueada unos minutos' in error.value.detail and 'Volvé a intentar en' in error.value.detail


def test_lock_grows_3_5_10_15_and_stays_temporary(lockout):
    import psycopg
    seen = []
    for _ in range(5):
        seen.append(fail(lockout, 'leo@example.com', 5) // 60)
        with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], autocommit=True) as c:
            c.execute("UPDATE login_lockouts SET locked_until = now() - interval '1 second'")  # vence el bloqueo
    assert seen == [3, 5, 10, 15, 15]
    lockout.ensure_unlocked('panel', 'leo@example.com')


def test_success_releases_and_other_accounts_and_scopes_are_independent(lockout):
    fail(lockout, 'eva@example.com', 5)
    lockout.ensure_unlocked('panel', 'otra@example.com')
    lockout.ensure_unlocked('cuenta', 'eva@example.com')
    lockout.register_success('panel', 'eva@example.com')
    lockout.ensure_unlocked('panel', 'eva@example.com')
    assert fail(lockout, 'eva@example.com', 4) is None


def test_old_failures_reset_the_step(lockout):
    import psycopg
    fail(lockout, 'mia@example.com', 5)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], autocommit=True) as c:
        c.execute("UPDATE login_lockouts SET locked_until=NULL, last_failure_at = now() - interval '25 hours'")
    assert fail(lockout, 'mia@example.com', 5) == 180


def test_no_email_is_stored(lockout):
    import psycopg
    fail(lockout, 'secreto@example.com', 2)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        assert b'secreto' not in b''.join(bytes(r[0]) for r in c.execute('SELECT key FROM login_lockouts'))
