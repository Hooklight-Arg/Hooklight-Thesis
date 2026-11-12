"""Keyless discovery of candidate publications from admitted issuers only."""
import re,time
from html import unescape
from .brand_reference import fetch_public,validate_url,ReferenceError
from .models import EnrichmentSource
from .research_v2 import normalized

FEEDS=('https://www.fiscales.gob.ar/feed/','https://www.welivesecurity.com/feed/','https://www.mendoza.gov.ar/prensa/feed/')
_cache={}


class AdmittedFeedSearch:
    def search(self,query):
        from .phishing_research import PUBLISHERS
        names=re.findall(r'"([^"]+)"',query)
        terms={normalized(n) for n in names}
        results=[]
        for url in FEEDS:
            try:
                validate_url(url,list(PUBLISHERS))
                cached=_cache.get(url)
                if cached and cached[0]>time.monotonic():
                    if cached[1] is None:continue
                    body=cached[1]
                else:
                    document=fetch_public(url,list(PUBLISHERS),'feed',timeout_seconds=4)
                    validate_url(document['url'],list(PUBLISHERS));body=document['text']
                    _cache[url]=(time.monotonic()+900,body)
                # No XML entity expansion, embedded HTML execution or following links.
                for item in re.findall(r'<item\b[^>]*>(.*?)</item>',body,re.I|re.S)[:40]:
                    text=normalized(unescape(re.sub('<[^>]+>',' ',item)))
                    if not any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',text) for term in terms):continue
                    if not re.search(r'phishing|fraud|estafa|suplant|apocrif|correo falso',text):continue
                    link=re.search(r'<link>\s*(?:<!\[CDATA\[)?(https://[^<\s\]]+)',item,re.I)
                    title=re.search(r'<title>(.*?)</title>',item,re.I|re.S)
                    if not link or not title:continue
                    validate_url(link[1],list(PUBLISHERS))
                    results.append(EnrichmentSource(url=link[1],title=unescape(re.sub('<[^>]+>','',title[1])).strip()[:300],description=''))
            except (ReferenceError,ValueError,OSError):
                _cache[url]=(time.monotonic()+300,None)
                continue
        return results[:8]
