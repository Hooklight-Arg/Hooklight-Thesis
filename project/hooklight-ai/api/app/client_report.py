"""Aggregate context -> approved Jinja2 mockup -> WeasyPrint.

Only repository-owned HTML/CSS is rendered. Email HTML is never embedded:
privacy-filtered text runs are escaped by Jinja like every other field.
"""
from base64 import b64encode
from datetime import datetime
from functools import lru_cache
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

from .report_privacy import redact_area_results

TEMPLATES = Path(__file__).with_name('report_templates')
BANDS = (
    dict(range='0–25', name='bajo', exposure='baja', maximum=25, color='#1f9d6b', soft='#e9f6ef'),
    dict(range='26–50', name='medio', exposure='media', maximum=50, color='#c9881f', soft='#fbf1df'),
    dict(range='51–75', name='alto', exposure='alta', maximum=75, color='#c6422e', soft='#fbe9e5'),
    dict(range='76–100', name='crítico', exposure='crítica', maximum=100, color='#8e2435', soft='#f7e5e9'),
)
PLANS = (
    dict(name='Capacitar al equipo', description='Trabajar las señales de engaño que mostró esta simulación.', featured=False,
         features=('Ejercicios sobre el diagnóstico', 'Práctica de verificación', 'Revisión de dudas del equipo')),
    dict(name='Capacitar y volver a medir', description='Practicar y comprobar qué cambió respecto de este punto de partida.', featured=True,
         features=('Capacitación sobre las señales observadas', 'Nueva simulación autorizada', 'Comparación con esta medición')),
    dict(name='Acompañamiento continuo', description='Sostener la práctica y revisar la evolución de los resultados.', featured=False,
         features=('Mediciones periódicas acordadas', 'Capacitación según los resultados', 'Revisión de avances con el referente interno')),
)
CONTACT = dict(email='hooklightar@gmail.com', web='https://www.hooklight.org', web_label='www.hooklight.org')


def number(value, *, maximum=None):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) and result >= 0 and (maximum is None or result <= maximum) else None


def pct(value):
    return f'{float(value):.1f}'.rstrip('0').rstrip('.').replace('.', ',') + '%'


def date(value, *, date_only=True):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo:
        value = value.astimezone(ZoneInfo('America/Argentina/Buenos_Aires'))
    return value.strftime('%d/%m/%Y' if date_only else '%d/%m/%Y %H:%M')


def cover_period(start, end):
    """Short Spanish dates for the cover, retaining the actual authorized dates."""
    first, last = (datetime.strptime(date(value), '%d/%m/%Y') for value in (start, end))
    months = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
    if first.year == last.year and first.month == last.month:
        return f'{first.day:02}–{last.day:02} {months[last.month-1]} {last.year}'
    if first.year == last.year:
        return f'{first.day:02} {months[first.month-1]} – {last.day:02} {months[last.month-1]} {last.year}'
    return f'{date(start)} – {date(end)}'


@lru_cache(maxsize=1)
def report_logo():
    data = (TEMPLATES / 'assets' / 'hooklogo-transparent.png').read_bytes()
    return 'data:image/png;base64,' + b64encode(data).decode('ascii'), data


@lru_cache(maxsize=1)
def report_watermark():
    """White icon cropped from the original web logo, preserving its alpha."""
    data = (TEMPLATES / 'assets' / 'hook-icon-watermark.png').read_bytes()
    return 'data:image/png;base64,' + b64encode(data).decode('ascii'), data


def click_curve_context(rows):
    if not rows or len(rows)<2:
        return None
    points, previous_h, previous_n, population = [], -1, -1, None
    for row in rows:
        h, n, total = (number(row.get(key)) for key in ('hours', 'cumulative', 'clickers'))
        if h is None or n is None or total is None or not n.is_integer() or not total.is_integer() or total<5:
            return None
        if h<=previous_h or n<previous_n or n>total or (population is not None and population!=total):
            return None
        points.append(dict(hours=h, count=int(n)))
        previous_h, previous_n, population = h, n, total
    if points[0]['hours']!=0 or points[-1]['count']!=population:
        return None
    maximum = points[-1]['hours']
    for point in points:
        point.update(x=round(55 + point['hours']/maximum*275, 2), y=round(115-point['count']/population*85, 2),
                     label=f'{point["hours"]:g} h')
    ticks = [points[0]]
    for point in points[1:-1]:
        if point['x']-ticks[-1]['x']>45 and points[-1]['x']-point['x']>45:
            ticks.append(point)
    ticks.append(points[-1])
    return dict(points=points, ticks=ticks, total=int(population), path=' '.join(f'{p["x"]},{p["y"]}' for p in points))


