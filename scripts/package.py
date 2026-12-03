"""Build a direct-install plugin ZIP; GitHub artifact downloads are a separate wrapper."""
import json
import re
from pathlib import PurePosixPath
import zipfile
from validate_package import ROOT,validate,EXPECTED

def verify_install_zip(dest):
    with zipfile.ZipFile(dest) as z:
        names=z.namelist()
        assert z.testzip() is None,'Archive CRC failure'
        assert len(names)==len(set(names)),'Duplicate entries'
        for name in names:
            p=PurePosixPath(name)
            assert not p.is_absolute() and '..' not in p.parts and '\\' not in name,'Unsafe archive path'
            assert not name.lower().endswith(('.zip','.tar.gz','.tgz')),'Nested archives are not install packages'
        required={'plugin.json','.codex-plugin/plugin.json'}
        assert required.issubset(names),'Both plugin manifests must be at archive root'
        root=json.loads(z.read('plugin.json'))
        compatibility=json.loads(z.read('.codex-plugin/plugin.json'))
        assert root['$schema']=='https://agent-plugins.org/schemas/1.0.0/plugin.schema.json'
        for key in ('name','version','description','license','keywords'):
            assert root[key]==compatibility[key],f'Compatibility mismatch: {key}'
        assert compatibility['interface']==root['extensions']['com.openai']['interface']
        assert compatibility['skills']=='./skills'
        assert isinstance(compatibility['interface']['capabilities'],list)
        assert all(isinstance(x,str) and x.strip() for x in compatibility['interface']['capabilities'])
        skills=[n for n in names if re.fullmatch(r'skills/[^/]+/SKILL\.md',n)]
        assert len(skills)==EXPECTED,f'Expected {EXPECTED} root-layout skills, got {len(skills)}'
        assert 'scripts/seo_monitor.py' in names
        return len(skills)

if __name__=='__main__':
    validate()
    version=json.loads((ROOT/'plugin.json').read_text())['version']
    dest=ROOT/'dist'/f'seoforge-{version}-plugin.zip'
    dest.parent.mkdir(exist_ok=True)
    files=[ROOT/name for name in ('plugin.json','.codex-plugin/plugin.json','README.md','CHANGELOG.md','LICENSE','requirements-dev.txt')]
    for folder in ('skills','assets','docs','scripts','tests'):
        files.extend(f for f in (ROOT/folder).rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc')
    names=[f.relative_to(ROOT).as_posix() for f in files]
    assert len(set(names))==len(names)
    for f in files:
        assert not f.is_symlink() and not f.name.startswith('.env')
        assert not f.name.startswith('private-')
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):z.write(f,f.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(dest) as z:assert set(z.namelist())==set(names)
    print(f'PASS: {verify_install_zip(dest)} root-layout skills, synchronized manifests, no nested archive')
    print(dest)
