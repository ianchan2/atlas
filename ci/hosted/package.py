"""Prepare the tt_submission artifact from the completed conditional run."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

TOP = 'tt_um_ianchan2_proto'
PDK = 'ihp-sg13cmos5l'


def package(final, dest):
    sha, run = os.environ['GITHUB_SHA'], os.environ['GITHUB_RUN_ID']
    if not re.fullmatch('[0-9a-f]{40}', sha) or not re.fullmatch('[0-9]+', run):
        raise ValueError('invalid Actions provenance')
    repo = 'https://github.com/' + os.environ['GITHUB_REPOSITORY']
    commit = dict(app='Atlas hosted rebuild', repo=repo, commit=sha,
                  workflow_url=f'{repo}/actions/runs/{run}')
    root = dest / 'tt_submission'
    dest.mkdir()
    root.mkdir()

    # Include only reviewed metadata and docs. The credits carry the full NOTICE.
    manifest = {name: digest for digest, name in
                (line.split('  ', 1) for line in Path('SHA256SUMS').read_text().splitlines())}
    for name in ('LICENSE', 'info.yaml', 'docs/info.md', 'docs/credits.md'):
        if name not in manifest:
            raise ValueError('missing metadata: ' + name)
    for name, digest in manifest.items():
        if name in ('LICENSE', 'info.yaml') or name.startswith('docs/'):
            if '..' in Path(name).parts:
                raise ValueError('invalid metadata path: ' + name)
            data = Path(name).read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('changed metadata: ' + name)
            if name == 'docs/credits.md' and Path('NOTICE').read_bytes().strip() not in data:
                raise ValueError('detached package missing attribution')
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(data)

    for name, obj in [('commit_id', commit), ('pdk', {'PDK': PDK})]:
        (root / f'{name}.json').write_text(json.dumps(obj, indent=2) + '\n')

    digests = {}
    for ext, rel in [('gds', f'gds/{TOP}.gds'), ('lef', f'lef/{TOP}.lef'), ('v', f'nl/{TOP}.nl.v')]:
        src = (final / rel).resolve(strict=True)
        if not src.is_relative_to(final.resolve(strict=True)) or not src.is_file() or not src.stat().st_size:
            raise ValueError('invalid final output: ' + rel)
        data = src.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        target = root / f'{TOP}.{ext}'
        target.write_bytes(data)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('copy failed: ' + rel)
        digests[ext] = digest
    return digests


def verify(root):
    expected = json.loads(os.environ['DIGESTS'])
    assert set(expected) == {'gds', 'lef', 'v'}
    meta = json.loads((root / 'commit_id.json').read_bytes())
    assert meta['commit'] == os.environ['GITHUB_SHA']
    assert meta['workflow_url'].endswith('/actions/runs/' + os.environ['GITHUB_RUN_ID'])
    assert json.loads((root / 'pdk.json').read_bytes())['PDK'] == PDK
    for ext, digest in expected.items():
        target = root / f'{TOP}.{ext}'
        assert hashlib.sha256(target.read_bytes()).hexdigest() == digest, target


if __name__ == '__main__':
    if len(sys.argv) != 3 or not __debug__:
        sys.exit('usage: package.py FINAL_DIR NEW_PACK_DIR or package.py --verify TT_SUBMISSION_DIR')
    if sys.argv[1] == '--verify':
        verify(Path(sys.argv[2]))
    else:
        print(json.dumps(package(Path(sys.argv[1]), Path(sys.argv[2])), separators=(',', ':')))
