import asyncio
from uuid import UUID

from fastapi import HTTPException

from app import local_delivery_worker


DELIVERY_ID = UUID("33333333-3333-4333-8333-333333333333")
DRAFT_ID = UUID("44444444-4444-4444-8444-444444444444")
USER_ID = UUID("55555555-5555-4555-8555-555555555555")


def claimed_delivery():
    return {
        "delivery_id": DELIVERY_ID,
        "draft_id": DRAFT_ID,
        "user_id": USER_ID,
        "campaign_id": "campaign-local-worker",
        "email": "participante@example.com",
        "subject": "Prueba LOCAL",
        "sender_name": "Hooklight LOCAL",
        "sender_email": "no-reply@mg.hooklight.org",
        "html_body": "<html><body>Prueba</body></html>",
    }


def enable_worker(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_EMAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED", "true")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_TRANSPORT_TOKEN", "test-local-transport-token")
    monkeypatch.setenv("HOOKLIGHT_DATABASE_URL", "postgresql://user:password@postgres/hooklight_app")


def test_worker_is_enabled_only_for_local_mailpit(monkeypatch):
    enable_worker(monkeypatch)
    assert local_delivery_worker.local_delivery_worker_enabled() is True

    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    assert local_delivery_worker.local_delivery_worker_enabled() is False

    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_EMAIL_TRANSPORT", "mailgun")
    assert local_delivery_worker.local_delivery_worker_enabled() is False


def test_worker_captures_and_confirms_one_due_delivery(monkeypatch):
    enable_worker(monkeypatch)
    confirmed = []
    monkeypatch.setattr(local_delivery_worker, "_claim_due_delivery", lambda *_args: claimed_delivery())
    monkeypatch.setattr(
        local_delivery_worker,
        "capture_email_in_mailpit",
        lambda payload, token: confirmed.append((payload, token)),
    )
    monkeypatch.setattr(
        local_delivery_worker,
        "_mark_delivery_sent",
        lambda **kwargs: confirmed.append(kwargs),
    )

    result = local_delivery_worker.process_one_due_local_delivery()

    assert result == "sent"
    assert confirmed[0][0].delivery_id == DELIVERY_ID
    assert confirmed[0][0].to_email == "participante@example.com"
    assert confirmed[0][1] == "test-local-transport-token"
    assert confirmed[1]["draft_id"] == DRAFT_ID


def test_worker_marks_failed_when_mailpit_rejects_the_message(monkeypatch):
    enable_worker(monkeypatch)
    failures = []
    monkeypatch.setattr(local_delivery_worker, "_claim_due_delivery", lambda *_args: claimed_delivery())
    monkeypatch.setattr(
        local_delivery_worker,
        "capture_email_in_mailpit",
        lambda *_args: (_ for _ in ()).throw(HTTPException(status_code=502, detail="Mailpit no disponible")),
    )
    monkeypatch.setattr(
        local_delivery_worker,
        "_mark_delivery_failed",
        lambda database_url, delivery_id, reason: failures.append((delivery_id, reason)),
    )

    result = local_delivery_worker.process_one_due_local_delivery()

    assert result == "failed"
    assert failures == [(DELIVERY_ID, "Mailpit no disponible")]


def test_worker_does_not_retry_when_capture_cannot_be_confirmed(monkeypatch):
    enable_worker(monkeypatch)
    failures = []
    monkeypatch.setattr(local_delivery_worker, "_claim_due_delivery", lambda *_args: claimed_delivery())
    monkeypatch.setattr(local_delivery_worker, "capture_email_in_mailpit", lambda *_args: None)
    monkeypatch.setattr(
        local_delivery_worker,
        "_mark_delivery_sent",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("database unavailable")),
    )
    monkeypatch.setattr(
        local_delivery_worker,
        "_mark_delivery_failed",
        lambda *_args: failures.append("unexpected"),
    )

    result = local_delivery_worker.process_one_due_local_delivery()

    assert result == "captured_unconfirmed"
    assert failures == []


def test_worker_loop_stops_without_processing_after_stop(monkeypatch):
    stop_event = asyncio.Event()
    stop_event.set()
    monkeypatch.setattr(
        local_delivery_worker,
        "process_one_due_local_delivery",
        lambda: (_ for _ in ()).throw(AssertionError("worker should already be stopped")),
    )

    asyncio.run(local_delivery_worker.run_local_delivery_worker(stop_event))
