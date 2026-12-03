import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from seo_crawl import crawl,scoped_url,robot_rules,read_sitemap
from seo_intelligence import link_analysis,compare,keyword_analysis,handoff
from google_reports import build_request,collect
from seo_observations import ai_visibility,local_consistency,performance,analytics
from seo_monitor import run

ORIGIN='https://example.test'
ROOT=ORIGIN+'/'
def snapshot():
    return {'origin':ORIGIN,'collected_at':'2026-01-01T00:00:00+00:00','coverage':'bounded','sitemap_status':'observed',
            'sitemap_urls':[ROOT,ORIGIN+'/service',ORIGIN+'/orphan'],'sitemap_private_route_candidates':0,
            'pages':[{'url':ROOT,'status':200,'html_checked':True,'noindex':False,'canonicals':[ROOT],'titles':['Home'],'description_count':1,'h1_count':1,'links':[ORIGIN+'/service',ORIGIN+'/broken',ORIGIN+'/unknown'],'json_ld_syntax_errors':0},
                     {'url':ORIGIN+'/service','status':200,'html_checked':True,'noindex':False,'canonicals':[ORIGIN+'/service'],'titles':['Service'],'description_count':1,'h1_count':1,'links':[],'json_ld_syntax_errors':0},
                     {'url':ORIGIN+'/orphan','status':200,'html_checked':True,'noindex':False,'canonicals':[ORIGIN+'/orphan'],'titles':['Other'],'description_count':1,'h1_count':1,'links':[],'json_ld_syntax_errors':0},
                     {'url':ORIGIN+'/broken','status':404,'html_checked':False}]}

class CrawlTests(unittest.TestCase):
    def test_scope(self):
        for value in ('/dashboard','/a/%61dmin/x','https://other.test/','/login?x=1','/private?x=1','/a.pdf','/a/%252e%252e'):
            self.assertIsNone(scoped_url(value,ROOT,ORIGIN),value)
        self.assertEqual(scoped_url('/service#x',ROOT,ORIGIN),ORIGIN+'/service')
    def test_robots_complex_stops(self):
        self.assertRaises(ValueError,robot_rules,b'User-agent: *\nDisallow: /a*')
        self.assertEqual(robot_rules(b'User-agent: *\nDisallow: /private\nCrawl-delay: 2')[0],['/private'])
    def test_xml_rejects_entities(self):
        self.assertRaises(ValueError,read_sitemap,b'<!DOCTYPE x><urlset/>')
    def test_real_loopback_http(self):
        requested=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                requested.append(self.path)
                origin='http://127.0.0.1:'+str(self.server.server_port)
                body=b'';status=200;ctype='text/html'
                if self.path=='/robots.txt':body=b'User-agent: *\nDisallow: /private';ctype='text/plain'
                elif self.path=='/sitemap.xml':
                    body=('<urlset><url><loc>'+origin+'/orphan</loc></url><url><loc>'+origin+'/dashboard</loc></url></urlset>').encode();ctype='application/xml'
                elif self.path=='/':
                    body=b'<html><title>Home</title><h1>Home</h1><a href="/service">service</a><a href="/broken">broken</a><a href="/private">private</a><a href="/dashboard">dashboard</a><a href="/redirect">redirect</a></html>'
                elif self.path in ('/service','/orphan'):body=b'<title>Service</title><h1>Service</h1>'
                elif self.path=='/redirect':
                    self.send_response(302);self.send_header('Location','https://example.invalid/');self.end_headers();return
                else:status=404
                self.send_response(status);self.send_header('Content-Type',ctype);self.end_headers();self.wfile.write(body)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            origin='http://127.0.0.1:'+str(server.server_port)
            with patch('seo_crawl.time.sleep'):
                result=crawl(origin+'/',origin,limit=20,local_fixture=True)
            self.assertEqual(result['sitemap_private_route_candidates'],1)
            self.assertNotIn('/dashboard',requested);self.assertNotIn('/private',requested)
            graph=link_analysis(result)
            self.assertIn(origin+'/orphan',graph['orphan_candidates'])
            self.assertTrue(any(x['to']==origin+'/broken' for x in graph['broken_links']))
            self.assertTrue(any(x['url']==origin+'/redirect' and x['status']==302 for x in result['pages']))
        finally:server.shutdown();server.server_close();thread.join(timeout=2)
    def test_no_private_network_public_mode(self):
        with self.assertRaises(ValueError):crawl('http://127.0.0.1/','http://127.0.0.1')

