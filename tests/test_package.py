"""Portable configuration and public-page wiring; no research evaluation."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app({'TESTING': True, 'SECRET_KEY': 'package-test-secret-not-for-production'})

    def test_paths_are_local_and_versions_are_pinned(self):
        for key in ('SENSITIVITY_CSV', 'SENSITIVITY_STORE', 'SENSITIVITY_RETRIEVAL_INDEX', 'SENSITIVITY_SECURITY_SUPPLEMENT'):
            self.assertTrue(Path(self.app.config[key]).resolve().is_relative_to(ROOT))
        self.assertEqual(self.app.config['SENSITIVITY_SCORE_VERSION'], 'structural-deviation-l1-v1')
        self.assertTrue(self.app.config['SENSITIVITY_REQUIRE_RETRIEVAL_VERSION'])
        self.assertFalse(self.app.debug)
        self.assertFalse(self.app.config['SENSITIVITY_RESEARCH_TOOLS'])

    def test_homepage_and_current_assets(self):
        client = self.app.test_client()
        self.assertEqual(client.get('/healthz').json, {'status': 'ok'})
        page = client.get('/')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'SecureDroid', page.data)
        for asset in ('site.css', 'sample-analysis.css', 'sample-analysis.js',
                      'methodology-flow.js', 'api-community-globe-v1.png',
                      'android-overview-head-v1.png', 'api-community-preview.json'):
            with client.get('/static/' + asset) as response:
                self.assertEqual(response.status_code, 200, asset)


if __name__ == '__main__':
    unittest.main()
