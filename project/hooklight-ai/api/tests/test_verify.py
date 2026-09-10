from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.models import VerifyConsultationRequest
from app import verify_repository, verify_service


VISITOR_ID = UUID("66666666-6666-4666-8666-666666666666")


def request_payload(**changes):
    values = {
        "consultation_type": "email",
        "sender": "Soporte <alerta@seguridad-ejemplo.com>",
        "subject": "Urgente: verificar ahora",
        "content": "Ingrese al enlace para confirmar su clave.",
        "links": ["http://192.0.2.1/verificar"],
        "attachment_names": [],
        "voluntary_submission": True,
    }
    values.update(changes)
    return VerifyConsultationRequest(**values)


def test_verify_requires_explicit_voluntary_submission():
    with pytest.raises(ValidationError):
        request_payload(voluntary_submission=False)


def test_verify_analyzes_without_persisting_raw_content(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_VERIFY_HASH_SECRET", "test-verify-secret-long-enough")
    monkeypatch.setenv("HOOKLIGHT_DATABASE_URL", "postgresql://user:password@postgres/hooklight_app")
    saved = {}

    def fake_save(**kwargs):
        saved.update(kwargs)
        return verify_repository.VerifyUsage("free", None, 0, datetime.now(timezone.utc) + timedelta(days=7))

    monkeypatch.setattr(verify_service, "save_verify_consultation", fake_save)
    response = verify_service.create_verify_consultation(VISITOR_ID, request_payload())

    assert response.analysis.risk_level in {"Alto", "Critico"}
    assert response.content_retained is False
    assert saved["hashed_content"] != request_payload().content
    assert request_payload().content not in repr(saved)
    assert saved["hashed_visitor"] != str(VISITOR_ID)


def test_free_plan_allows_one_consultation_each_seven_days():
    now = datetime.now(timezone.utc)
    available = verify_repository.VerifyUsage("free", None, 1, None)
    verify_repository._enforce_quota(available)

    exhausted = verify_repository.VerifyUsage("free", None, 0, now + timedelta(days=6))
    with pytest.raises(verify_repository.VerifyQuotaExceededError) as error:
        verify_repository._enforce_quota(exhausted)
    assert error.value.retry_after_seconds > 0


def test_active_plus_has_no_commercial_quota_but_keeps_abuse_control():
    now = datetime.now(timezone.utc)
    verify_repository._enforce_quota(verify_repository.VerifyUsage("plus", now + timedelta(days=20), None, None))

    with pytest.raises(verify_repository.VerifyQuotaExceededError):
        verify_repository._enforce_quota(
            verify_repository.VerifyUsage("plus", now + timedelta(days=20), None, now + timedelta(hours=1))
        )
