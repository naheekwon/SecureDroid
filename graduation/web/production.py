"""Gunicorn factory for an explicitly public, tunnel-only listener."""

import json
import os
from pathlib import Path

from graduation.web import create_app


def create_public_app():
    filename = os.environ.get("SECUREDROID_SECRET_KEY_FILE")
    if not filename:
        raise RuntimeError("SECUREDROID_SECRET_KEY_FILE is required")
    path = Path(filename)
    if path.stat().st_mode & 0o077:
        raise RuntimeError("Session key file must not be readable by group/others")
    release_config = os.environ.get("SECUREDROID_RELEASE_CONFIG")
    config = json.loads(Path(release_config).read_text()) if release_config else {}
    # An immutable release selects only server data/version settings. Public
    # security switches always override both the release file and environment.
    config.update({"PUBLIC_DEPLOYMENT": True, "SECRET_KEY": path.read_text().strip(),
                      "DEBUG": False, "TESTING": False, "TEMPLATES_AUTO_RELOAD": False,
                      "SENSITIVITY_RESEARCH_TOOLS": False})
    app = create_app(config)
    if config.get('RELEASE_ID'):
        @app.after_request
        def release_header(response):
            response.headers['X-SecureDroid-Release'] = config['RELEASE_ID']
            return response
    from graduation.web.sensitivity import warm_selection
    from time import perf_counter
    with app.app_context():
        started = perf_counter()
        try:
            warm_selection()
        except Exception:
            # Keep the homepage/health available; the normal analysis handler will
            # report missing or corrupt inputs. Never publish a partial cache.
            app.logger.exception("Analysis selection preparation failed")
        else:
            app.logger.info("Analysis selection prepared in %.3fs", perf_counter() - started)
    # Do not include path names, environment variables or secrets in responses.
    return app
