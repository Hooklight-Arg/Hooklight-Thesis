"""Read-only, bounded Guard projection using existing organization isolation."""
def guard_activity(principal):
    from .guard_repository import _organization_cursor
    from .entitlements import database, effective
    if principal.organization_id is None:
        subscriber = effective(principal)['subscriber']
        if not subscriber:
            return {'has_data':False,'recent':[]}
        with database() as c:
            with c.cursor() as cursor:
                return _read(cursor,'personal_guard_analyses',"coalesce(analysis_details->'reasons','[]'::jsonb)",
                             'subscriber_id=%s AND ',(subscriber['id'],))
    else:
        with _organization_cursor(principal) as cursor:
            return _read(cursor,'email_ai_analyses','reasons','',())


def _read(cursor,table,reasons,scope,params):
    # SQL fragments are constants from the two callers. Identities are bound parameters.
    where=scope+"created_at>=now()-interval '180 days'"
    cursor.execute(f'''SELECT count(*) AS analyzed,
        count(*) FILTER (WHERE risk_level='Medio') AS medium,
        count(*) FILTER (WHERE risk_level IN ('Alto','Critico')) AS high_critical,
        count(*) FILTER (WHERE EXISTS(SELECT 1 FROM jsonb_array_elements({reasons}) r
            WHERE r->>'code' IN ('brand_sender_mismatch','brand_link_mismatch','display_brand_mismatch','lookalike_domain')))
            AS catalog_impersonations FROM {table} WHERE {where}''',params)
    counts=dict(cursor.fetchone())
    has_data=counts['analyzed']>0
    cursor.execute(f'''SELECT id,created_at,risk_level,risk_score,{reasons} AS reasons,analysis_details
        FROM {table} WHERE {where} ORDER BY created_at DESC,id DESC LIMIT 12''',params)
    rows=cursor.fetchall()
    return {'period_days':180, 'has_data':has_data,
            **{k:v if has_data else None for k,v in counts.items()},
            'recent':[{'id':str(r['id']),'created_at':r['created_at'].isoformat(),
                       'risk_level':r['risk_level'],'risk_score':r['risk_score'],
                       'reasons':r.get('reasons') or [],'analysis_details':r.get('analysis_details')} for r in rows],
            'notice':'Posibles suplantaciones según coincidencias técnicas con el catálogo. El historial anterior puede no incluir estas señales.'}
