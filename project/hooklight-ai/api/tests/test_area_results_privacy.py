from app.campaign_metrics import load_area_results
from app.report_privacy import COMPLEMENTARY_AREA_LABEL, SMALL_AREA_LABEL, redact_area_results


def test_four_people_are_hidden_before_leaving_the_read_repository():
    class Cursor:
        def execute(self, sql, params):
            assert 'organization_id=%s::uuid' in sql and params == ('campaign', 'organization')

        def fetchall(self):
            return [
                {'area': 'Compras', 'sent_users': 4, 'click_users': 3},
                {'area': 'Finanzas', 'sent_users': 5, 'click_users': 2},
                {'area': 'Atención', 'sent_users': 9, 'click_users': 3},
            ]

    public = load_area_results(Cursor(), 'campaign', 'organization')

    assert public == [
        {'label': 'Compras', 'unavailable_reason': SMALL_AREA_LABEL},
        {'label': 'Finanzas', 'unavailable_reason': COMPLEMENTARY_AREA_LABEL},
        {'label': 'Atención', 'sent_users': 9, 'click_users': 3},
    ]
    assert redact_area_results(public) == public


def test_five_people_are_publishable_and_two_hidden_areas_protect_each_other():
    public = redact_area_results([
        {'label': 'Ventas', 'sent_users': 5, 'click_users': 2},
        {'label': 'Soporte', 'sent_users': 4, 'click_users': 0},
        {'label': 'Compras', 'sent_users': 3, 'click_users': 1},
    ])

    assert public[0] == {'label': 'Ventas', 'sent_users': 5, 'click_users': 2}
    assert public[1:] == [
        {'label': 'Soporte', 'unavailable_reason': SMALL_AREA_LABEL},
        {'label': 'Compras', 'unavailable_reason': SMALL_AREA_LABEL},
    ]
