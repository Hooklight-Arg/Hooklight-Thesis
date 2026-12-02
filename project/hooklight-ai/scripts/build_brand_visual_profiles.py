"""Build original email compositions from the reviewed catalog and cached logos.

No network requests, spreadsheet changes, private contacts or email copies.
Run with the API directory on PYTHONPATH and an explicit public catalog workbook.
"""
import argparse
import colorsys
import hashlib
import json
from pathlib import Path
from PIL import Image
from app.brand_visual_identity import ROOT, PROFILES
from app.simulation_workbook import parse_brand_catalog


def luminance(rgb):
    values=[v/255 for v in rgb]
    values=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in values]
    return sum(v*w for v,w in zip(values,(.2126,.7152,.0722)))


def hex_color(rgb):return '#'+''.join(f'{v:02x}' for v in rgb)


def composition(sector):
    sector=sector.casefold()
    if any(v in sector for v in ('bancario','financiero','contable','impositivo','seguros')):return 'formal','Arial'
    if any(v in sector for v in ('logística','transporte','energía','telecomunicaciones')):return 'service','Arial'
    if any(v in sector for v in ('comercio','retail','gastronomía','consumo')):return 'commerce','Verdana'
    if any(v in sector for v in ('educación','salud','turismo','entretenimiento')):return 'card','Tahoma'
    if any(v in sector for v in ('tecnología','inteligencia','redes')):return 'digital','Segoe UI'
    return 'institutional','Arial'


def build(workbook,output):
    catalog={b['normalized_name']:b for b in parse_brand_catalog(workbook.read_bytes())}
    entries=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'));profiles={}
    missing=sorted(set(catalog)-set(entries))
    if missing:raise ValueError('Faltan logos cacheados: '+', '.join(missing))
    for key,item in entries.items():
        path=ROOT/item['file'];data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('Logo alterado: '+key)
        with Image.open(path) as image:
            original_width=image.width
            sample=image.convert('RGBA');sample.thumbnail((96,96))
            counts={}
            for r,g,b,a in sample.getdata():
                if a<180:continue
                rgb=tuple(round(v/24)*24 for v in (r,g,b));rgb=tuple(min(255,v) for v in rgb)
                if max(rgb)>240 and min(rgb)>220:continue
                counts[rgb]=counts.get(rgb,0)+1
            candidates=[(n*(.25+colorsys.rgb_to_hsv(*(v/255 for v in rgb))[1]),rgb) for rgb,n in counts.items()]
            accent=max(candidates,default=(0,(40,55,70)))[1]
        curated=PROFILES.get('microsoft 365' if key=='microsoft' else key)
        if curated:
            color=curated[1];accent=tuple(int(color[i:i+2],16) for i in (1,3,5))
        # Preserve brand colors, choosing readable CTA text instead of muddying
        # bright yellow/orange logos into brown buttons.
        button=accent
        foreground='#ffffff' if 1.05/(luminance(button)+.05)>=4.5 else '#000000'
        link=accent
        while 1.05/(luminance(link)+.05)<4.5:link=tuple(int(v*.94) for v in link)
        sector=catalog.get(key,{}).get('sector') or ('Seguros' if ' art' in ' '+key else 'Servicios')
        layout,font=composition(sector)
        context=catalog.get(key,{}).get('local_context')
        profiles[key]={'name':item['name'],'logo_sha256':item['sha256'],
            'accent':hex_color(accent),'button_background':hex_color(button),'button_foreground':foreground,'link_color':hex_color(link),
            'surface':hex_color(tuple(round(v*.06+255*.94) for v in accent)),
            'font':font,'layout':layout,'logo_width':min(100,max(24,original_width)),
            'sector':sector,'functional_scope':('Consulta de una comunicación del servicio. Contexto público del catálogo: '+context) if context else 'Consulta de una comunicación administrativa del servicio; no inventar incidentes ni solicitudes de datos.',
            'palette_source':'curated_project_profile' if curated else 'sampled_cached_logo','composition_source':'hooklight_original_by_sector',
            'official_email_template':False}
    output.write_text(json.dumps({'version':2,'catalog_count':len(catalog),'profiles':profiles},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'catalog_brands':len(catalog),'visual_profiles':len(profiles),'missing_logos':missing,'output':str(output)}))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--workbook',required=True,type=Path)
    parser.add_argument('--output',type=Path,default=ROOT.parent.parent/'brand_visual_profiles.json')
    args=parser.parse_args();build(args.workbook,args.output)
