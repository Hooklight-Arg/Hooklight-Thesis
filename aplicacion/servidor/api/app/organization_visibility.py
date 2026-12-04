"""Client visibility shared by lists, counters and selectors; SQL owns the predicate."""
CURRENT_ORGANIZATION_SQL = "public.hooklight_client_visible(o.id)"
