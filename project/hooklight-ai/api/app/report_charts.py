"""Read-only, anonymous first-click curve. No recipient rows leave SQL."""
from pathlib import Path


def load_click_timeline(cursor, principal, campaign_id, closed_at):
    if closed_at is None:
        return ()
    from .campaign_metrics import _rows
    rows = _rows(cursor, Path(__file__).with_name('report_queries').joinpath('click_timeline.sql').read_text(encoding='utf-8'),
                 (closed_at, campaign_id, principal.organization_id))
    return tuple(dict(hours=float(row['hours']), cumulative=int(row['cumulative']),
                      clickers=int(row['clickers'])) for row in rows)
