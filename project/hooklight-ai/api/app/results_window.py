"""Production final results must cover the entire configured collection period."""
from .runtime_config import production_campaigns_enabled


def production_collection_deadline(end_at, close_at):
    """None means incomplete dates: a production result cannot be closed."""
    if end_at is None:
        return None
    return max(end_at, close_at) if close_at is not None else end_at


def production_results_pending(end_at, close_at, now):
    if not production_campaigns_enabled():
        return False
    deadline = production_collection_deadline(end_at, close_at)
    return deadline is None or now < deadline
