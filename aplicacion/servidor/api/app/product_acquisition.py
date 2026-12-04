"""Small, read-only acquisition signals bound to the authenticated context."""
from .academy_repository import learning_subject_hash
from .verify_repository import content_hash


def guard_has_used(connection, principal, access):
    if principal.support:
        return None
    if principal.organization_id:
        row = connection.execute('''SELECT EXISTS (SELECT 1 FROM email_ai_analyses
            WHERE organization_id=%s AND analyzed_by=%s) AS has_used''',
            (principal.organization_id, principal.user_id)).fetchone()
    elif access['subscriber']:
        row = connection.execute('''SELECT EXISTS (SELECT 1 FROM personal_guard_analyses
            WHERE subscriber_id=%s) AS has_used''', (access['subscriber']['id'],)).fetchone()
    else:
        return False
    return row['has_used']


def acquisition_usage(connection, principal, access):
    from .internal_workspace import is_internal
    usage = {}
    if principal.support:
        return usage
    if 'verify' in access['products']:
        if is_internal(principal.organization_id):
            row = connection.execute('''SELECT EXISTS (SELECT 1 FROM internal_verify_consultations
                WHERE user_id=%s) AS has_used''', (principal.user_id,)).fetchone()
        elif access['subscriber']:
            subject = content_hash('subscriber', str(access['subscriber']['id']))
            if principal.organization_id:
                row = connection.execute('''SELECT EXISTS (SELECT 1 FROM verify_consultations
                    WHERE visitor_hash=%s AND learning_subject_hash=%s) AS has_used''',
                    (subject, learning_subject_hash(principal.user_id))).fetchone()
            else:
                row = connection.execute('''SELECT EXISTS (SELECT 1 FROM verify_consultations
                    WHERE visitor_hash=%s) AS has_used''', (subject,)).fetchone()
        else:
            row = {'has_used': False}
        usage['verify'] = row
    if 'simulation' in access['products'] and principal.organization_id:
        usage['simulation'] = connection.execute('''SELECT EXISTS (SELECT 1 FROM campaigns
            WHERE organization_id=%s) AS has_used''', (principal.organization_id,)).fetchone()
    return usage
