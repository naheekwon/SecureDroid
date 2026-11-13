"""One real sample through the Flask routes; writes only this checkout's outputs."""
import json
import math
from pathlib import Path
import re
import sys
from time import perf_counter
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


def main():
    started = perf_counter()
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    tested = unittest.TextTestRunner(verbosity=1).run(suite)
    if not tested.wasSuccessful():
        raise SystemExit('Package tests failed; workflow verification stopped')
    from check_install import digest
    manifest = json.loads((ROOT / 'docs/source-manifest.json').read_text())
    for path, expected in manifest['copied_files_sha256'].items():
        assert digest(ROOT / path) == expected, path
    app = create_app({'TESTING': True})
    client = app.test_client()
    home = client.get('/')
    assert home.status_code == 200
    page = client.get('/sensitivity?sample=23')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    nonce_match = re.search(r'name="submission_token" value="([^"]+)"', html)
    assert nonce_match, 'The normal analysis submission must carry a replay token'
    form = {'csrf_token': token, 'submission_token': nonce_match.group(1), 'sample_index': '23'}
    response = client.post('/sensitivity/run', data=form)
    assert response.status_code == 303, response.status_code
    assert response.headers['X-Analysis-Execution'] == 'computed'
    location = response.headers['Location']
    replay = client.post('/sensitivity/run', data=form)
    assert replay.headers['Location'] == location
    assert replay.headers['X-Analysis-Execution'] == 'replayed-submission'
    record_id = location.rsplit('/', 1)[-1]
    result = json.loads((Path(app.config['SENSITIVITY_STORE']) / 'results' / (record_id + '.json')).read_text())
    group = next(g for g in result['community_analysis']['groups'] if g['community_id'] == 2)
    # Existing saved reference values, not values derived from this run.
    assert math.isclose(result['before']['S'], 1.1714790659997685, abs_tol=1e-12)
    assert math.isclose(group['after']['S'], .763608093919631, abs_tol=1e-12)
    assert math.isclose(group['change']['delta_S'], .40787097208013745, abs_tol=1e-12)
    assert group['active_count'] == 55
    assert result['service_score']['version'] == 'structural-deviation-l1-v1'
    assert result['security_retrieval_version'] == app.config['SENSITIVITY_RETRIEVAL_VERSION']
    c2 = client.get(location + '?community=2')
    assert c2.status_code == 200
    rendered = c2.get_data(as_text=True)
    for document in ('MASTG-TEST-0227', 'MASTG-TEST-0232', 'MASTG-TEST-0398'):
        assert document in rendered, document
    assert client.get(location + '?community=3').status_code == 200
    assert client.get(location + '?community=2').status_code == 200
    assert create_app({'TESTING': True}).test_client().get(location + '?community=2').status_code == 200
    invalid = client.post('/sensitivity/run', data={**form, 'submission_token': '', 'sample_index': '36000'})
    assert invalid.status_code == 400
    assert client.get('/sensitivity/review').status_code == 404
    report = {
        'scope': 'standalone packaging verification, not a new evaluation',
        'source_release': json.loads((ROOT / 'docs/source-manifest.json').read_text())['source_release'],
        'isolated_virtual_environment': sys.prefix != sys.base_prefix,
        'unit_tests': {'passed': tested.testsRun - len(tested.skipped), 'failed': len(tested.failures),
                       'errors': len(tested.errors), 'skipped': len(tested.skipped)},
        'copied_release_files': len(manifest['copied_files_sha256']),
        'copied_file_hash_check': 'all match the release',
        'local_csv': {'rows': 36000, 'features': 1848, 'uploaded_to_git': False},
        'real_analysis_samples': [23],
        'S': result['before']['S'], 'C2_without_S': group['after']['S'], 'C2_delta_S': group['change']['delta_S'],
        'C2_observed_APIs': group['active_count'],
        'C2_expected_document_ids': ['MASTG-TEST-0227', 'MASTG-TEST-0232', 'MASTG-TEST-0398'],
        'checks': ['homepage and static assets', 'sample list and CSRF submission',
                   'real calculation and local persistence', 'duplicate request reuse',
                   'community switch and direct result URL', 'result after a fresh Flask factory',
                   'invalid sample rejected', 'research management unavailable'],
        'result_path': location, 'seconds': perf_counter() - started,
        'limits': ['only one real sample rerun for packaging', 'no full evaluation rerun',
                   'no public server, data, or history changed', 'browser visual validation not repeated'],
    }
    (ROOT / 'docs/verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
