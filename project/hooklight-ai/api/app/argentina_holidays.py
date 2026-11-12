"""Offline national/banking rules; annual government exceptions stay explicit.

Law 27.399 art.1/6; optional weekend moves (Decree 614/2025) and tourism
days are never guessed. Verified annual overrides take precedence over rules.
"""
from datetime import date, timedelta


def easter(year):
    # Gregorian computus (Meeus/Jones/Butcher).
    a=year%19;b=year//100;c=year%100;d=b//4;e=b%4
    f=(b+8)//25;g=(b-f+1)//3;h=(19*a+b-d-g+15)%30
    i=c//4;k=c%4;l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451
    return date(year,(h+l-7*m+114)//31,(h+l-7*m+114)%31+1)


def annual_days(year):
    if not 2026<=year<=2099:raise ValueError('Año fuera del calendario admitido.')
    result={}
    def add(day,name,kind='national'):
        key=day.isoformat()
        if key in result:
            result[key]['name']+=' / '+name
            if kind=='national':result[key]['kind']=kind
        else:result[key]={'name':name,'kind':kind}
    for month,day,name in [(1,1,'Año Nuevo'),(3,24,'Memoria por la Verdad y la Justicia'),(4,2,'Malvinas'),
        (5,1,'Día del Trabajador'),(5,25,'Revolución de Mayo'),(6,20,'Belgrano'),(7,9,'Independencia'),
        (12,8,'Inmaculada Concepción'),(12,25,'Navidad')]:add(date(year,month,day),name)
    for month,day,name in [(6,17,'Güemes'),(8,17,'San Martín'),(10,12,'Diversidad Cultural'),(11,20,'Soberanía Nacional')]:
        at=date(year,month,day)
        if at.weekday() in (1,2):at-=timedelta(days=at.weekday())
        elif at.weekday() in (3,4):at+=timedelta(days=7-at.weekday())
        add(at,name)
    sunday=easter(year)
    add(sunday-timedelta(days=48),'Carnaval');add(sunday-timedelta(days=47),'Carnaval')
    add(sunday-timedelta(days=2),'Viernes Santo')
    # Banks close on Holy Thursday and their annual industry holiday.
    add(sunday-timedelta(days=3),'Jueves Santo · bancario','bank')
    add(date(year,11,6),'Día del Bancario','bank')
    return dict(sorted(result.items()))
