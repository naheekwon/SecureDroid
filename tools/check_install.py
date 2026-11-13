"""Check the pinned source/assets and optional local CSV without running analysis."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-data', action='store_true')
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'docs/source-manifest.json').read_text())
    errors = []
    for relative, checksum in manifest['copied_files_sha256'].items():
        path = ROOT / relative
        if not path.is_file() or digest(path) != checksum:
            errors.append(relative)
    if errors:
        raise SystemExit('Missing or changed pinned files: ' + ', '.join(errors))
    print('Pinned source/assets verified:', len(manifest['copied_files_sha256']))
    path = ROOT / manifest['sample_data']['path']
    if not path.is_file():
        print('Sample CSV is not included in Git. See README for local setup.')
        if args.require_data:
            raise SystemExit(1)
        return
    if digest(path) != manifest['sample_data']['sha256']:
        raise SystemExit('Local CSV differs from the recorded service dataset')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        header = next(reader)
        rows = sum(1 for _ in reader)
    assets = json.loads((ROOT / 'graduation/artifacts/reference_2014_2016_dev2017_v1/assets.json').read_text())
    expected = assets['features']
    metadata = {'apkname', 'apk_id', 'package', 'appid', 'year', 'label'}
    features = [value for value in header if value.lower() not in metadata]
    if features != expected or rows != manifest['sample_data']['rows']:
        raise SystemExit('Local CSV feature order or row count mismatch')
    print('Local CSV verified:', rows, 'rows,', len(features), 'features')


if __name__ == '__main__':
    main()