def clean_segments(rows):
    result = []
    for row in rows or ():
        label = str(row.get('label') or '').strip()
        n, clicks = number(row.get('sent_users')), number(row.get('click_users'))
        if label.casefold() in {'', 'n/a', 'n/d', 'sin informar', 'sin datos', 'no informado'}:
            continue
        if n is None or n <= 0 or clicks is None or clicks > n or not n.is_integer() or not clicks.is_integer():
            continue
        rate = clicks * 100 / n
        result.append(dict(label=label, n=int(n), clicks=int(clicks), percent=rate,
                           worst=False, tone='lo' if rate <= 25 else 'mid' if rate <= 50 else ''))
    worst = max((round(r['percent'], 2) for r in result), default=0)
    unique_maximum = len(result) > 1 and sum(round(r['percent'], 2) == worst for r in result) == 1
    for row in result:
        row['worst'] = unique_maximum and worst > 0 and round(row['percent'], 2) == worst
    return sorted(result, key=lambda row: (-row['percent'], row['label'].casefold()))


def reaction_context(reaction):
    reaction = reaction or {}
    n = number(reaction.get('individual_clickers'))
    if n is None or n < 5:
        return None, 'insufficient_sample'
    median = number(reaction.get('median_open_to_click_seconds')) if reaction.get('median_status') == 'available' else None
    hour = number(reaction.get('first_hour_click_percent'), maximum=100) if reaction.get('first_hour_status') == 'available' else None
    if median is None and hour is None:
        return None, 'insufficient_timestamps'
    if median is None:
        duration = None
    else:
        seconds = round(median)
        if seconds < 60:
            duration = f'{seconds} s'
        else:
            minutes = round(seconds / 60, 1)
            value = f'{minutes:g}'.replace('.', ',')
            duration = ('' if seconds == round(minutes * 60) else '≈') + f'{value} minuto' + ('s' if minutes != 1 else '')
    return dict(n=int(n), median=duration, hour=hour), 'available'


def dimension_context(metrics):
    metrics = metrics or {}
    rows = [('Campaña completa', metrics['total'])] if metrics.get('total') else []
    for index, email in enumerate(metrics.get('emails', ()), 1):
        if 'metrics' not in email:
            continue
        rows.append((f'Correo {index}', email['metrics']))
        rows.extend((f'Correo {index} / Variante {i}', revision['metrics']) for i,revision in enumerate(email.get('revisions', ()),1))
    legacy = metrics.get('legacy_unattributed')
    if legacy and legacy.get('delivery_count'):
        rows.append(('Sin revisión acreditada', legacy))
    result = []
    for label, values in rows:
        rates = {r['metric']: r for r in values.get('rates', ()) if r['population'] == 'accepted' and r['unit'] == 'unique_recipients'}
        def rate(metric):
            row = rates.get(metric)
            if row is None or row.get('percent') is None:
                return None
            return f'{row["numerator"]}/{row["denominator"]} ({pct(row["percent"])})'
        denominator = next((r['denominator'] for r in rates.values()), None)
        def event_count(kind):
            return values['events'].get(kind, {}).get('events', 0) if isinstance(values.get('events'), dict) else None
        result.append(dict(label=label, counts=[values.get('delivery_count'), values.get('accepted_deliveries'),
            values.get('delivered_deliveries'), event_count('open'), event_count('click')],
            rates=[denominator, rate('opened_unique'), rate('clicked_unique'), values.get('shared_mailboxes')]))
    return result


