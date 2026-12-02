from app.campaign_assignment import PRETEXT_COUNT, assign_scenarios


def _people(n, area="Compras", role="comprador"):
    return [{"participant_id": f"P{i:02d}", "area": area, "role": role} for i in range(1, n + 1)]


def test_no_collision_between_people():
    res = assign_scenarios(_people(4), authorized_brands=[], emails_per_person=1)
    combos = [(a["brand"], a["pretext_index"]) for picks in res["assignments"].values() for a in picks]
    assert len(combos) == len(set(combos))
    assert res["overflow"] == []


def test_same_person_gets_distinct_pretexts():
    res = assign_scenarios(_people(1), authorized_brands=[], emails_per_person=3)
    picks = next(iter(res["assignments"].values()))
    pretexts = [p["pretext_index"] for p in picks]
    assert len(pretexts) == len(set(pretexts)) == 3


def test_overflow_when_more_people_than_combos():
    res = assign_scenarios(_people(PRETEXT_COUNT + 2), authorized_brands=[], emails_per_person=1)
    assigned = sum(len(v) for v in res["assignments"].values())
    assert res["combos_per_area"] == PRETEXT_COUNT
    assert assigned == PRETEXT_COUNT
    assert len(res["overflow"]) == 2


def test_cross_area_same_pretext_allowed():
    people = _people(4, area="Compras") + _people(4, area="Archivo")
    res = assign_scenarios(people, authorized_brands=[], emails_per_person=1)
    assert res["overflow"] == []


def test_deterministic():
    a = assign_scenarios(_people(4), authorized_brands=[], emails_per_person=1, seed="x")
    b = assign_scenarios(_people(4), authorized_brands=[], emails_per_person=1, seed="x")
    assert a == b


def test_brands_multiply_combos():
    res = assign_scenarios(_people(6), authorized_brands=["MarcaA", "MarcaB"], emails_per_person=1)
    assert res["combos_per_area"] == 2 * PRETEXT_COUNT
    assert res["overflow"] == []
    assert res["assignments"]["P05"]  # el 5to entra gracias a la 2da marca
