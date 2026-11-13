"""Copy an existing authorized feature CSV locally; never upload or fabricate data."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from check_install import ROOT, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    spec = json.loads((ROOT / 'docs/source-manifest.json').read_text())['sample_data']
    source = args.source.expanduser().resolve()
    if not source.is_file() or digest(source) != spec['sha256']:
        parser.error('The source must match the pinned service feature dataset')
    target = ROOT / spec['path']
    if target.exists():
        if digest(target) == spec['sha256']:
            print('The matching local dataset is already installed.')
            return
        parser.error('An existing different local dataset will not be overwritten')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        pending = Path(stream.name)
        with source.open('rb') as src:
            shutil.copyfileobj(src, stream)
    try:
        if digest(pending) != spec['sha256']:
            raise ValueError('Source data changed during copy')
        pending.chmod(0o600)
        # No replacement of existing files, including concurrent installs.
        import os
        os.link(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    print('Local sample data installed. The file is excluded from Git.')


if __name__ == '__main__':
    main()