def research_context(references):
    result = []
    for index, item in enumerate(references or (), 1):
        if item.get('basis') not in {'documented_case', 'generic_educational'}:
            continue
        documented = item['basis'] == 'documented_case'
        meta = [dict(label=label, value=item[key]) for key, label in (
            ('brand', 'Marca recreada'), ('documented_brand', 'Marca documentada'), ('country', 'País')) if item.get(key)]
        if item.get('verification'):
            meta.append(dict(label='Verificación', value='Publicación recuperada' if item['verification'] == 'documented' else 'Revisión humana registrada'))
        result.append(dict(label=f'Referencia {index} — ' +
                           ('Caso documentado' if documented else 'Escenario educativo genérico'),
            title=item.get('title'), summary=item.get('summary'), meta=meta,
            features=[f['description'] for f in item.get('features', ())],
            neutralized=[f['description'] + '. ' + f['explanation'] for f in item.get('neutralized_features', ())],
            signals=list(item.get('risk_signals', ())),
            sources=[{key: s.get(key) for key in ('publisher', 'title', 'published_on', 'url')} for s in item.get('sources', ())],
            reference_hash=item.get('reference_hash'), evidence_hash=item.get('evidence_hash'),
            neutralization=item.get('neutralization', '')))
    return result


def educational_guarantee(references):
    """Client-facing assurance based only on the verified, sent evidence projection."""
    references = list(references or ())
    if not references or any(not item.get('neutralization') for item in references):
        return 'Metodología disponible a pedido.'
    documented = [item for item in references if item.get('basis') == 'documented_case' and
                  item.get('verification') and any(source.get('url') for source in item.get('sources', ()))]
    generic = [item for item in references if item.get('basis') == 'generic_educational']
    if len(documented) == len(references):
        return ('Los correos se basaron en casos de phishing reales documentados y se '
                'neutralizaron las partes peligrosas. Metodología y fuentes disponibles a pedido.')
    if len(generic) == len(references):
        return ('Los correos utilizaron escenarios educativos genéricos y se neutralizaron '
                'las partes peligrosas. Metodología disponible a pedido.')
    if documented and len(documented) + len(generic) == len(references):
        return ('Los correos combinaron casos de phishing reales documentados con escenarios '
                'educativos genéricos y se neutralizaron las partes peligrosas. '
                'Metodología y fuentes disponibles a pedido.')
    return 'Metodología disponible a pedido.'


