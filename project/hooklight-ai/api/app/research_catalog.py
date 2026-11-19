"""Catalog-wide research policy. Seeds are bibliography, never an enrollment list."""
from datetime import date
from .research_v2 import normalized


def brand_policy(brand):
    """Unknown metadata and Argentine subsidiaries require Argentine evidence."""
    origin=normalized(brand.get('origin') or '')
    scope=normalized(brand.get('scope') or '')
    name=normalized(brand.get('canonical_name') or '')
    global_pattern=(origin=='internacional' and scope in {'internacional','global'}
                    and 'argentina' not in name.split())
    return {'origin':brand.get('origin'),'scope':brand.get('scope'),
            'international_pattern_allowed':global_pattern,'target_country':'AR','language':'es-AR'}


def reference_recency(reference, *, today=None):
    """Observed attack date first; otherwise verified publication date. Never retrieval/review."""
    today=today or date.today()
    attack=reference.attack_date
    if attack and attack<=today:return attack,'attack_date'
    dates=[s.published_on for s in reference.sources
           if s.date_status=='published' and s.published_on and s.published_on<=today]
    return (max(dates),'published_on') if dates else (None,'not_stated')


def selection_rank(reference, context=''):
    stamp,_=reference_recency(reference)
    words=set(normalized(context).split())
    score=len(words & set(normalized(reference.summary+' '+' '.join(f.description for f in reference.features)).split()))
    # Affinity only breaks date ties. Stable UUID makes equal/undated cases reproducible.
    return stamp or date.min,score,str(reference.reference_id)


def selection_trace(reference, *, pinned=False):
    stamp,basis=reference_recency(reference) if reference else (None,'not_stated')
    return {'policy':'latest-approved-case-v1','mode':'explicit_reference' if pinned else 'automatic',
            'date':stamp.isoformat() if stamp else None,'date_basis':basis,
            'unknown_dates_last':True,'human_reviewed_required':True}


def coverage(cursor):
    """Live LEFT JOIN semantics: new catalog entries appear even before any discovery."""
    from .research_v2 import parse_reference,eligible,POLICY
    from .research_contracts import evidence_hash
    cursor.execute('SELECT id::text,canonical_name,origin,scope,sector,official_website,official_source,visual_source,local_context FROM brand_catalog ORDER BY canonical_name')
    brands=list(cursor.fetchall())
    cursor.execute('''SELECT r.brand_id::text,r.document,r.content_hash,e.decision,e.approved_reference_id::text
        FROM brand_phishing_references r LEFT JOIN LATERAL
        (SELECT decision,approved_reference_id FROM brand_reference_reviews WHERE reference_id=r.id ORDER BY number DESC LIMIT 1) e ON true
        WHERE r.document->>'policy_version'=%s AND r.document->>'verification'<>'human_reviewed' ''',(POLICY,))
    references=list(cursor.fetchall())
    cursor.execute('''SELECT brand_id::text,url,publisher,status,reason,final_url,content_sha256,published_on,date_status,retrieved_at
        FROM brand_research_candidates ORDER BY created_at DESC''')
    candidates=list(cursor.fetchall())
    cursor.execute('''SELECT brand_id::text,attempts,last_discovered_at,last_error,
        to_jsonb(e)->>'last_research_status' AS server_status,to_jsonb(e)->>'next_research_at' AS next_research_at,
        to_jsonb(e)->>'lease_until' AS lease_until FROM brand_research_enrollment e''')
    enrollment={r['brand_id']:r for r in cursor.fetchall()}
    result=[]
    for brand in brands:
        refs=[r for r in references if r['brand_id']==brand['id']]
        evidence=[];approved=[]
        for row in refs:
            ref=parse_reference(row['document'])
            if evidence_hash(ref)!=row['content_hash']:raise ValueError('Huella de referencia inválida.')
            stamp,basis=reference_recency(ref)
            item={'reference_id':str(ref.reference_id),'hash':row['content_hash'],'title':ref.title,
                  'historical_brand':ref.documented_brand,'country':ref.country_code,'channel':ref.channel,
                  'case_type':ref.case_type,'decision':row['decision'] or 'pending_human_review',
                  'case_date':stamp.isoformat() if stamp else None,'date_basis':basis,
                  'summary':ref.summary,'features':[f.model_dump(mode='json') for f in ref.features],
                  'sources':[{'url':s.final_url,'publisher':s.publisher,'published_on':s.published_on.isoformat() if s.published_on else None,
                              'source_hash':s.content_sha256,'locator':s.locator} for s in ref.sources]}
            if row['decision']=='approved' and row['approved_reference_id']:
                cursor.execute('SELECT document FROM brand_phishing_references WHERE id=%s',(row['approved_reference_id'],))
                saved=cursor.fetchone()
                if saved and eligible(parse_reference(saved['document']),brand['canonical_name'],brand_policy(brand)):
                    approved.append((selection_rank(ref),row['approved_reference_id']))
            evidence.append(item)
        urls=[c for c in candidates if c['brand_id']==brand['id']]
        pending=sum(r['decision'] is None for r in refs)
        state='approved_case_available' if approved else 'pending_human_review' if pending else 'pending_verification' if any(c['status']=='pending_verification' for c in urls) else 'source_retrieved' if any(c['status']=='retrieved' for c in urls) else 'source_unavailable' if urls else 'pending_discovery'
        result.append({**brand,'brand_id':brand['id'],'policy':brand_policy(brand),'state':state,
                       'basis':'documented_case' if approved else 'generic_educational',
                       'pending_references':pending,'approved_eligible':len(approved),
                       'selected_reference_id':max(approved)[1] if approved else None,
                       'enrollment':enrollment.get(brand['id']), 'candidates':urls,'references':evidence})
    from .research_worker import enabled as server_enabled
    from .runtime_config import is_local_environment
    return {'contract':'hooklight.catalog-research.v1','selection_policy':'latest-approved-case-v1',
            'server_research':{'enabled':server_enabled(),'blocked_in_local':is_local_environment()},
            'brands':result,'totals':{'catalog':len(result),'enrolled':len(enrollment),
            'with_references':sum(bool(r['references']) for r in result),
            'pending_references':sum(r['pending_references'] for r in result),
            'approved_eligible':sum(r['approved_eligible'] for r in result)}}
