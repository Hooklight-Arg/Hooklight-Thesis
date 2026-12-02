"""Campaign planning policy. Pure, deterministic, no approval or transport side effects."""
import hashlib
import json
import random
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Argentina/Buenos_Aires')
CALENDAR = json.loads(Path(__file__).with_name('campaign_holidays_ar.json').read_text(encoding='utf-8'))


def normalize(value):
    from .brand_matching import normalize_brand_name
    return normalize_brand_name(value or '')


def brand_policy(brand):
    name=normalize(brand)
    if name in {'arca','afip','anses'}: return 'public'
    if name in {'banco galicia','galicia','banco nacion','santander','bbva','banco santander','banco macro','macro','banco provincia','banco patagonia'}:
        return 'bank'
    if name in {'microsoft','microsoft 365','office 365','mercado pago','mercadopago','edemsa','google','google workspace','hooklight',
                'mesa de ayuda','gestion documental','avisos administrativos','coordinacion interna'}:
        return 'digital'
    raise ValueError('Definí la política de feriados de la marca: '+str(brand))


def holiday(day, config=None):
    if str(day.year) not in CALENDAR['years']:
        raise ValueError('No hay calendario de feriados verificado para '+str(day.year)+'.')
    if config and day.isoformat() in config['holiday_extras']:return {'name':config['holiday_extras'][day.isoformat()],'kind':'national','custom':True}
    return CALENDAR['days'].get(day.isoformat())


def may_send(day, brand, config=None):
    h=holiday(day,config)
    if h and config and (h.get('custom') or config['holidays_mode']=='all'):return False
    if not h:return True
    # Brand classification only resolves a holiday exception. Ordinary days
    # and the stricter all-holidays rule need no invented brand classification.
    policy=brand_policy(brand)
    return policy=='digital' or (policy=='public' and h['kind']=='bank')


def validate_period(start,end,approval_at,*,window=None,config=None):
    from .platform_settings import settings
    config=config or settings()[0]
    window=window or (config['work_start'],config['work_end'])
    if approval_at.tzinfo is None:raise ValueError('La aprobación requiere zona horaria.')
    if start < approval_at.astimezone(TZ).date()+timedelta(days=7):
        raise ValueError('El inicio debe ser al menos una semana después de la aprobación.')
    if end<start or (end-start).days>366:raise ValueError('El período de campaña no es válido.')
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    if sum(d.weekday()<5 for d in days)<5:raise ValueError('La duración mínima es de 5 días de lunes a viernes.')
    lo,hi=map(time.fromisoformat,window)
    if not time.fromisoformat(config['allowed_start'])<=lo<hi<=time.fromisoformat(config['allowed_end']):raise ValueError('La franja preferida debe estar dentro del horario permitido de Configuración.')
    for day in days:holiday(day)
    return days,lo.hour*60+lo.minute,hi.hour*60+hi.minute


