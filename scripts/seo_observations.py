"""Analyze supplied AI-search/local-business/analytics/performance observations; no network."""
import argparse
import json
from collections import defaultdict
from pathlib import Path
import math

def numeric(value):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError('Invalid metric')
    return value

def ai_visibility(doc):
    if not isinstance(doc.get('observations'),list):raise ValueError('Observations array required')
    results=[]
    for row in doc['observations']:
        if not all(isinstance(row.get(k),str) and row[k].strip() for k in ('engine','query','collected_at','source','status')):
            raise ValueError('Engine, query, time, source and status required')
        if row['status'] not in ('cited','not_cited','not_checked','no_feature'):raise ValueError('Unknown observation status')
        if row['status']=='cited' and not row.get('citation_url'):raise ValueError('Cited observation needs evidence URL')
        results.append({k:row[k] for k in ('engine','query','collected_at','source','status')}|({'citation_url':row['citation_url']} if row['status']=='cited' else {}))
    counts={k:sum(r['status']==k for r in results) for k in ('cited','not_cited','not_checked','no_feature')}
    return {'counts':counts,'observations':results,'limitations':['Sampled observations, not universal visibility or citation probability','No guarantee of AI search appearance; no special AI markup requirement inferred']}

def local_consistency(doc):
    expected=doc.get('approved_business')
    if not isinstance(expected,dict) or not isinstance(doc.get('listings'),list):raise ValueError('Approved business and listings required')
    fields=[k for k in ('name','address','phone','website') if k in expected]
    if not fields:raise ValueError('Expected business fields required')
    outcomes=[]
    for listing in doc['listings']:
        if not listing.get('source') or not listing.get('collected_at'):raise ValueError('Listing source/time required')
        for k in fields:
            v=listing.get(k)
            state='not_checked' if v is None else ('match' if v==expected[k] else 'review')
            outcomes.append({'source':listing['source'],'field':k,'status':state})
    return {'checks':outcomes,'limitations':['Exact comparison only; review formatting and legitimate location variations','No account edits or ranking claims']}

def performance(doc):
    if not isinstance(doc.get('measurements'),list):raise ValueError('Measurements required')
    out=[]
    thresholds={'LCP':(2500,4000,'ms'),'INP':(200,500,'ms'),'CLS':(.1,.25,'unitless')}
    for row in doc['measurements']:
        metric=row.get('metric')
        if metric not in thresholds or row.get('kind') not in ('field','lab') or not row.get('source') or not row.get('collected_at'):raise ValueError('Invalid measurement context')
        good,poor,unit=thresholds[metric]
        if row.get('unit')!=unit:raise ValueError('Wrong metric unit')
        val=numeric(row.get('value'))
        if row['kind']=='field' and row.get('percentile')==75:
            status='good' if val<=good else 'poor' if val>poor else 'needs_improvement'
        else:status='diagnostic_only'
        out.append({'metric':metric,'kind':row['kind'],'value':val,'unit':unit,'status':status})
    return {'measurements':out,'limitations':['Field p75 and laboratory measurements are not interchangeable','Insufficient or absent field evidence is not a pass']}

def analytics(doc):
    if doc.get('provider')!='ga4' or not doc.get('property') or not doc.get('startDate') or not doc.get('endDate'):raise ValueError('GA4 report context required')
    dims=[h.get('name') for h in doc.get('dimensionHeaders',[])]
    metrics=[h.get('name') for h in doc.get('metricHeaders',[])]
    if dims!=['landingPage','sessionDefaultChannelGroup'] or metrics!=['sessions','engagedSessions','keyEvents']:raise ValueError('Unexpected GA4 report dimensions or metrics')
    rows=[];seen=set()
    for row in doc.get('rows',[]):
        d=[x.get('value') for x in row['dimensionValues']];v=[float(x['value']) for x in row['metricValues']]
        if len(d)!=2 or len(v)!=3 or d[1]!='Organic Search' or d[0] in seen:raise ValueError('Invalid/overlapping report row')
        seen.add(d[0]);sessions,engaged,events=map(numeric,v)
        if engaged>sessions:raise ValueError('Engaged sessions exceeds sessions')
        rows.append({'landing_page':d[0],'sessions':sessions,'engaged_sessions':engaged,'key_events':events})
    return {'property':doc['property'],'period':[doc['startDate'],doc['endDate']],'rows':rows,
            'returned_rows':len(rows),'returned_row_sessions':sum(r['sessions'] for r in rows),'complete':False,
            'limitations':['Returned rows only; not site totals','Key event configuration and attribution require verification']}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=['ai','local','performance','analytics']);p.add_argument('input',type=Path);a=p.parse_args()
    fn={'ai':ai_visibility,'local':local_consistency,'performance':performance,'analytics':analytics}[a.mode]
    print(json.dumps(fn(json.loads(a.input.read_text(encoding='utf8'))),indent=2,ensure_ascii=False))
