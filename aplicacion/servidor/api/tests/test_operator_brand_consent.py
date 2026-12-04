from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app import operator_service, organization_detail


def test_operator_selection_cannot_restore_a_brand_absent_from_current_consent(monkeypatch):
    monkeypatch.setattr(organization_detail, "enabled", lambda: True)
    cursor = SimpleNamespace(
        execute=lambda *_: None,
        fetchone=lambda: {"edits": {"brands": [" identidad propia ", "Marca anterior"]}},
    )
    rows = [{
        "participant_id": "example-person",
        "authorized_brand_names": "Identidad propia",
        "system_names": ["Identidad propia", "Marca anterior"],
        "brand_contexts": [{"name": "Identidad propia"}, {"name": "Marca anterior"}],
    }]

    result, = organization_detail.filter_generation_rows(cursor, "example-campaign", rows)

    assert result["authorized_brand_names"] == "Identidad propia"
    assert result["system_names"] == ["Identidad propia"]
    assert result["brand_contexts"] == [{"name": "Identidad propia"}]


@pytest.mark.parametrize("is_live", [False, True])
@pytest.mark.parametrize("authorized", ["Identidad propia", ""])
def test_generation_receives_only_consented_brand_context(monkeypatch, is_live, authorized):
    allowed = "Identidad propia"
    unrelated = "Solo en catálogo"
    contexts = [{"name": allowed}, {"name": unrelated}]
    row = {
        "participant_id": "example-person",
        "organization_name": "Organización de ejemplo",
        "organization_industry": "Educación",
        "first_name": "Ejemplo",
        "email": "example@example.invalid",
        "authorized_brand_names": authorized,
        "system_names": [allowed, unrelated],
        "brand_contexts": contexts,
        "declared_system_contexts": contexts,
        "known_brand_names": [allowed, unrelated],
        "preferred_brand_name": unrelated,
    }

    @contextmanager
    def open_scope(_principal):
        yield SimpleNamespace(execute=lambda *_: None, fetchone=lambda: {} if is_live else None)

    requests = []

    def fake_generator(request, **_kwargs):
        requests.append(request)
        return SimpleNamespace(generated_variants=0, variants=[])

    monkeypatch.setattr(operator_service, "_organization_cursor", open_scope)
    monkeypatch.setattr(operator_service, "load_generation_rows", lambda *_: [row])
    monkeypatch.setattr(operator_service, "load_brand_context", lambda *_: (contexts, [unrelated]))
    monkeypatch.setattr(operator_service, "generate_campaign_variants_from_row", fake_generator)
    monkeypatch.setattr(operator_service, "persist_generated_variants", lambda *_: {})

    result = operator_service.generate_operator_campaign_drafts(None, "example-campaign")

    request, = requests
    assert request.authorized_brand_names == authorized
    assert request.system_names == ([allowed] if authorized else [])
    assert request.brand_contexts == (contexts[:1] if authorized else [])
    assert request.declared_system_contexts == (contexts[:1] if authorized else [])
    assert unrelated in request.known_brand_names  # Retained for detecting unapproved references.
    expected_preference = allowed if is_live and authorized else None
    assert request.preferred_brand_name == result["catalog_brand_context"] == expected_preference