def plan(entries,start,end,approval_at,*,window=None,seed='hooklight-v2',now=None,history=(),occupied=(),config=None):
    from .platform_settings import settings
    config=config or settings()[0]
    days,low,high=validate_period(start,end,approval_at,window=window,config=config)
    rng=random.Random(hashlib.sha256(str(seed).encode()).hexdigest())
    groups=defaultdict(list)
    key=lambda row:str(row.get('frequency_key') or row['participant_id'])
    completed={(key(h),str(h['email_id'])) for h in history}
    history_by=defaultdict(list)
    for h in history:history_by[key(h)].append(h)
    for entry in entries:
        if (key(entry),str(entry['email_id'])) not in completed:
            groups[key(entry)].append(dict(entry))
    used_slots=set(occupied);by_day=defaultdict(list);warnings=[]
    for pid,items in sorted(groups.items()):
        previous=history_by[pid]
        weekly=Counter(date.fromisoformat(h['local_date']).isocalendar()[:2] for h in previous)
        used_days={date.fromisoformat(h['local_date']) for h in previous}
        history_days=Counter(date.fromisoformat(h['local_date']) for h in previous)
        shared=items[0]['recipient_type']=='shared_mailbox'
        eligible={id(item):[d for d in days if d.weekday()<5 and may_send(d,item['brand'],config)
            and (shared or history_days[d]<config['daily_max']) and (not now or d>=now.astimezone(TZ).date())] for item in items}
        # Most restricted brands first. Augmenting paths avoid a digital email
        # consuming the only eligible day for a holiday-sensitive brand.
        rng.shuffle(items);items.sort(key=lambda item:len(eligible[id(item)]))
        graph=defaultdict(list);source=('source',);sink=('sink',)
        def edge(a,b,cap):
            graph[a].append([b,cap,len(graph[b])]);graph[b].append([a,0,len(graph[a])-1])
        for item in items:
            inode=('item',id(item));edge(source,inode,1)
            options=eligible[id(item)][:];rng.shuffle(options)
            for day in options:edge(inode,('day',day),1)
        for day in days:
            week=day.isocalendar()[:2]
            edge(('day',day),('week',week),len(items) if shared else max(0,config['daily_max']-history_days[day]))
        week_edges=[]
        for week in sorted({d.isocalendar()[:2] for d in days}):
            minimum=max(0,config['weekly_min']-weekly[week])
            maximum=len(items) if shared else max(0,config['weekly_max']-weekly[week])
            node=('week',week)
            edge(node,sink,maximum if shared else min(minimum,maximum))
            week_edges.append((node,len(graph[node])-1,maximum))
        from collections import deque
        flow=0;minimum_phase=not shared
        while flow<len(items):
            queue=deque([source]);parents={source:None}
            while queue and sink not in parents:
                node=queue.popleft()
                for index,(nxt,capacity,_) in enumerate(graph[node]):
                    if capacity>0 and nxt not in parents:parents[nxt]=(node,index);queue.append(nxt)
            if sink not in parents:
                if minimum_phase:
                    # Fill each week's minimum first. Residual paths can move
                    # earlier assignments when a more restricted brand needs
                    # their day. Only then admit the remaining weekly capacity.
                    for node,index,maximum in week_edges:
                        link=graph[node][index]
                        used=graph[sink][link[2]][1]
                        link[1]=maximum-used
                    minimum_phase=False
                    continue
                raise ValueError('No hay días suficientes para respetar frecuencia y feriados por persona.')
            node=sink
            while node!=source:
                previous,index=parents[node];link=graph[previous][index]
                link[1]-=1;graph[node][link[2]][1]+=1;node=previous
            flow+=1
        assignments={}
        for item in items:
            day=next(link[0][1] for link in graph[('item',id(item))] if link[0][0]=='day' and link[1]==0)
            assignments[id(item)]=day;weekly[day.isocalendar()[:2]]+=1
        for item in items:by_day[assignments[id(item)]].append(item)
        if not shared and any(not config['weekly_min']<=weekly[w]<=config['weekly_max'] for w in {d.isocalendar()[:2] for d in days if d.weekday()<5}):
            warnings.append(f"El volumen o las semanas parciales impiden alcanzar {config['weekly_min']}–{config['weekly_max']} correos por semana para {pid}.")
    result=[];used_minutes=defaultdict(set)
    for h in history:
        at=datetime.fromisoformat(h['scheduled_at']).astimezone(TZ)
        used_minutes[key(h)].add(at.hour*60+at.minute)
    for day,items in sorted(by_day.items()):
        rng.shuffle(items)
        for item in items:
            pid=key(item)
            slots=[m for m in range(low,high) if (day,m) not in used_slots and m not in used_minutes[pid]
                   and (not now or datetime.combine(day,time(m//60,m%60),TZ)>now)]
            if not slots:raise ValueError('La franja horaria no tiene capacidad; ampliá las fechas o el horario.')
            minute=rng.choice(slots);used_slots.add((day,minute));used_minutes[pid].add(minute)
            at=datetime.combine(day,time(minute//60,minute%60),TZ)
            result.append({**item,'scheduled_at':at.isoformat(),'local_date':day.isoformat(),
                           'is_working_hours':_minute(config['work_start'])<=minute<_minute(config['work_end']),'status':'planned'})
    result.sort(key=lambda r:(r['scheduled_at'],str(r['email_id']),str(r['participant_id'])))
    sequence={pid:max((int(h.get('sequence_number',0)) for h in old),default=0) for pid,old in history_by.items()}
    for row in result:
        pid=str(row['participant_id']);sequence[pid]=sequence.get(pid,0)+1;row['sequence_number']=sequence[pid]
    return result,list(dict.fromkeys(warnings))

def _minute(value):
    t=time.fromisoformat(value);return t.hour*60+t.minute
