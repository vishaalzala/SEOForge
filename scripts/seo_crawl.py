"""Bounded read-only audit of an explicitly authorized public site or loopback fixture."""
import argparse
from collections import deque
from datetime import datetime, timezone
import ipaddress
import json
import re
import socket
import time
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from xml.etree import ElementTree
from inspect_html import inspect_html

UA = 'SEOForgeAudit/0.3'
MAX_BODY = 1024 * 1024
BLOCKED = {'admin','smartadmin','dashboard','account','accounts','login','logout','signin','signout','checkout','cart','payment','payments','api','auth','delete','unsubscribe','wp-admin','wp-login.php','wp-json','portal','download','export'}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def origin(url):
    p = urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.password is not None:
        raise ValueError('Use HTTP(S) URL without credentials')
    return p.scheme + '://' + p.netloc.lower()

def private_path(path):
    return any(s.lower() in BLOCKED for s in unquote(path).split('/'))

def scoped_url(raw, base, approved, sitemap=False):
    if not isinstance(raw,str) or not raw or len(raw)>2048 or any(ord(c)<32 for c in raw):
        return None
    try:
        p=urlsplit(urljoin(base,raw))
        if origin(p.geturl())!=approved or p.query or private_path(p.path):
            return None
        decoded=unquote(p.path or '/')
        if '%' in decoded or '\\' in decoded or any(s in ('.','..') for s in decoded.split('/')):
            return None
        if sitemap:
            if not decoded.lower().endswith('.xml'): return None
        elif re.search(r'\.(?:pdf|zip|exe|png|jpe?g|gif|svg|webp|mp4|css|js|json|xml|txt)$',decoded,re.I):
            return None
        return urlunsplit((p.scheme,p.netloc.lower(),p.path or '/','',''))
    except ValueError:
        return None

def check_address(approved, local_fixture):
    p=urlsplit(approved)
    if local_fixture:
        if p.hostname not in ('127.0.0.1','::1'):
            raise ValueError('Fixture mode requires a literal loopback address')
        return
    if p.scheme!='https': raise ValueError('Public audit requires HTTPS')
    addresses=socket.getaddrinfo(p.hostname,p.port or 443,type=socket.SOCK_STREAM)
    if not addresses or not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Public audit requires globally routable host addresses')

def fetch(url):
    req=Request(url,headers={'User-Agent':UA,'Accept':'text/html, application/xml, text/plain'})
    try:
        try: response=build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=10)
        except HTTPError as exc: response=exc
        with response:
            status=response.code
            headers={k.lower():v for k,v in response.headers.items()}
            body=response.read(MAX_BODY+1) if status==200 else b''
            if len(body)>MAX_BODY: return {'status':status,'headers':headers,'body':None,'error':'body_limit'}
            return {'status':status,'headers':headers,'body':body}
    except (URLError,TimeoutError,OSError):
        return {'status':None,'headers':{},'body':None,'error':'request_failed'}

def read_sitemap(body):
    if not isinstance(body,bytes) or b'<!DOCTYPE' in body.upper() or b'<!ENTITY' in body.upper():
        raise ValueError('Unsupported sitemap XML')
    root=ElementTree.fromstring(body)
    kind=root.tag.rsplit('}',1)[-1]
    if kind not in ('urlset','sitemapindex'): raise ValueError('Unknown sitemap root')
    child_kind='url' if kind=='urlset' else 'sitemap'
    entries=[(c.text or '').strip() for item in root if item.tag.rsplit('}',1)[-1]==child_kind for c in item if c.tag.rsplit('}',1)[-1]=='loc']
    if len(entries)>50000: raise ValueError('Sitemap entry limit')
    return kind,[e for e in entries if e]

def robot_rules(body):
    """Conservative subset: block all disallowed prefixes, regardless of agent group."""
    rules=[]; maps=[]
    for line in body.decode('utf8','replace').splitlines():
        key,sep,value=line.split('#',1)[0].partition(':')
        if not sep:continue
        key,value=key.strip().lower(),value.strip()
        if key=='disallow' and value:
            if any(c in value for c in ('*','$','%')) or not value.startswith('/'):
                raise ValueError('Complex robots policy; use a verified crawler/export')
            rules.append(value)
        elif key=='sitemap' and value:maps.append(value)
        elif key=='crawl-delay' and value:
            # Conservative: do not ignore a site-defined delay.
            try: delay=float(value)
            except ValueError: raise ValueError('Unsupported crawl delay') from None
            if not 0<=delay<=10:raise ValueError('Crawl delay exceeds audit bounds')
            rules.append(('delay',delay))
        elif key=='request-rate' and value:
            raise ValueError('Request-rate policy requires external verified crawler')
    delays=[v[1] for v in rules if isinstance(v,tuple)]
    return [v for v in rules if isinstance(v,str)],maps,max(delays,default=0)

