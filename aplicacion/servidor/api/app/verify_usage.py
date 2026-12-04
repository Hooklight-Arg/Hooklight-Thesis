"""Organizational Verify totals and the highest individual quota usage."""

from .academy_repository import learning_subject_hash


def organization_verify_quotas(connection, accounts):
    """Return the peak usage per subscriber without exposing a person's identity."""
    accounts = {account: plan for account, plan in accounts.items() if plan['verify_limit'] is not None}
    if not accounts:
        return {}
    members = connection.execute('''
        SELECT m.organization_id, m.user_id FROM organization_memberships m
        JOIN app_users u ON u.id=m.user_id AND u.is_active
        WHERE m.organization_id=ANY(%s::uuid[]) AND m.is_active
    ''', ([plan['organization_id'] for plan in accounts.values()],)).fetchall()
    hashes_by_org = {}
    for member in members:
        hashes_by_org.setdefault(member['organization_id'], []).append(learning_subject_hash(str(member['user_id'])))

    scopes = [(account, person_hash, plan['verify_limit'], plan['verify_window_hours'])
              for account, plan in accounts.items()
              for person_hash in hashes_by_org.get(plan['organization_id'], [])]
    if not scopes:
        return {}
    rows = connection.execute('''
        WITH per_person AS (
            SELECT s.account, s.quota_limit, s.hours, count(v.created_at) AS used,
                (array_agg(v.created_at ORDER BY v.created_at DESC))[s.quota_limit]
                    + make_interval(hours=>s.hours) AS renews_at
            FROM unnest(%s::text[], %s::text[], %s::integer[], %s::integer[])
                AS s(account, person_hash, quota_limit, hours)
            LEFT JOIN verify_consultations v ON v.visitor_hash=s.account
                AND v.learning_subject_hash=s.person_hash
                AND v.created_at > now()-make_interval(hours=>s.hours)
            GROUP BY s.account, s.person_hash, s.quota_limit, s.hours
        )
        SELECT DISTINCT ON (account) account, used, quota_limit AS limit, hours AS window_hours, renews_at
        FROM per_person ORDER BY account, used DESC, renews_at DESC NULLS LAST
    ''', tuple(list(values) for values in zip(*scopes))).fetchall()
    return {row['account']: {key: row[key] for key in ('used', 'limit', 'window_hours', 'renews_at')}
            for row in rows}
