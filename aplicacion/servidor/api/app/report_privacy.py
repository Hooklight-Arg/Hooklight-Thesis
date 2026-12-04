"""Privacy rules shared by the individual and aggregate campaign reports."""

MINIMUM_AREA_PEOPLE = 5
SMALL_AREA_LABEL = 'Sin datos · menos de 5 personas'
COMPLEMENTARY_AREA_LABEL = 'Sin datos · para proteger otro grupo'
_UNNAMED_AREAS = {'', 'n/a', 'n/d', 'sin informar', 'sin datos', 'no informado'}


def publish_area(person_count):
    return person_count >= MINIMUM_AREA_PEOPLE


def redact_area_results(rows):
    """Return labels and publishable counts, withholding an additional group when needed."""
    result = []
    withheld = []
    visible = []
    for row in rows:
        label = str(row.get('label') or '').strip()
        if label.casefold() in _UNNAMED_AREAS:
            continue
        reason = row.get('unavailable_reason')
        if reason in (SMALL_AREA_LABEL, COMPLEMENTARY_AREA_LABEL):
            withheld.append(len(result))
            result.append(dict(label=label, unavailable_reason=reason))
            continue

        people = row.get('sent_users')
        clicks = row.get('click_users')
        if not isinstance(people, int) or not isinstance(clicks, int) or not 0 <= clicks <= people or not people:
            continue
        if publish_area(people):
            visible.append(len(result))
            result.append(dict(label=label, sent_users=people, click_users=clicks))
        else:
            withheld.append(len(result))
            result.append(dict(label=label, unavailable_reason=SMALL_AREA_LABEL))

    # With only one hidden area, the campaign total and the visible areas
    # could reveal its clicks by subtraction.
    if len(withheld) == 1 and visible:
        index = min(visible, key=lambda i: (result[i]['sent_users'], result[i]['label'].casefold()))
        result[index] = dict(label=result[index]['label'], unavailable_reason=COMPLEMENTARY_AREA_LABEL)
    return result
