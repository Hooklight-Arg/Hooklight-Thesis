from types import SimpleNamespace

import app.rate_limit as rate_limit


def _request(xff: str | None, host: str | None = "10.0.0.9"):
    headers = {}
    if xff is not None:
        headers["x-forwarded-for"] = xff
    client = SimpleNamespace(host=host) if host is not None else None
    return SimpleNamespace(headers=headers, client=client)


def test_forwarded_for_is_ignored_without_trusted_proxy(monkeypatch):
    monkeypatch.delenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", raising=False)
    # An attacker-supplied X-Forwarded-For must not change the identity used for
    # rate limiting; the direct socket peer wins by default.
    request = _request("1.2.3.4", host="203.0.113.5")
    assert rate_limit.client_identifier(request) == "203.0.113.5"


def test_trusted_proxy_uses_rightmost_forwarded_entry(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", "1")
    # With one trusted proxy hop, spoofed left-most entries are ignored and the
    # proxy-appended right-most entry identifies the real client.
    request = _request("9.9.9.9, 8.8.8.8, 198.51.100.7", host="10.0.0.1")
    assert rate_limit.client_identifier(request) == "198.51.100.7"


def test_trusted_proxy_falls_back_when_header_shorter_than_hops(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", "2")
    # If the header has fewer entries than the configured hops, do not trust it.
    request = _request("198.51.100.7", host="10.0.0.1")
    assert rate_limit.client_identifier(request) == "10.0.0.1"


def test_missing_client_falls_back_to_unknown(monkeypatch):
    monkeypatch.delenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", raising=False)
    request = _request(None, host=None)
    assert rate_limit.client_identifier(request) == "unknown"


def test_invalid_hops_value_defaults_to_zero(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", "not-a-number")
    assert rate_limit.trusted_proxy_hops() == 0
    request = _request("1.2.3.4", host="203.0.113.5")
    assert rate_limit.client_identifier(request) == "203.0.113.5"
