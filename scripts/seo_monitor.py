"""Opt-in offline report runner. Never schedules, sends or publishes a report."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from seo_intelligence import compare,report,read

def run(config, baseline, candidate, output):
    if not isinstance(config,dict) or config.get('mode')!='review-only' or not config.get('origin'):
        raise ValueError('Explicit review-only configuration and origin required')
    if baseline.get('origin')!=config['origin'] or candidate.get('origin')!=config['origin']:
        raise ValueError('Configured origin does not match both observations')
    result=compare(baseline,candidate,config.get('required_urls'))
    output=Path(output)
    # A new private folder prevents replacement of previous evidence.
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    stamp=datetime.now(timezone.utc).isoformat()
    data={'generated_at':stamp,'origin':config['origin'],'regression':result,'schedule_active':False,'automatic_publication':False}
    for name,content in [('report.json',json.dumps(data,indent=2)),('report.md',report(candidate,result))]:
        p=output/name
        with p.open('x',encoding='utf8') as f:f.write(content+'\n')
        p.chmod(0o600)
    return data

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('config');p.add_argument('baseline');p.add_argument('candidate');p.add_argument('output')
    a=p.parse_args()
    r=run(read(a.config),read(a.baseline),read(a.candidate),a.output)
    print('Private report generated; status: '+r['regression']['status'])
    if r['regression']['status']!='pass':raise SystemExit(1 if r['regression']['status']=='block' else 2)