def summarize_html(text,url,approved,headers):
    data=inspect_html(text)
    directives=[m.get('content') or '' for m in data['meta'] if (m.get('name') or '').lower() in ('robots','googlebot')]
    header=headers.get('x-robots-tag','')
    # A crawler-specific header requires human verification; don't assert noindex from another bot's policy.
    uncertain=':' in header
    if not uncertain:directives.append(header)
    noindex=any(re.search(r'\b(?:noindex|none)\b',v,re.I) for v in directives)
    links=sorted(set(x for v in data['links'] if (x:=scoped_url(v,url,approved))))
    return {'html_checked':True,'titles':[x[:240] for x in data['titles']],
            'description_count':sum((m.get('name') or '').lower()=='description' and bool(m.get('content')) for m in data['meta']),
            'h1_count':sum(h['level']=='h1' for h in data['headings']),
            'noindex':True if noindex else None if uncertain else False,
            'canonicals':[scoped_url(v,url,approved) or '[outside-scope-or-invalid]' for v in data['canonicals']],
            'links':links[:1000],'links_truncated':len(links)>1000,
            'images_missing_alt':sum('alt' not in m for m in data['images']),
            'json_ld_syntax_errors':sum(not x['syntax_valid'] for x in data['json_ld'])}

def crawl(start,approved,*,limit=30,delay=1.0,local_fixture=False):
    if origin(approved)!=approved or origin(start)!=approved:raise ValueError('Approval must equal exact origin')
    if type(limit) is not int or not 1<=limit<=100 or not 1<=delay<=10:raise ValueError('Invalid page or delay bound')
    check_address(approved,local_fixture)
    first=scoped_url(start,start,approved)
    if not first:raise ValueError('Start URL outside public scope')
    def get(url):
        check_address(approved,local_fixture)
        time.sleep(delay)
        return fetch(url)
    def blocked(note):
        return {'origin':approved,'collected_at':datetime.now(timezone.utc).isoformat(),'pages':[],
                'sitemap_urls':[],'sitemap_status':'not_checked','coverage':'blocked','notes':[note]}
    robot=get(approved+'/robots.txt')
    if robot['status'] in (404,410): rules,declared,site_delay=[],[],0
    elif robot['status']==200 and robot['body'] is not None:
        try:rules,declared,site_delay=robot_rules(robot['body'])
        except ValueError as exc:return blocked(str(exc))
    else:return blocked('robots.txt unavailable; audit stopped')
    delay=max(delay,site_delay)
    def allowed(url):return not any(unquote(urlsplit(url).path).startswith(r) for r in rules)
    urls=[]; outside=0; private=0; status='not_checked'; incomplete=False
    maps=deque(dict.fromkeys([*declared[:5],approved+'/sitemap.xml']))
    if len(declared)>5:incomplete=True
    seen_maps=set()
    while maps and len(seen_maps)<5:
        raw=maps.popleft(); candidate=scoped_url(raw,approved+'/',approved,sitemap=True)
        if not candidate or not allowed(candidate):
            incomplete=True;continue
        if candidate in seen_maps:continue
        seen_maps.add(candidate)
        response=get(candidate)
        if response['status']!=200 or response['body'] is None:
            if candidate!=approved+'/sitemap.xml' or response['status'] not in (404,410):incomplete=True
            continue
        try:kind,entries=read_sitemap(response['body'])
        except (ValueError,ElementTree.ParseError):
            status='invalid';continue
        if status!='invalid':status='observed'
        if kind=='sitemapindex':
            maps.extend(entries[:100]);incomplete=incomplete or len(entries)>100
        else:
            for v in entries:
                target=scoped_url(v,approved+'/',approved)
                if target:urls.append(target)
                else:
                    outside+=1
                    try:
                        if origin(v)==approved and private_path(urlsplit(v).path):private+=1
                    except ValueError:pass
    urls=sorted(set(urls))
    if (maps or incomplete or len(urls)>5000) and status=='observed':status='partial'
    urls=urls[:5000]
    queue=deque([first,*urls[:limit]]);seen=set();pages=[]
    while queue and len(pages)<limit:
        url=queue.popleft()
        if url in seen:continue
        seen.add(url)
        if not allowed(url):
            pages.append({'url':url,'status':None,'html_checked':False,'blocked':'robots'});continue
        response=get(url);h=response['headers']
        row={'url':url,'status':response['status'],'html_checked':False}
        if response.get('error'):row['error']=response['error']
        if response['status'] in (301,302,303,307,308):
            row['redirect_to']=scoped_url(h.get('location',''),url,approved)
            if row['redirect_to']:queue.append(row['redirect_to'])
        if response['status']==200 and response['body'] is not None and 'text/html' in h.get('content-type','').lower():
            try:
                row.update(summarize_html(response['body'].decode('utf8','replace'),url,approved,h))
                queue.extend(x for x in row['links'] if x not in seen)
            except (ValueError,RecursionError):row['error']='parse_failed'
        pages.append(row)
    return {'origin':approved,'collected_at':datetime.now(timezone.utc).isoformat(),'pages':pages,'sitemap_urls':urls,
            'sitemap_status':status,'sitemap_out_of_scope_count':outside,'sitemap_private_route_candidates':private,
            'coverage':'bounded','remaining_candidates':len(set(queue)-seen|set(urls)-seen),
            'notes':['Source HTML only; rendered content, indexing and full coverage not verified','Conservative robots subset may skip allowed pages; complex rules stop audit','Not a hosted network service; run only in an authorized local environment']}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('url');p.add_argument('--approved-origin',required=True)
    p.add_argument('--limit',type=int,default=30);p.add_argument('--delay',type=float,default=1)
    p.add_argument('--local-fixture',action='store_true');a=p.parse_args()
    print(json.dumps(crawl(a.url,a.approved_origin,limit=a.limit,delay=a.delay,local_fixture=a.local_fixture),indent=2))
