"""Optional bounded read-only Google reports. No credentials bundled or stored."""
import argparse
from datetime import date, datetime, timezone
import json
import os
import re
from urllib.parse import quote
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def period(start,end):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a>b or (b-a).days>365:raise ValueError('Require an ordered date range of at most 366 days')

def bounded_int(value,minimum,maximum):
    if type(value) is not int or not minimum<=value<=maximum:raise ValueError('Invalid row bound')
    return value

def build_request(kind,property_id,start,end,limit=1000,offset=0):
    period(start,end)
    bounded_int(limit,1,5000);bounded_int(offset,0,100000)
    if kind=='gsc':
        if not re.fullmatch(r'(?:sc-domain:[a-zA-Z0-9.-]+|https?://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9._~/%-]*)',property_id):
            raise ValueError('Provide exact authorized Search Console property')
        url='https://www.googleapis.com/webmasters/v3/sites/'+quote(property_id,safe='')+'/searchAnalytics/query'
        body={'startDate':start,'endDate':end,'dimensions':['query','page'],'type':'web','rowLimit':limit,'startRow':offset,'dataState':'final'}
    elif kind=='ga4':
        if not re.fullmatch(r'[0-9]{1,20}',property_id):raise ValueError('Provide numeric authorized GA4 property ID')
        url='https://analyticsdata.googleapis.com/v1beta/properties/'+property_id+':runReport'
        body={'dateRanges':[{'startDate':start,'endDate':end}],
              'dimensions':[{'name':'landingPage'},{'name':'sessionDefaultChannelGroup'}],
              'metrics':[{'name':'sessions'},{'name':'engagedSessions'},{'name':'keyEvents'}],
              'dimensionFilter':{'filter':{'fieldName':'sessionDefaultChannelGroup','stringFilter':{'matchType':'EXACT','value':'Organic Search'}}},
              'limit':str(limit),'offset':str(offset),'returnPropertyQuota':True}
    else:raise ValueError('Unsupported provider')
    return url,body

def request_json(url,body,token):
    req=Request(url,data=json.dumps(body).encode(),method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=20) as response:
            raw=response.read(8*1024*1024+1)
    except HTTPError as e:raise RuntimeError('Provider HTTP '+str(e.code)+'; no automatic retry') from None
    except (URLError,TimeoutError,OSError):raise RuntimeError('Provider request failed') from None
    if len(raw)>8*1024*1024:raise RuntimeError('Provider response exceeds size bound')
    result=json.loads(raw)
    if not isinstance(result,dict):raise ValueError('Invalid provider response')
    return result

def collect(kind,property_id,start,end,*,limit=1000,offset=0,approved=False,transport=request_json):
    if not approved:raise PermissionError('Explicit provider read approval required')
    url,body=build_request(kind,property_id,start,end,limit,offset)
    token=os.environ.get('SEOFORGE_GOOGLE_ACCESS_TOKEN','')
    if not token or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError('Missing or invalid access token in environment')
    data=transport(url,body,token)
    rows=data.get('rows',[])
    if not isinstance(rows,list) or len(rows)>limit:raise ValueError('Unexpected provider row count')
    result={'provider':kind,'property':property_id,'startDate':start,'endDate':end,'collected_at':datetime.now(timezone.utc).isoformat(),
            'limit':limit,'offset':offset,'returned_rows':len(rows),'rows':rows,'complete':False}
    if kind=='gsc':
        result.update({'dimensions':body['dimensions'],'search_type':'web','aggregation':data.get('responseAggregationType'),
                       'limitations':['Top returned rows only; may omit anonymized queries and other rows','Not property totals or live rankings','No AI-specific metrics inferred']})
    else:
        result.update({'dimensionHeaders':data.get('dimensionHeaders',[]),'metricHeaders':data.get('metricHeaders',[]),'rowCount':data.get('rowCount'),
                       'metadata':data.get('metadata',{}),'propertyQuota':data.get('propertyQuota',{}),
                       'limitations':['Read-only single report page; subject to thresholding, sampling, quota and property configuration','Key events are not automatically verified conversions']})
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind',choices=['gsc','ga4']);parser.add_argument('property')
    parser.add_argument('start');parser.add_argument('end');parser.add_argument('--limit',type=int,default=1000)
    parser.add_argument('--offset',type=int,default=0);parser.add_argument('--approve-provider-read',action='store_true')
    args=parser.parse_args()
    try:
        print(json.dumps(collect(args.kind,args.property,args.start,args.end,limit=args.limit,offset=args.offset,approved=args.approve_provider_read),ensure_ascii=False,indent=2))
    except (ValueError,PermissionError,RuntimeError) as exc:parser.exit(2,str(exc)+'\n')
