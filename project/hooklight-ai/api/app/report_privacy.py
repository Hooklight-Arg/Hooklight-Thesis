"""Privacy rules shared by the individual and aggregate campaign reports."""

MINIMUM_AREA_PEOPLE = 5
SMALL_AREA_LABEL = 'Sin datos · menos de 5 personas'


def publish_area(person_count):
    return person_count >= MINIMUM_AREA_PEOPLE
