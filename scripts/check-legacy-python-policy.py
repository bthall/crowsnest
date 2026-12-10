"""Ensure the one raw-image assessment cannot hide real vulnerable code."""
import copy
import datetime as dt
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('legacy_policy', 'scripts/legacy-python-policy.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
POLICY = json.loads(Path('security/legacy-python-policy.json').read_text())
VENDOR = 'msgpack==1.2.4\nurllib3==2.8.0\nsetuptools==70.3.0\n'


class AssessmentChecks(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='crowsnest-policy-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vendor = self.root / 'site-packages/pip/_vendor/vendor.txt'
        self.vendor.parent.mkdir(parents=True)
        self.vendor.write_text(VENDOR)
        self.wheel = self.root / 'ensurepip/_bundled/pip-26.3-py3-none-any.whl'
        self.wheel.parent.mkdir(parents=True)
        with zipfile.ZipFile(self.wheel, 'w') as archive:
            archive.writestr('pip/_vendor/vendor.txt', VENDOR)
            archive.writestr('pip/_vendor/pkg_resources/__init__.py', '# synthetic harmless subset')

    def assess(self, **changes):
        values = dict(root=self.root, policy=copy.deepcopy(POLICY), image=POLICY['image'],
                      version=(3, 15, 3), today=dt.date(2026, 12, 10))
        values.update(changes)
        return module.assess(**values)

    def test_exact_scope(self):
        result = self.assess()
        self.assertEqual(len(result['vulnerabilities']), 1)
        self.assertEqual(result['vulnerabilities'][0]['id'], 'CVE-2025-47273')
        self.assertEqual(result['vulnerabilities'][0]['purls'], ['pkg:pypi/setuptools@70.3.0'])

    def test_real_or_compiled_code_is_rejected(self):
        for name in ('site-packages/setuptools/package_index.py', 'site-packages/package_index.pyc'):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('# synthetic vulnerable-code location')
                with self.assertRaisesRegex(ValueError, 'code present'):
                    self.assess()
                path.unlink()
                if path.parent.name == 'setuptools':
                    path.parent.rmdir()

    def test_installed_distribution_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Installed setuptools'):
            self.assess(installed_setuptools=True)

    def test_code_inside_wheel_is_rejected(self):
        with zipfile.ZipFile(self.wheel, 'a') as archive:
            archive.writestr('setuptools/package_index.py', '# synthetic')
        with self.assertRaisesRegex(ValueError, 'code present'):
            self.assess()

    def test_image_and_runtime_are_bound(self):
        with self.assertRaisesRegex(ValueError, 'Image assessment'):
            self.assess(image='python:3.15.3-alpine@sha256:' + '0' * 64)
        with self.assertRaisesRegex(ValueError, 'Python version'):
            self.assess(version=(3, 15, 2))

    def test_expiry_and_scope_are_enforced(self):
        with self.assertRaisesRegex(ValueError, 'expired'):
            self.assess(today=dt.date(2027, 1, 8))
        policy = copy.deepcopy(POLICY)
        policy['purl'] = 'pkg:pypi/setuptools@70.2.0'
        with self.assertRaisesRegex(ValueError, 'scope'):
            self.assess(policy=policy)

    def test_real_vendor_updates_remain_required(self):
        for before, after in (('msgpack==1.2.4', 'msgpack==1.1.2'),
                              ('urllib3==2.8.0', 'urllib3==2.7.0'),
                              ('setuptools==70.3.0', 'setuptools==70.2.0')):
            with self.subTest(after=after):
                self.vendor.write_text(VENDOR.replace(before, after))
                with self.assertRaises(ValueError):
                    self.assess()
        self.vendor.write_text(VENDOR)
        with zipfile.ZipFile(self.wheel, 'w') as archive:
            archive.writestr('pip/_vendor/vendor.txt', VENDOR.replace('msgpack==1.2.4', 'msgpack==1.1.2'))
        with self.assertRaisesRegex(ValueError, 'Unpatched msgpack'):
            self.assess()


if __name__ == '__main__':
    unittest.main()