def report_context(organization_name, start, end, closed_at, summary):
    score = number(summary.get('hooklight_risk_score'), maximum=100)
    risk = None
    if score is not None and score.is_integer():
        risk = {**next(b for b in BANDS if score <= b['maximum']), 'value':int(score), 'offset':round(326.7 * (1-score/100), 3)}
    click_rate = number(summary.get('click_percent'), maximum=100)
    area_rows = redact_area_results(summary.get('area_segments') or ())
    age_rows = redact_area_results(summary.get('age_segments') or ())
    segments = [
        dict(title='Por área', rows=clean_segments(area_rows),
             unavailable=[row for row in area_rows if row.get('unavailable_reason')]),
        dict(title='Por sede', rows=clean_segments(summary.get('site_segments')), unavailable=[]),
        dict(title='Por rango de edad', rows=clean_segments(age_rows),
             unavailable=[row for row in age_rows if row.get('unavailable_reason')]),
    ]
    segments = [group for group in segments if group['rows'] or group['unavailable']]
    comparable_groups = [group for group in segments if not group['unavailable']
                         and len({round(row['percent'], 2) for row in group['rows']}) > 1]
    targets = [row['label'] for group in comparable_groups for row in group['rows']
               if row['percent'] > 0 and round(row['percent'], 2) == max(round(r['percent'], 2) for r in group['rows'])]
    segment_gap = bool(comparable_groups)
    target_text = ', '.join(targets[:4]) + (' y otros grupos' if len(targets) > 4 else '')
    first = ('Capacitar primero a los segmentos más expuestos: ' + target_text + '.') if targets else \
        'Repasar las señales de engaño y mantener la práctica de verificar antes de hacer click.'
    reaction, reaction_status = reaction_context(summary.get('reaction_time'))
    main_recommendation = ('Recomendación principal: capacitar primero a los equipos más expuestos '
                           'y volver a medir a las 6–8 semanas.')
    recommendations = [dict(finding='Practicar sobre el diagnóstico',
        title='Diferencias de exposición entre segmentos' if segment_gap else 'La verificación necesita práctica continua',
        action=first + ' Practicar cómo revisar remitentes, dominios y enlaces antes de actuar.' if targets else
               'Realizar ejercicios breves para reconocer señales de engaño y verificar pedidos antes de responder.',
        decision='Designar un referente interno para coordinar la capacitación.',
        coordination='Referente interno y Hooklight.', timing='Fecha de capacitación a acordar.',
        evidence='Revisar las decisiones en los ejercicios y las dudas del equipo.'),
        dict(finding='Comprobar el cambio', title='Volver a medir después de capacitar',
             action='Repetir una simulación y comparar la tasa de click con este punto de partida.',
             decision='Acordar el alcance y autorizar una nueva simulación.',
             coordination='Autoridad de la empresa y Hooklight.', timing='Propuesta: 6–8 semanas después de capacitar.',
             evidence='Comparar resultados con un alcance y dificultad semejantes.'),
        dict(finding='Aplicarlo en el trabajo diario', title='Verificar correos sospechosos reales',
             action='Definir a quién consultar un correo dudoso antes de responder, abrir un enlace o autorizar un pago.',
             decision='Nombrar un contacto de consulta y comunicarlo al equipo.',
             coordination='Referente interno y soporte de la empresa.', timing='Canal y fecha de comunicación a acordar.',
             evidence='Comprobar que el equipo conoce el canal y puede usarlo.')]
    individual_clicks = number(summary.get('individual_clickers'))
    business_consequence = ('En un ataque real, ese primer paso puede facilitar el robo de credenciales, '
                            'un fraude o la entrada de software malicioso, con impacto en los fondos, '
                            'la operación y los datos de tus clientes.')
    if individual_clicks is not None and individual_clicks > 0:
        impact = f'{int(individual_clicks)} personas hicieron click en el engaño. ' + business_consequence
    elif individual_clicks == 0:
        impact = 'No se registraron clicks. Mantener la práctica de verificar ayuda a proteger la operación y los datos de tus clientes.'
    elif number(summary.get('clicked')) is not None:
        impact = (f'{int(summary["clicked"])} destinatarios hicieron click en el engaño. ' + business_consequence
                  if number(summary['clicked']) > 0 else 'No se registraron clicks en esta medición.')
    else:
        impact = 'Sin una población acreditada no se informa una tasa ni se estima un impacto personal.'
    has_bounces = (number(summary.get('unique_bounced')) or 0)>0
    kpis = [dict(label=label, value=pct(value)) for label, key in (
        ('Tasa de apertura', 'open_percent'), ('Tasa de click', 'click_percent'), ('Correos que no llegaron', 'bounce_percent'))
        if (key!='bounce_percent' or has_bounces) and (value := number(summary.get(key), maximum=100)) is not None]
    cover_meta = [dict(label='Fecha de emisión', value=date(summary['generated_at'], date_only=True))] if summary.get('generated_at') else []
    if start is not None and end is not None:
        cover_meta.append(dict(label='Período evaluado', value=cover_period(start, end)))
    if summary.get('authorization_id'):
        cover_meta.append(dict(label='Nº de autorización', value=summary['authorization_id']))
    scope = [dict(label='Canal', value='Correo electrónico')]
    if number(summary.get('recipients')) is not None:
        scope.append(dict(label='Destinatarios', value=str(summary['recipients']) + (' con envío acreditado' if summary.get('cohort_accredited') else ' de la campaña')))
    scope.extend([dict(label='Eventos medidos', value='Envío · Apertura · Click' + (' · Correos que no llegaron' if has_bounces else '')), dict(label='Finalidad', value='Educativa y preventiva')])
    if start is not None and end is not None:
        scope.append(dict(label='Período autorizado', value=f'{date(start)} a {date(end)}'))
    if closed_at is not None:
        scope.append(dict(label='Cierre de resultados', value=date(closed_at)))
    funnel = []
    counts = [number(summary.get(key)) for key in ('recipients', 'opened', 'clicked')]
    if all(v is not None for v in counts) and counts[0] > 0 and counts[0] >= counts[1] >= counts[2]:
        for label, detail, count, cls in zip(('Con envío registrado', 'Aperturas', 'Clicks'),
            ('destinatarios con envío acreditado' if summary.get('cohort_accredited') else 'destinatarios de la campaña', 'destinatarios', 'destinatarios'), counts, ('b1', 'b2', 'b3')):
            funnel.append(dict(label=label, detail=detail, count=int(count), percent=round(count*100/counts[0], 2), cls=cls))
    rate_notes = [
        ('Las tasas cuentan una sola vez a cada destinatario con envío acreditado en el período.' if summary.get('cohort_accredited') else
         'Las tasas cuentan una sola vez a cada destinatario declarado de la campaña.') +
        ' Un envío aceptado no confirma llegada a la bandeja.',
        'Las aperturas incluyen las inferidas por click. El bloqueo de imágenes y las protecciones del correo pueden afectar el registro.',
        'En grupos chicos, pocos casos cambian mucho el porcentaje. Los segmentos y el índice excluyen casillas compartidas; su base puede diferir de las tasas principales.',
        'Un click indica exposición al engaño; no demuestra entrega de credenciales ni acceso real a los sistemas.' +
        (' ' + summary['bounce_basis'] if has_bounces and summary.get('bounce_basis') else ''),
    ]
    time_note = ('Los tiempos y la curva usan el primer evento de cada persona y requieren al menos cinco personas con click y registros suficientes. '
                 'Si la apertura se infiere del click, el intervalo es 0 s y no acredita lectura previa. La primera hora se mide desde el envío.')
    retention_days = number(summary.get('retention_days'))
    retention = (f'Los datos que identifican a las personas se conservan durante el plazo autorizado de {int(retention_days)} días desde el cierre. '
                 'Después se anonimizan cuando se cumplen las condiciones de la autorización. Los informes ya descargados quedan bajo custodia de la empresa.'
                 if retention_days is not None else 'El plazo de conservación de los datos personales es el indicado en la autorización institucional. Los informes descargados quedan bajo custodia de la empresa.')
    volume, donut = None, None
    accepted_summary = None
    if has_bounces and summary.get('cohort_accredited'):
        accepted, clicked, attempts, bounces = (number(summary.get(key)) for key in
            ('recipients','clicked','delivery_attempts','bounce_events'))
        if None not in (accepted,clicked,attempts,bounces) and 0 <= clicked <= accepted <= attempts:
            accepted_summary = dict(accepted=int(accepted),clicked=int(clicked),attempts=int(attempts),bounces=int(bounces))
    sent, recipients, clickers = (number(summary.get(key)) for key in ('sent_deliveries','participant_count','unique_clickers'))
    if sent is not None and recipients is not None and recipients>0 and clickers is not None and clickers<=recipients:
        personal = summary.get('individual_recipient_count')==recipients and summary.get('shared_mailbox_count')==0
        aligned = summary.get('recipients')==recipients and summary.get('clicked')==clickers
        volume = dict(sent=int(sent), recipients=int(recipients), clickers=int(clickers),
                      unit='personas' if personal else 'destinatarios', rate=click_rate if aligned else None,
                      sent_scope_known=aligned and summary.get('cohort_accredited',False))
        if personal and aligned:
            donut = dict(total=int(recipients), clicks=int(clickers), remainder=int(recipients-clickers),
                         dash=round(282.743*clickers/recipients,3))
    curve = click_curve_context(summary.get('click_timeline'))
    emails = list(summary.get('sent_emails', ()))
    # The database reader selects the most-clicked executed variant. Old callers
    # with several unranked examples cannot establish a representative example.
    if len(emails)>1:
        emails = [{**max(emails, key=lambda email: email['click_users']), 'variant_count':len(emails)}] if all(number(e.get('click_users')) is not None for e in emails) else []
    emails = [{**email, 'label':'Ejemplo del correo enviado'} for email in emails]
    sections = ['alcance']
    if funnel or reaction or curve or click_rate is not None:
        sections.append('resultados')
    if segments or emails:
        sections.append('detalle')
    sections.extend(['recomendaciones','propuesta'])
    if volume and volume['clickers'] > 0:
        impact = business_consequence
    elif volume and volume['clickers'] == 0:
        impact = 'No se registraron clicks en esta medición. Mantener la práctica de verificar ayuda a proteger los fondos, la operación y los datos de tus clientes.'
    positive_segments = []
    area_group = next((group for group in segments if group['title'] == 'Por área'), None)
    if area_group and not area_group['unavailable'] and len(area_group['rows']) > 1:
        lowest = min(row['percent'] for row in area_group['rows'])
        if lowest < max(row['percent'] for row in area_group['rows']):
            names = ', '.join(row['label'] for row in area_group['rows'] if row['percent'] == lowest)
            positive_segments.append((f'{names}: sin clicks registrados. Conviene conocer cómo revisaron el mensaje para identificar prácticas que puedan compartirse.' if lowest == 0 else
                                      f'{names}: menor tasa de click ({pct(lowest)}). Conviene conversar con el equipo para conocer cómo revisó el mensaje y qué puede compartirse.'))
    reading_groups = [dict(title='Sobre las tasas', points=rate_notes),
                      dict(title='Sobre el tiempo', points=[time_note]),
                      dict(title='Sobre la retención', points=[retention])]
    return dict(organization=organization_name, campaign_title=summary.get('campaign_title'), organization_cuit=summary.get('organization_cuit'), cover_meta=cover_meta, authorization_id=summary.get('authorization_id'),
        scope=scope, risk=risk, bands=BANDS, click_percent=click_rate, impact=impact, kpis=kpis, main_recommendation=main_recommendation,
        contact=CONTACT, watermark_uri=report_watermark()[0], volume=volume, donut=donut,
        section_numbers={key:f'{i:02}' for i,key in enumerate(sections,1)},
        thermometer=(dict(x=round(20+click_rate*3,2), anchor='start' if click_rate<15 else 'end' if click_rate>85 else 'middle') if click_rate is not None else None),
        click_curve=curve,
        diagnosis_close=('En resumen, los clicks registrados muestran la necesidad de reforzar la verificación antes de actuar. '
                         'Conviene capacitar y volver a medir con una nueva autorización para comprobar la evolución.' if click_rate is not None and click_rate > 0 else
                         'En resumen, no se registraron clicks en esta medición; esto no garantiza ausencia de riesgo. '
                         'Conviene mantener la práctica de verificación y acordar una nueva medición autorizada.' if click_rate == 0 else
                         'En resumen, los datos disponibles no permiten concluir sobre la tasa de click. '
                         'Conviene revisar la evidencia antes de definir la capacitación y otra medición autorizada.'),
        funnel=funnel, reaction=reaction, reaction_status=reaction_status, segments=segments, accepted_summary=accepted_summary,
        long_segments=len(segments) > 2 or any(len(group['rows']) + len(group['unavailable']) > 10 for group in segments),
        positive_segments=positive_segments,
        emails=emails, recommendations=recommendations, plans=PLANS,
        educational_guarantee=educational_guarantee(summary.get('research_references')),
        reading_groups=reading_groups, retention=retention)


