"""Explicit local comparison only while the bounded GMM failed adoption gates."""
from pathlib import Path
import re

from flask import current_app

from graduation.core.atypicality import ReferenceDensity, VERSION
from graduation.web.selection_summary import file_revision


def density_model(recorded_hash=None):
    app=current_app
    if app.config.get('PUBLIC_DEPLOYMENT') or not app.config.get('SENSITIVITY_EXPERIMENTAL_DENSITY'):
        raise ValueError('GMM not adopted: enable explicit local comparison, never public deployment')
    path=Path(app.config['SENSITIVITY_DENSITY_MODEL'])
    if recorded_hash:
        if not re.fullmatch('[0-9a-f]{64}',recorded_hash):raise ValueError('Invalid model identifier')
        path=Path(app.config['SENSITIVITY_DENSITY_REGISTRY'])/(recorded_hash+'.json')
    stamp=file_revision(path)
    with app.extensions['sensitivity_lock']:
        cache=app.extensions.setdefault('reference_density',{})
        key=(str(path.resolve()),stamp)
        if key not in cache:
            model=ReferenceDensity.load(path)
            if recorded_hash and model.document['model_hash']!=recorded_hash:raise ValueError('Archived model mismatch')
            cache[key]=model
        return cache[key]