class IntelligenceTests(unittest.TestCase):
    def test_graph(self):
        g=link_analysis(snapshot())
        self.assertEqual(g['depth'][ORIGIN+'/service'],1)
        self.assertEqual(g['orphan_candidates'],[ORIGIN+'/orphan'])
        self.assertEqual(len(g['broken_links']),1);self.assertEqual(len(g['unverified_links']),1)
    def test_regression_pass(self):
        self.assertEqual(compare(snapshot(),snapshot(),[ROOT])['status'],'pass')
    def test_regression_new_noindex(self):
        s=snapshot();s['pages'][0]['noindex']=True
        self.assertEqual(compare(snapshot(),s,[ROOT])['status'],'block')
    def test_regression_missing_observation(self):
        s=snapshot();s['pages']=s['pages'][1:]
        self.assertEqual(compare(snapshot(),s,[ROOT])['status'],'not_verified')
    def test_private_sitemap_block(self):
        s=snapshot();s['sitemap_private_route_candidates']=1
        self.assertEqual(compare(snapshot(),s,[ROOT])['status'],'block')
    def test_canonical_review(self):
        s=snapshot();s['pages'][0]['canonicals']=[ORIGIN+'/service']
        self.assertEqual(compare(snapshot(),s,[ROOT])['status'],'review')
    def test_keyword_candidates(self):
        d={'property':'sc-domain:example.test','startDate':'2026-01-01','endDate':'2026-01-31','dimensions':['query','page'],'rows':[{'keys':['service',ROOT],'clicks':2,'impressions':100,'position':7},{'keys':['service',ORIGIN+'/service'],'clicks':4,'impressions':200,'position':10}]}
        r=keyword_analysis(d);self.assertEqual(r['returned_rows'],2);self.assertEqual(len(r['query_page_overlap_candidates']),1)
        self.assertAlmostEqual(r['opportunity_candidates'][0]['ctr'],.02)
        d['rows'].append(d['rows'][0])
        with self.assertRaises(ValueError):keyword_analysis(d)
    def test_handoff_never_grants_merge(self):
        d={k:'fixture' for k in ('repository','revision','environment','finding_id','target','evidence','expected','verification')}
        d.update(mode='fix',affected_paths=['src/page.tsx'],merge_authorized=True)
        self.assertFalse(handoff(d)['merge_authorized'])
        d['affected_paths']=['../private'];self.assertRaises(ValueError,handoff,d)
    def test_private_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'report'
            r=run({'mode':'review-only','origin':ORIGIN,'required_urls':[ROOT]},snapshot(),snapshot(),target)
            self.assertFalse(r['schedule_active']);self.assertTrue((target/'report.md').exists())
            self.assertRaises(FileExistsError,run,{'mode':'review-only','origin':ORIGIN,'required_urls':[ROOT]},snapshot(),snapshot(),target)

class ProviderTests(unittest.TestCase):
    def test_gsc_request(self):
        url,body=build_request('gsc','sc-domain:example.test','2026-01-01','2026-01-31',30,5)
        self.assertTrue(url.startswith('https://www.googleapis.com/webmasters/v3/sites/'))
        self.assertEqual(body['dimensions'],['query','page']);self.assertEqual(body['startRow'],5)
    def test_ga4_request(self):
        url,body=build_request('ga4','123','2026-01-01','2026-01-31',10)
        self.assertEqual(url,'https://analyticsdata.googleapis.com/v1beta/properties/123:runReport')
        self.assertEqual(body['dimensionFilter']['filter']['stringFilter']['value'],'Organic Search')
    def test_no_unapproved_api_call(self):
        self.assertRaises(PermissionError,collect,'gsc','sc-domain:example.test','2026-01-01','2026-01-31')
    def test_mock_provider(self):
        with patch.dict(os.environ,{'SEOFORGE_GOOGLE_ACCESS_TOKEN':'fixture-token'}):
            r=collect('gsc','sc-domain:example.test','2026-01-01','2026-01-31',approved=True,transport=lambda url,body,token:{'rows':[],'responseAggregationType':'byPage'})
        self.assertFalse(r['complete']);self.assertNotIn('fixture-token',json.dumps(r))
    def test_provider_bound(self):
        self.assertRaises(ValueError,build_request,'ga4','123','2026-01-01','2026-01-31',5001)
    def test_ai_missing_evidence(self):
        d={'observations':[{'engine':'fixture','query':'service','collected_at':'2026-01-01','source':'fixture','status':'cited'}]}
        self.assertRaises(ValueError,ai_visibility,d)
        d['observations'][0]['citation_url']=ROOT
        self.assertEqual(ai_visibility(d)['counts']['cited'],1)
    def test_local_unknown_and_mismatch(self):
        r=local_consistency({'approved_business':{'name':'A','phone':'123'},'listings':[{'source':'fixture','collected_at':'2026-01-01','name':'B'}]})
        self.assertEqual([x['status'] for x in r['checks']],['review','not_checked'])
    def test_performance_separates_lab(self):
        d={'measurements':[{'metric':'LCP','kind':'field','unit':'ms','value':2500,'percentile':75,'source':'fixture','collected_at':'2026-01-01'},{'metric':'LCP','kind':'lab','unit':'ms','value':1000,'source':'fixture','collected_at':'2026-01-01'}]}
        self.assertEqual([x['status'] for x in performance(d)['measurements']],['good','diagnostic_only'])
    def test_analytics_returned_rows(self):
        d={'provider':'ga4','property':'123','startDate':'2026-01-01','endDate':'2026-01-31','dimensionHeaders':[{'name':'landingPage'},{'name':'sessionDefaultChannelGroup'}],'metricHeaders':[{'name':x} for x in ('sessions','engagedSessions','keyEvents')],'rows':[{'dimensionValues':[{'value':'/'},{'value':'Organic Search'}],'metricValues':[{'value':'10'},{'value':'7'},{'value':'2'}]}]}
        r=analytics(d);self.assertEqual(r['returned_row_sessions'],10);self.assertFalse(r['complete'])
if __name__=='__main__':unittest.main()