@lru_cache(maxsize=1)
def _environment():
    from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
    environment = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(('html', 'xml')),
                              undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    environment.filters['pct'] = pct
    return environment


def build_client_report_html(organization_name, start, end, closed_at, summary, *, partner_brand=None):
    from .product_offer import product_offer

    contact = partner_brand or summary.get('request_contact')
    request_contact = ({
        'name': contact.get('legal_name') or contact.get('name'),
        'email': contact.get('support_email'),
        'phone': contact.get('phone'),
    } if contact else {
        'name': 'Hooklight', 'email': product_offer()['support_email'], 'phone': None,
    })
    return _environment().get_template('final_report.html').render(
        **report_context(organization_name, start, end, closed_at, summary),
        offer=product_offer(partner_brand), partner_brand=partner_brand, request_contact=request_contact)


def _blocked_url_fetcher(url, *args, **kwargs):
    for uri, data in (report_logo(), report_watermark()):
        if url == uri:
            from weasyprint.urls import URLFetcherResponse
            return URLFetcherResponse(url, body=data, headers={'Content-Type':'image/png'})
    raise ValueError('El informe no admite recursos de red ni archivos externos.')


def render_client_report_pdf(html, *, partner_logo=None):
    from weasyprint import HTML
    from weasyprint.urls import URLFetcherResponse

    def fetch(url, *args, **kwargs):
        if partner_logo and url == partner_logo and url.startswith('data:image/png;base64,'):
            from base64 import b64decode
            return URLFetcherResponse(url, body=b64decode(url.split(',', 1)[1], validate=True),
                                      headers={'Content-Type': 'image/png'})
        return _blocked_url_fetcher(url, *args, **kwargs)

    return HTML(string=html, url_fetcher=fetch).write_pdf()
