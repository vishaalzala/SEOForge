"""Validate source structure and all expected plugin components."""
import json
import re
from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1]
EXPECTED=37
RUNTIME=('inspect_html.py','seo_crawl.py','seo_intelligence.py','google_reports.py','seo_observations.py','seo_monitor.py')
def validate(root=ROOT):
    manifest=json.loads((root/'plugin.json').read_text())
    assert manifest['$schema']=='https://agent-plugins.org/schemas/1.0.0/plugin.schema.json'
    assert manifest['name']=='seoforge'
    assert re.fullmatch(r'\d+\.\d+\.\d+',manifest['version'])
    interface=manifest['extensions']['com.openai']['interface']
    assert 0<len(interface['shortDescription'])<=30
    assert isinstance(interface['capabilities'],list) and all(isinstance(x,str) for x in interface['capabilities'])
    compatibility=json.loads((root/'.codex-plugin/plugin.json').read_text(encoding='utf8'))
    for key in ('name','version','description','license','keywords'):
        assert compatibility[key]==manifest[key],f'Compatibility manifest mismatch: {key}'
    assert compatibility['interface']==interface,'Compatibility interface mismatch'
    assert compatibility['skills']=='./skills'
    files=list((root/'skills').glob('*/SKILL.md'))
    assert len(files)==EXPECTED,(len(files),EXPECTED)
    names=set()
    for f in files:
        text=f.read_text(encoding='utf8')
        assert text.startswith('---\n') and f.stat().st_size<1024*1024,f
        front=yaml.safe_load(text.split('---',2)[1])
        assert front['name']==f.parent.name and front['name'] not in names,f
        assert isinstance(front['description'],str) and front['description'].strip(),f
        assert len(text.split('---',2)[2].strip())>200,f
        names.add(front['name'])
    catalog=set(re.findall(r'\]\(skills/([^/]+)/SKILL\.md\)',(root/'README.md').read_text(encoding='utf8')))
    assert names==catalog,(names-catalog,catalog-names)
    for name in RUNTIME:assert (root/'scripts'/name).is_file(),name
    for name in ('seo-crawl-intelligence','seo-internal-link-intelligence','seo-regression-testing','seo-change-monitoring','seo-engineering-handoff'):
        assert (root/'skills'/name/'agents/openai.yaml').is_file(),name
        assert name in (root/'skills/seo/SKILL.md').read_text(),name
    for f in root.rglob('*'):
        if any(p in {'.git','__pycache__','dist','.venv'} for p in f.relative_to(root).parts):continue
        assert not f.is_symlink(),f
        if f.is_file():assert not f.name.startswith('.env'),f
    json.loads((root/'assets/finding.schema.json').read_text())
    assert (root/'docs/INTELLIGENCE.md').is_file()
    return len(files)
if __name__=='__main__':
    print(f'PASS: manifest, {validate()} skills, exact catalog, runtime and report assets')
