"""Generate expiring raw-image assessments after checking the image contents."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import sysconfig
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def affected_name(name):
    parts = Path(name).parts
    return any(part in ('setuptools', 'setuptools.py') or part.startswith('setuptools-')
               or re.fullmatch(r'package_index(?:\.[^/]+)?', part) for part in parts)


def vendor_check(text):
    versions = {}
    for package in ('setuptools', 'msgpack', 'urllib3'):
        match = re.search(r'(?m)^\s*' + package + r'==(\d+\.\d+\.\d+)\s*$', text)
        require(match is not None, 'Missing vendor metadata: ' + package)
        versions[package] = tuple(map(int, match.group(1).split('.')))
    require(versions['setuptools'] == (70, 3, 0), 'Setuptools assessment needs review')
    require(versions['msgpack'] >= (1, 2, 3), 'Unpatched msgpack')
    require(versions['urllib3'] >= (2, 8, 0), 'Unpatched urllib3')


def assess(root, policy, image, version, today, installed_setuptools=False):
    require(image == policy['image'] and re.fullmatch(
        r'python:3\.15\.3-alpine@sha256:[a-f0-9]{64}', image), 'Image assessment needs review')
    require(tuple(version) == tuple(policy['python_version']) == (3, 15, 3),
            'Python version needs review')
    require(policy['vulnerability'] == 'CVE-2025-47273'
            and policy['purl'] == 'pkg:pypi/setuptools@70.3.0', 'Unexpected assessment scope')
    reviewed, expires = map(dt.date.fromisoformat, (policy['reviewed'], policy['expires']))
    require(reviewed <= today < expires and 0 < (expires - reviewed).days <= 31,
            'Assessment expired or outside its review window')
    require(not installed_setuptools, 'Installed setuptools must be scanned without this assessment')
    root = Path(root)
    for path in root.rglob('*'):
        require(not affected_name(path.relative_to(root)), 'Setuptools/PackageIndex code present')
        if path.is_file() and path.suffix in ('.whl', '.zip', '.egg'):
            with zipfile.ZipFile(path) as archive:
                require(not any(affected_name(name) for name in archive.namelist()),
                        'Setuptools/PackageIndex code present in archive')
    vendor_check((root / 'site-packages/pip/_vendor/vendor.txt').read_text())
    wheels = list((root / 'ensurepip/_bundled').glob('pip-*.whl'))
    require(len(wheels) == 1, 'Unexpected bootstrap wheels')
    with zipfile.ZipFile(wheels[0]) as archive:
        vendor_check(archive.read('pip/_vendor/vendor.txt').decode())
    return {'vulnerabilities': [{'id': policy['vulnerability'], 'purls': [policy['purl']],
            'expired_at': policy['expires'] + 'T00:00:00Z',
            'statement': policy['reason'] + ' Image: ' + image + ' Advisory: ' + policy['advisory']}]}


def assess_sqlite(policy, image, installed, executable_present):
    # The caller has already checked the exact image, runtime and assessment dates.
    finding = policy['sqlite']
    require(finding['id'] == 'CVE-2026-119586'
            and finding['purl'] == 'pkg:apk/alpine/sqlite-libs@3.54.1-r0',
            'Unexpected SQLite assessment scope')
    require(re.search(r'(?m)^P:sqlite-libs\nV:3\.54\.1-r0$', installed),
            'SQLite library assessment needs review')
    require(not executable_present and not re.search(r'(?m)^P:sqlite(?:-tools)?$', installed),
            'SQLite command-line shell is present')
    return {'id': finding['id'], 'purls': [finding['purl']],
            'expired_at': policy['expires'] + 'T00:00:00Z',
            'statement': finding['reason'] + ' Image: ' + image + ' Advisory: ' + finding['advisory']}


if __name__ == '__main__':
    try:
        require(len(sys.argv) == 3, 'Usage: legacy-python-policy.py IMAGE POLICY')
        policy = json.loads(Path(sys.argv[2]).read_text())
        result = assess(Path(sysconfig.get_path('stdlib')), policy, sys.argv[1],
                        sys.version_info[:3], dt.datetime.now(dt.timezone.utc).date(),
                        importlib.util.find_spec('setuptools') is not None)
        shell_paths = ('/bin/sqlite3', '/usr/bin/sqlite3', '/usr/local/bin/sqlite3')
        executable_present = shutil.which('sqlite3') is not None or any(
            Path(path).exists() or Path(path).is_symlink() for path in shell_paths)
        installed = Path('/lib/apk/db/installed').read_text()
        result['vulnerabilities'].append(assess_sqlite(policy, sys.argv[1], installed, executable_present))
        print(json.dumps(result))
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as error:
        print('Legacy Python assessment refused: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
