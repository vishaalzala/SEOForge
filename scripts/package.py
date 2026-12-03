"""Build complete plugin ZIP from an explicit source allowlist after validation."""
import json
from pathlib import Path
import zipfile
from validate_package import ROOT,validate,EXPECTED
if __name__=='__main__':
    validate()
    version=json.loads((ROOT/'plugin.json').read_text())['version']
    dest=ROOT/'dist'/f'seoforge-{version}-plugin.zip'
    dest.parent.mkdir(exist_ok=True)
    files=[ROOT/name for name in ('plugin.json','README.md','CHANGELOG.md','LICENSE','requirements-dev.txt')]
    for folder in ('skills','assets','docs','scripts','tests'):
        files.extend(f for f in (ROOT/folder).rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc')
    names=[f.relative_to(ROOT).as_posix() for f in files]
    assert len(set(names))==len(names)
    for f in files:
        assert not f.is_symlink() and not f.name.startswith('.env')
        assert not f.name.startswith('private-')
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):z.write(f,f.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(dest) as z:
        assert z.testzip() is None and set(z.namelist())==set(names)
        assert len([n for n in z.namelist() if n.endswith('/SKILL.md')])==EXPECTED
        assert 'plugin.json' in z.namelist() and 'scripts/seo_monitor.py' in z.namelist()
    print(dest)
