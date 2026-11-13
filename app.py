"""Portable entry point for the unchanged SecureDroid Flask application."""

import argparse
import json
import logging
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent
PATH_SETTINGS = {
    'REPORTS_PATH', 'SENSITIVITY_CSV', 'SENSITIVITY_STORE',
    'SENSITIVITY_RETRIEVAL_INDEX', 'SENSITIVITY_SECURITY_SUPPLEMENT',
    'SENSITIVITY_ASSETS', 'SENSITIVITY_CATALOG',
    'SENSITIVITY_SECURITY_SNAPSHOT', 'SENSITIVITY_MEANING',
    'SENSITIVITY_GRAPH_AUDIT',
}


def create_app(overrides=None):
    from graduation.web import create_app as existing_factory

    settings = json.loads((ROOT / 'settings.json').read_text(encoding='utf-8'))
    # Explicit path overrides remain server-side; no dataset is downloaded.
    for key in PATH_SETTINGS:
        value = os.environ.get('SECUREDROID_' + key, settings.get(key))
        if value is not None:
            path = Path(value).expanduser()
            settings[key] = str(path if path.is_absolute() else ROOT / path)
    if overrides:
        settings.update(overrides)
    # This entry point is a local app. The existing public deployment is separate.
    settings.update(DEBUG=False, PUBLIC_DEPLOYMENT=False, SENSITIVITY_RESEARCH_TOOLS=False)
    if not settings.get('SECRET_KEY'):
        local = ROOT / '.local'
        local.mkdir(mode=0o700, exist_ok=True)
        secret_path = local / 'session.key'
        try:
            descriptor = os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, 'w') as stream:
                stream.write(secrets.token_hex(32))
        if secret_path.stat().st_mode & 0o077:
            raise RuntimeError('The local session key must have mode 0600')
        settings['SECRET_KEY'] = secret_path.read_text().strip()
    return existing_factory(settings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5090)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    create_app().run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)
