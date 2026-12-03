import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from package import verify_install_zip
from validate_package import ROOT,validate

class InstallLayoutTests(unittest.TestCase):
    def test_source_manifests_and_catalog(self):
        self.assertEqual(validate(),37)
    def test_artifact_wrapper_is_not_installable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'wrapper.zip'
            with ZipFile(p,'w') as z:z.writestr('seoforge-0.3.0-plugin.zip',b'placeholder')
            with self.assertRaisesRegex(AssertionError,'Nested archives'):verify_install_zip(p)
    def test_missing_compatibility_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'missing.zip'
            with ZipFile(p,'w') as z:z.writestr('plugin.json',(ROOT/'plugin.json').read_bytes())
            with self.assertRaisesRegex(AssertionError,'Both plugin manifests'):verify_install_zip(p)

if __name__=='__main__':unittest.main()
