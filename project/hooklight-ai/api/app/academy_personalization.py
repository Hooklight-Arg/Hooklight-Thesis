"""Recommendations describe evidence, never label a person from a risk score."""
from collections import Counter

NEW_LESSONS = (
    ('detectar-dominios-parecidos','Detectar dominios parecidos','Una letra cambia el destino.',
     ['dominio','typosquatting'], 'Un enlace usa banc0.example en lugar de banco.example. ¿Qué revisás?',
     ['La dirección completa y el sitio oficial','Solo el candado','El diseño'],
     'La dirección completa y el sitio oficial','Una letra o un número puede imitar un dominio. HTTPS no acredita la identidad.'),
    ('nombre-y-dominio','Separar nombre y dominio','El nombre mostrado no acredita quién envía.',
     ['remitente','suplantación'], 'El nombre visible dice Banco Demo y el correo viene de otra empresa. ¿Qué hacés?',
     ['Confío en el nombre','Confirmo por un canal oficial','Respondo con mi DNI'],
     'Confirmo por un canal oficial','El nombre se puede copiar. Un dominio externo requiere verificar el pedido, sin dar por probado un fraude.'),
    ('marca-y-enlace','Contrastar marca y enlace','Comprobá si el destino pertenece a la marca.',
     ['marca','enlaces'], 'El mensaje dice ser de una marca conocida, pero el botón lleva a otro dominio. ¿Qué hacés?',
     ['Abro porque tiene el logo','Entro por la aplicación o sitio oficial','Comparto mi contraseña'],
     'Entro por la aplicación o sitio oficial','Un enlace fuera del dominio oficial es una señal explicable. Puede haber proveedores externos legítimos: confirmá por otro canal.'),
    ('adjuntos-html','Reconocer adjuntos HTML','Un archivo HTML también puede pedir credenciales.',
     ['adjuntos','credenciales'], 'Una factura inesperada llega como factura.html y pide iniciar sesión. ¿Qué hacés?',
     ['Ingreso mis datos','Verifico el envío por otro canal','La abro desde el teléfono'],
     'Verifico el envío por otro canal','Un HTML puede mostrar formularios falsos; un ZIP puede ocultar ejecutables. No implica que todo archivo sea malicioso.'),
)


def extra_lessons():
    return tuple(dict(slug=s,title=t,summary=m,duration_minutes=4,topics=topics,
        exercise=dict(id=s+'-01',prompt=q,options=options,answer=a,explanation=e))
        for s,t,m,topics,q,options,a,e in NEW_LESSONS)


def recommendations(context, mapping):
    from .models import AcademyRecommendationResponse
    scored = {}
    def add(slug, points, source, reason):
        item = scored.setdefault(slug, {'points':0,'sources':[],'reasons':[]})
        item['points'] += points
        if source not in item['sources']: item['sources'].append(source)
        if reason not in item['reasons']: item['reasons'].append(reason)
    signals = Counter((context.get('verify') or {}).get('signal_codes') or [])
    labels={'sensitive_request':'pedidos de datos sensibles','urgent_language':'presión o urgencia',
            'action_link':'pedidos de actuar desde un enlace','links_present':'enlaces a revisar',
            'brand_sender_mismatch':'marca y remitente que no coinciden','display_brand_mismatch':'nombre y dominio que no coinciden',
            'display_domain_mismatch':'nombre y dominio que no coinciden','brand_link_mismatch':'enlaces fuera del dominio de la marca',
            'lookalike_domain':'dominios parecidos','dangerous_attachment':'adjuntos de tipo riesgoso',
            'short_url':'enlaces acortados','no_https':'enlaces sin HTTPS','ip_url':'direcciones IP como destino',
            'trusted_identity':'nombres de confianza','sender_domain_social_engineering':'dominios que invocan confianza'}
    by_lesson={}
    for code, count in signals.items():
        if code in mapping:
            item=by_lesson.setdefault(mapping[code],{'count':0,'labels':[]})
            item['count']=max(item['count'],count)
            label=labels.get(code,'señales de riesgo')
            if label not in item['labels']:item['labels'].append(label)
    for slug,item in by_lesson.items():
        add(slug,min(item['count'],10)*2,'Verify',
            f'En tus consultas aparecieron {", ".join(item["labels"])}. Es una oportunidad para practicar; no implica una respuesta incorrecta.')
    for row in context.get('progress') or []:
        if row.get('last_correct') is False or (row.get('last_correct') is None and row.get('attempts') and not row.get('completed')):
            add(row['lesson_slug'], 100, 'Academy', 'Tu última práctica registrada necesita refuerzo. Volvé a intentarla antes de seguir.')
    clicks = int((context.get('simulator') or {}).get('clicked') or 0)
    if clicks:
        for slug in ['pausa-ante-urgencia','verificar-enlaces']:
            add(slug, 20+min(clicks,10), 'Simulator',
                f'Se registraron {clicks} interacción(es) con enlaces en tu simulación individual. Practicá cómo comprobarlos antes de actuar.')
    completed = {r['lesson_slug'] for r in context.get('progress') or [] if r.get('completed') and r.get('last_correct') is not False}
    ordered = sorted(scored, key=lambda s:(s in completed,-scored[s]['points'],s))
    return [AcademyRecommendationResponse(lesson_slug=s,source=' + '.join(scored[s]['sources']),
        reason=' '.join(scored[s]['reasons']),priority='media' if s in completed else 'alta') for s in ordered]


def subscriber_context(principal):
    from .entitlements import database,snapshot
    from .verify_repository import content_hash
    from .academy_repository import learning_subject_hash,load_personal_context,load_organization_member_progress,_organization_cursor
    import os
    from . import internal_workspace as workspace
    if workspace.is_internal(principal.organization_id):
        with database() as c:
            rows=workspace.verify_signals(c,principal)
        return {'progress':load_organization_member_progress(principal),
                'verify':{'signal_codes':[code for r in rows for code in r['signal_codes']]}}
    hashed = learning_subject_hash(principal.user_id)
    # Only identity-bound consultations; old organization/shared subscription usage is not attributed to an individual.
    with database() as c:
        ent=snapshot(c,organization_id=principal.organization_id,user_id=principal.user_id)
        subject=content_hash('subscriber',str(ent['subscriber']['id']))
        rows = c.execute('''SELECT signal_codes FROM verify_consultations WHERE learning_subject_hash=%s
            AND visitor_hash=%s AND created_at>=now()-interval '180 days' ORDER BY created_at DESC LIMIT 200''',(hashed,subject)).fetchall()
    if principal.organization_id is None:
        context=load_personal_context(os.environ['HOOKLIGHT_DATABASE_URL'],hashed)
    else:
        context={'progress':load_organization_member_progress(principal)}
        with _organization_cursor(principal) as c:
            c.execute('''SELECT count(*) AS clicked FROM events e JOIN participants p ON p.id=e.user_id
                WHERE lower(p.email)=lower(%s) AND e.event_type='click'
                AND e.event_time>=now()-interval '180 days'
                AND p.recipient_type='individual' ''',(principal.email,))
            context['simulator']=c.fetchone()
    context['verify']={'signal_codes':[code for r in rows for code in r['signal_codes']]}
    return context
