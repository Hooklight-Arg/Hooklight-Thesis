"""Cache small public brand icons from catalog-owned websites; no runtime fetching."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import ipaddress
import json
from pathlib import Path
import socket
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from PIL import Image


def public_url(url):
    parsed=urlsplit(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443):
        raise ValueError('Public HTTPS resource required')
    for result in socket.getaddrinfo(parsed.hostname,443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(result[4][0]).is_global:raise ValueError('Private address rejected')
    return url


class Redirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,public_url(newurl))


class Icons(HTMLParser):
    def __init__(self):super().__init__();self.items=[];self.refresh=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);rel=a.get('rel','').lower()
        if tag=='link' and ('icon' in rel) and a.get('href'):
            priority=0 if 'apple-touch' in rel else 1
            self.items.append((priority,a['href']))
        if tag=='meta' and a.get('http-equiv','').lower()=='refresh':
            content=a.get('content','');start=content.lower().find('url=')
            if start>=0:self.refresh=content[start+4:].strip().strip('\"\'')


def get(url,limit):
    with build_opener(Redirects()).open(Request(public_url(url),headers={'User-Agent':'Mozilla/5.0 (compatible; Hooklight public brand asset preparation)','Accept':'*/*'}),timeout=6) as response:
        data=response.read(limit+1)
        if len(data)>limit:raise ValueError('Asset too large')
        return data,response.geturl()


def cache(row,output):
    website=row['website'];candidates=[row['asset_url']] if row.get('asset_url') else []
    try:
        html,final=get(website,1200000);parser=Icons();parser.feed(html.decode('utf-8',errors='replace'))
        if parser.refresh:
            html,final=get(urljoin(final,parser.refresh),1200000);parser=Icons();parser.feed(html.decode('utf-8',errors='replace'))
        candidates.extend(urljoin(final,url) for _,url in sorted(parser.items))
    except Exception:pass
    candidates.extend(urljoin(website,path) for path in ['/apple-touch-icon.png','/favicon.ico','/favicon.png','/arquivos/favicon.ico','/arquivos/favicon.png'])
    errors=[]
    for url in list(dict.fromkeys(candidates))[:5]:
        if url.lower().split('?')[0].endswith('.svg'):continue
        try:
            data,actual=get(url,600000)
            with Image.open(BytesIO(data)) as source:
                if source.format not in ('PNG','ICO','JPEG','WEBP') or source.width*source.height>4000000:raise ValueError('Unsupported raster')
                image=source.convert('RGBA');image.thumbnail((72,72),Image.Resampling.LANCZOS)
                content=BytesIO();image.save(content,format='PNG',optimize=True);png=content.getvalue()
            filename=hashlib.sha256(row['key'].encode()).hexdigest()[:20]+'.png';(output/filename).write_bytes(png)
            return row['key'],dict(name=row['name'],file=filename,website=website,source_url=actual,sha256=hashlib.sha256(png).hexdigest())
        except Exception as error:errors.append(type(error).__name__)
    return row['key'],dict(name=row['name'],website=website,unavailable=True,errors=errors)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--sources',required=True,type=Path);parser.add_argument('--output',required=True,type=Path);parser.add_argument('--report',required=True,type=Path);parser.add_argument('--contrast-only',action='store_true');args=parser.parse_args()
    rows=json.loads(args.sources.read_text(encoding='utf-8'));args.output.mkdir(parents=True,exist_ok=True)
    manifest_path=args.output/'manifest.json';manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    results={};pending=[r for r in rows if not (manifest.get(r['key'],{}).get('file') and (args.output/manifest[r['key']]['file']).exists())]
    if args.contrast_only:pending=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures=[pool.submit(cache,row,args.output) for row in pending]
        for index,future in enumerate(as_completed(futures),1):
            key,result=future.result();results[key]=result
            if not result.get('unavailable'):manifest[key]=result
            if index%10==0:print(json.dumps({'checked':index,'pending_total':len(pending),'logos_cached':len(manifest)}),flush=True)
    for entry in manifest.values():
        with Image.open(args.output/entry['file']) as image:
            rgba=image.convert('RGBA');pixels=[rgba.getpixel((x,y)) for y in range(rgba.height) for x in range(rgba.width)];visible=[p for p in pixels if p[3]>32]
        if visible and sum(p[3]<32 for p in pixels)>len(pixels)*.15 and sum(min(p[:3])>210 for p in visible)>len(visible)*.55:entry['background']='#1e293b'
        else:entry.pop('background',None)
    temporary=args.output/'manifest.tmp';temporary.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(manifest_path);args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps({'cached':len(manifest),'checked':len(rows),'results':results},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'cached':len(manifest),'catalog_brands':len(rows),'unavailable':[r['name'] for r in results.values() if r.get('unavailable')]}))


if __name__=='__main__':main()
