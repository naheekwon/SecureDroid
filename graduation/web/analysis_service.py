"""Request-independent orchestration of the existing, offline Python analysis.

No training, network access, persistence or presentation changes happen here.
The caller supplies the pinned inputs and persists only the completed document.
"""

import json
from pathlib import Path

from graduation.core.api_knowledge import read_sample
from graduation.core.community_sensitivity import attach_community_analysis
from graduation.core.drift_assets import content_hash
from graduation.core.knowledge_sensitivity import analyze_catalog_sample
from graduation.core.official_security import attach_official_evidence


def calculate_sample(*, csv_path, index, features, assets, catalog, review,
                     snapshot, meaning, documentation, audit_path, score_version="structural-deviation-l1-v1", density_model=None):
    from graduation.core.structure_deviation import VERSION, LEGACY, attach_structure_score
    from graduation.core.atypicality import VERSION as DENSITY, attach_atypicality
    if score_version not in {VERSION, LEGACY, DENSITY}:
        raise ValueError("Unknown service score version")
    if score_version == DENSITY and density_model is None:
        raise ValueError('Pinned density model required')
    values = read_sample(Path(csv_path), index, features)
    result = analyze_catalog_sample(values, features, assets, catalog, review=review,
                                    include_pending=True, repetitions=100, seed=42)
    result.update(sample_row_index=index, input_csv_name=Path(csv_path).name,
                  web_publication_ready=True, deployment_scope="local_analysis_not_public_service")
    if snapshot:
        attach_official_evidence(result, values, features, snapshot, catalog, assets=assets)
    else:
        result["official_security"] = {"status": "snapshot_unavailable", "recommendations": []}
    attach_community_analysis(result, values, features, assets)
    result["community_documentation"] = documentation
    if meaning:
        result["security_meaning"] = meaning
    if audit_path is not None and Path(audit_path).is_file():
        audit = json.loads(Path(audit_path).read_text(encoding="utf-8"))
        if content_hash({key: value for key, value in audit.items() if key != "audit_hash"}) != audit.get("audit_hash"):
            raise ValueError("Graph audit checksum mismatch")
        if audit["asset_hash"] == result["asset_hash"]:
            result["community_analysis"]["filter_audit"] = {
                key: value for key, value in audit["filtering"].items() if key not in {"features", "graph"}}
            result["community_analysis"]["filter_audit"]["audit_hash"] = audit["audit_hash"]
    if score_version == VERSION:
        attach_structure_score(result, assets)
    elif score_version == DENSITY:
        attach_atypicality(result, assets, density_model)
    return result
