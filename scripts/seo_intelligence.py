"""Offline link analysis, SEO regression, keyword evidence, and reporting."""
import argparse
from collections import defaultdict, deque
from datetime import date, datetime
from urllib.parse import urlsplit
from seo_crawl import scoped_url
import json
import math
from pathlib import Path

def pages(snapshot):
    if not isinstance(snapshot,dict) or not isinstance(snapshot.get('pages'),list) or not snapshot.get('origin') or not snapshot.get('collected_at'):
        raise ValueError('Expected dated, scoped crawl snapshot')
    out={}
    for row in snapshot['pages']:
        if not isinstance(row,dict) or not isinstance(row.get('url'),str) or row['url'] in out:
            raise ValueError('Invalid or duplicate URL')
        if scoped_url(row['url'],snapshot['origin']+'/',snapshot['origin'])!=row['url']:
            raise ValueError('Snapshot URL outside approved public scope')
        if row.get('status') is not None and (type(row['status']) is not int or not 100<=row['status']<=599):
            raise ValueError('Invalid HTTP status')
        out[row['url']]=row
    return out

def link_analysis(snapshot):
    rows=pages(snapshot)
    roots=[snapshot['origin']+'/']
    inbound=defaultdict(set); titles=defaultdict(list); broken=[]; missing=[]; external=[]
    for url,row in rows.items():
        if not row.get('html_checked'):
            continue
        for title in row.get('titles',[]):
            if title.strip(): titles[title].append(url)
        for dest in set(row.get('links',[])):
            inbound[dest].add(url)
            target=rows.get(dest)
            if target is None or target.get('status') is None:
                missing.append({'from':url,'to':dest})
            elif target['status']>=400:
                broken.append({'from':url,'to':dest,'status':target['status']})
    depth={r:0 for r in roots if r in rows and rows[r].get('html_checked')}
    queue=deque(depth)
    while queue:
        url=queue.popleft()
        for dst in rows[url].get('links',[]):
            if dst in rows and dst not in depth:
                depth[dst]=depth[url]+1
                if rows[dst].get('html_checked'):
                    queue.append(dst)
    orphan=[u for u in snapshot.get('sitemap_urls',[]) if u not in roots and not inbound[u] and rows.get(u,{}).get('html_checked')]
    redirects=[]
    for url,row in rows.items():
        if not row.get('redirect_to'):continue
        chain=[url]; target=row['redirect_to']; kind='unverified'
        while target and len(chain)<=20:
            if target in chain: kind='loop';chain.append(target);break
            chain.append(target)
            dest=rows.get(target)
            if not dest or dest.get('status') is None:break
            if dest['status']>=400:kind='broken';break
            if not dest.get('redirect_to'):kind='chain' if len(chain)>2 else 'single';break
            target=dest['redirect_to']
        if kind!='single':redirects.append({'chain':chain,'status':kind})
    findings=[]
    for url,row in rows.items():
        if not row.get('html_checked'):
            continue
        for code,condition in [('missing-title',not row.get('titles') or not any(t.strip() for t in row['titles'])),
                               ('missing-description',row.get('description_count')==0),
                               ('multiple-canonicals',len(row.get('canonicals',[]))>1),
                               ('missing-h1',row.get('h1_count')==0),
                               ('json-ld-syntax',row.get('json_ld_syntax_errors',0)>0)]:
            if condition: findings.append({'url':url,'code':code,'status':'confirmed'})
    return {'scope':'observed-links-only','inspected':sum(bool(r.get('html_checked')) for r in rows.values()),
            'depth':depth,'orphan_candidates':sorted(orphan),'broken_links':broken,'unverified_links':missing,
            'duplicate_title_groups':[{'title':k,'urls':sorted(set(v))} for k,v in titles.items() if len(set(v))>1],
            'redirect_findings':redirects,'findings':findings,'limitations':['Unobserved links may change orphan and depth conclusions']}

