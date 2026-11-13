"""Bind local review decisions to an exact catalog and feature schema, not an identity service."""

from datetime import date

from graduation.core.api_knowledge import build_inventory, catalog_hash, schema_hash, validate_catalog
from graduation.core.security_evidence import describe_api_evidence


def make_review_draft(features: list[str], catalog: dict) -> dict:
    inventory = build_inventory(features, catalog)
    return {
        "schema_version": 1, "catalog_version": catalog["catalog_version"],
        "catalog_hash": catalog_hash(catalog), "feature_schema_hash": schema_hash(features),
        "reviewer": None, "reviewed_on": None, "human_review_attested": False,
        "evidence_decisions": {item["id"]: {"decision": "pending", "note": ""}
                               for item in catalog["api_evidence"]},
        "group_decisions": {group["id"]: {"decision": "pending", "note": ""}
                            for group in catalog["analysis_groups"]},
        "binding_reference": {
            "evidence": [{"evidence_id": item["id"], "signature": item["raw_signature"],
                          "feature_index": next((row["feature_index"] for row in inventory["features"]
                                                 if row["evidence_id"] == item["id"]), None),
                          "documented_operation": item["documented_operation"],
                          "api_reference_url": catalog["sources"][item["api_source_id"]]["url"] + "#" + item["api_anchor"],
                          "security_evidence": describe_api_evidence(item, catalog)}
                         for item in catalog["api_evidence"]],
            "groups": [{key: group[key] for key in ("id", "label", "evidence_ids", "inclusion_basis", "exclusion_basis")}
                       for group in catalog["analysis_groups"]],
        },
    }


def approved_group_ids(review: dict, features: list[str], catalog: dict, *, require_approved: bool = True) -> list[str]:
    """Require explicit decisions; an editable local record does not authenticate a reviewer."""
    validate_catalog(catalog)
    if not isinstance(review, dict) or type(review.get("schema_version")) is not int or review["schema_version"] != 1:
        raise ValueError("Unsupported review schema")
    if (review.get("catalog_hash") != catalog_hash(catalog)
            or review.get("catalog_version") != catalog["catalog_version"]
            or review.get("feature_schema_hash") != schema_hash(features)):
        raise ValueError("Review is stale: catalog or feature schema differs")
    if review.get("human_review_attested") is not True:
        raise ValueError("Human review has not been attested")
    reviewer = review.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip() or reviewer.strip().lower() in {"assistant", "ai", "codex", "chatgpt"}:
        raise ValueError("A human reviewer must record their own review")
    reviewed_on = review.get("reviewed_on")
    if not isinstance(reviewed_on, str):
        raise ValueError("A review date is required")
    reviewed_date = date.fromisoformat(reviewed_on)
    if reviewed_date < max(date.fromisoformat(source["checked_on"]) for source in catalog["sources"].values()):
        raise ValueError("Review predates the catalog source check")

    expected = {"evidence_decisions": {item["id"] for item in catalog["api_evidence"]},
                "group_decisions": {group["id"] for group in catalog["analysis_groups"]}}
    for key, ids in expected.items():
        decisions = review.get(key)
        if not isinstance(decisions, dict) or set(decisions) != ids:
            raise ValueError("Review decisions must cover exactly the catalog IDs")
        for decision in decisions.values():
            if (not isinstance(decision, dict) or not isinstance(decision.get("decision"), str)
                    or decision["decision"] not in {"pending", "approved", "rejected"}):
                raise ValueError("Invalid review decision")
            if not isinstance(decision.get("note"), str):
                raise ValueError("Review notes must be strings")
            if decision["decision"] != "pending" and not decision["note"].strip():
                raise ValueError("Approved/rejected decisions require a review note")

    accepted = []
    for group in catalog["analysis_groups"]:
        if review["group_decisions"][group["id"]]["decision"] != "approved":
            continue
        if any(review["evidence_decisions"][key]["decision"] != "approved" for key in group["evidence_ids"]):
            raise ValueError("An approved group contains unapproved API evidence")
        accepted.append(group["id"])
    if require_approved and not accepted:
        raise ValueError("No groups approved for calculation")
    return accepted