def compare(before,after,required):
    a,b=pages(before),pages(after)
    if before['origin']!=after['origin']:
        raise ValueError('Snapshots must have the same logical site origin; do not mix staging and production')
    if not isinstance(required,list) or not required or len(required)!=len(set(required)):
        raise ValueError('Provide unique required public URLs')
    if any(scoped_url(u,after['origin']+'/',after['origin'])!=u for u in required):
        raise ValueError('Required URLs must be approved public paths')
    if datetime.fromisoformat(before['collected_at'])>datetime.fromisoformat(after['collected_at']):
        raise ValueError('Baseline must not be newer than candidate')
    changes=[]
    def add(u,code,status): changes.append({'url':u,'code':code,'status':status})
    for u in required:
        old,new=a.get(u),b.get(u)
        if not old or not new or old.get('status') is None or new.get('status') is None:
            add(u,'missing-observation','not_verified');continue
        if old['status']==200 and new['status']!=200:
            add(u,'public-status-regression','block');continue
        if not old.get('html_checked') or not new.get('html_checked'):
            add(u,'html-not-verified','not_verified');continue
        if type(old.get('noindex')) is not bool or type(new.get('noindex')) is not bool or not isinstance(old.get('canonicals'),list) or not isinstance(new.get('canonicals'),list) or not isinstance(old.get('titles'),list) or not isinstance(new.get('titles'),list):
            add(u,'missing-directive-evidence','not_verified');continue
        if new['noindex'] is True:
            add(u,'new-noindex' if not old['noindex'] else 'required-page-noindex','block')
        if old.get('canonicals')!=new.get('canonicals'):
            add(u,'canonical-change','review')
        if old.get('titles')!=new.get('titles'):
            add(u,'title-change','review')
        if not old.get('json_ld_syntax_errors') and new.get('json_ld_syntax_errors',0)>0:
            add(u,'new-json-ld-syntax-error','review')
        if old.get('description_count',0)>0 and new.get('description_count')==0:
            add(u,'description-removed','review')
    if after.get('sitemap_private_route_candidates',0)>0:
        add(after['origin'],'private-route-sitemap-candidates','block')
    if after.get('sitemap_status')!='observed':
        add(after['origin'],'sitemap-not-verified','not_verified')
    if after.get('sitemap_out_of_scope_count',0)>0:
        add(after['origin'],'sitemap-out-of-scope-entries','review')
    if before.get('sitemap_status')=='observed' and after.get('sitemap_status')=='observed':
        for u in sorted(set(before.get('sitemap_urls',[]))-set(after.get('sitemap_urls',[]))):
            if u in required:add(u,'required-url-removed-from-sitemap','review')
    if before.get('sitemap_status')!='observed':
        add(before['origin'],'baseline-sitemap-not-verified','not_verified')
    status=next((s for s in ('block','not_verified','review') if any(c['status']==s for c in changes)),'pass')
    return {'origin':after['origin'],'before':before['collected_at'],'after':after['collected_at'],
            'status':status,'required_count':len(required),'changes':changes,'scope':'declared-observations-only'}

def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0: raise ValueError('Invalid numeric observation')
    return v

def keyword_analysis(doc):
    if not isinstance(doc,dict) or not doc.get('property') or not doc.get('startDate') or not doc.get('endDate'):
        raise ValueError('Property and period required')
    if date.fromisoformat(doc['startDate'])>date.fromisoformat(doc['endDate']):
        raise ValueError('Invalid period')
    if doc.get('dimensions')!=['query','page'] or not isinstance(doc.get('rows'),list):
        raise ValueError('Requires query,page aggregated rows only')
    seen=set(); grouped=defaultdict(list); opportunities=[]
    for row in doc['rows']:
        keys=row.get('keys')
        if not isinstance(keys,list) or len(keys)!=2 or not all(isinstance(k,str) and k for k in keys):
            raise ValueError('Invalid query/page keys')
        query,page=keys
        if (query,page) in seen: raise ValueError('Duplicate rows; do not sum overlapping segments')
        seen.add((query,page))
        clicks,impressions,position=map(number,[row['clicks'],row['impressions'],row['position']])
        if clicks>impressions: raise ValueError('Clicks exceed impressions')
        ctr=clicks/impressions if impressions else None
        item={'query':query,'page':page,'clicks':clicks,'impressions':impressions,'ctr':ctr,'average_position':position}
        grouped[query].append(item)
        if impressions>=100 and 4<=position<=20: opportunities.append(item)
    overlaps=[{'query':q,'pages':sorted(x['page'] for x in rows if x['impressions']>0)} for q,rows in grouped.items() if sum(x['impressions']>0 for x in rows)>1]
    return {'property':doc['property'],'period':[doc['startDate'],doc['endDate']],
            'returned_rows':len(seen),'row_clicks':sum(x['clicks'] for rs in grouped.values() for x in rs),
            'opportunity_candidates':sorted(opportunities,key=lambda x:-x['impressions']),
            'query_page_overlap_candidates':overlaps,'limitations':['Returned rows only; not property totals or search volumes','Overlap is not proof of cannibalization','Average position is not a live rank']}

def report(snapshot, regression=None):
    analysis=link_analysis(snapshot)
    lines=['# SEO evidence report','',f"Origin: {snapshot['origin']}",f"Collected: {snapshot['collected_at']}",
           f"Coverage: {snapshot.get('coverage','unknown')}",f"HTML inspected: {analysis['inspected']}",f"Broken observed links: {len(analysis['broken_links'])}",
           f"Unverified link destinations: {len(analysis['unverified_links'])}",f"Orphan candidates: {len(analysis['orphan_candidates'])}",'',
           '## Technical findings']
    for f in analysis['findings']:lines.append(f"- {f['code']}: {f['url']}")
    if regression:
        lines+=['','## Baseline comparison',f"Status: {regression['status']}",f"Required URLs: {regression['required_count']}"]
        for c in regression['changes']:lines.append(f"- {c['status']}: {c['code']} — {c['url']}")
    lines+=['','## Limitations','- Bounded source-HTML audit; not proof of indexing, rankings, full coverage or rich-result eligibility.','- Review and authorize changes before release.']
    return '\n'.join(lines)+'\n'

def handoff(doc):
    """Validate an explicit review-only engineering handoff."""
    for key in ('repository','revision','environment','finding_id','target','evidence','expected','verification'):
        if not isinstance(doc.get(key),str) or not doc[key].strip():raise ValueError('Missing '+key)
    if doc.get('mode') not in ('check','fix'):raise ValueError('Explicit mode required')
    if not isinstance(doc.get('affected_paths'),list) or not doc['affected_paths']:raise ValueError('List reviewed source paths')
    for p in doc['affected_paths']:
        if not isinstance(p,str) or not p or p.startswith(('/','\\')) or '\\' in p or '..' in p.split('/') or ':' in p:raise ValueError('Unsafe source path')
    return {**{k:doc[k] for k in ('repository','revision','environment','finding_id','target','evidence','expected','verification','mode','affected_paths')},
            'requires_architecture_review':True,'merge_authorized':False,'deployment_authorized':False,'scope':'proposal-only'}

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['links','keywords','compare','report','handoff']);p.add_argument('inputs',nargs='+');a=p.parse_args()
    if a.mode=='links' and len(a.inputs)==1:r=link_analysis(read(a.inputs[0]))
    elif a.mode=='keywords' and len(a.inputs)==1:r=keyword_analysis(read(a.inputs[0]))
    elif a.mode=='compare' and len(a.inputs)==3:r=compare(*map(read,a.inputs))
    elif a.mode=='report' and len(a.inputs) in (1,2):print(report(*map(read,a.inputs)));raise SystemExit(0)
    elif a.mode=='handoff' and len(a.inputs)==1:r=handoff(read(a.inputs[0]))
    else:p.error('Invalid input count for mode')
    print(json.dumps(r,indent=2,ensure_ascii=False))
    if a.mode=='compare' and r['status']!='pass':raise SystemExit(1 if r['status']=='block' else 2)
