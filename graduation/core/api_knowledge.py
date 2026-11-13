"""Offline, exact-signature matching against an explicitly sourced catalog."""

import csv
from datetime import date
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from graduation.core.api_signatures import parse_api_signature
from graduation.core.security_evidence import describe_api_evidence, validate_security_contexts


META_COLUMNS = frozenset({"apkname", "apk_id", "package", "appid", "year", "label"})
SOURCE_DOMAINS = {"api_reference": "developer.android.com", "permissions": "developer.android.com",
                  "security_risks": "developer.android.com", "attack_mobile": "attack.mitre.org",
                  "masvs": "mas.owasp.org", "mastg": "mas.owasp.org", "cwe": "cwe.mitre.org"}


def schema_hash(features: list[str]) -> str:
    return hashlib.sha256(json.dumps(features, ensure_ascii=False).encode("utf-8")).hexdigest()


def catalog_hash(catalog: dict) -> str:
    return hashlib.sha256(json.dumps(catalog, sort_keys=True).encode("utf-8")).hexdigest()


def read_feature_header(path: Path) -> tuple[list[str], list[str]]:
    """Read only the header; indices follow the original non-metadata order."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream), [])
    if not header or any(not column.strip() for column in header):
        raise ValueError("CSV must have a nonempty header without blank columns")
    if len(set(header)) != len(header):
        raise ValueError("Duplicate CSV columns are not supported")
    features = [column for column in header if column.lower() not in META_COLUMNS]
    if not features:
        raise ValueError("CSV has no feature columns")
    return header, features


def load_catalog(path: Path) -> dict:
    catalog = json.loads(path.read_text(encoding="utf-8"))
    validate_catalog(catalog)
    return catalog


def validate_catalog(catalog: dict) -> None:
    """Fail closed on broken references, duplicate bindings and false approvals."""
    if type(catalog.get("schema_version")) is not int or catalog["schema_version"] not in {1, 2} or not catalog.get("catalog_version"):
        raise ValueError("Unsupported catalog schema or missing catalog version")
    sources = catalog["sources"]
    for source in sources.values():
        url = urlsplit(source["url"])
        if source["role"] not in SOURCE_DOMAINS:
            raise ValueError("Unknown source role")
        if (url.scheme != "https" or url.hostname != SOURCE_DOMAINS[source["role"]]
                or url.username or url.password or url.port not in {None, 443}):
            raise ValueError("Source role must match its official HTTPS publisher")
        if not source.get("title"):
            raise ValueError("Source title is required")
        date.fromisoformat(source["checked_on"])

    def check_refs(refs: list[str]) -> None:
        if not refs or any(ref not in sources for ref in refs):
            raise ValueError("Missing or unresolved official source reference")

    for requirement in catalog["permission_requirements"].values():
        if requirement["operator"] not in {"any_of", "all_of"}:
            raise ValueError("Invalid permission operator")
        if not requirement["permissions"] or not requirement.get("scope"):
            raise ValueError("Permission requirements need members and applicability scope")
        check_refs(requirement["source_ids"])

    ids = set()
    signatures = set()
    for evidence in catalog["api_evidence"]:
        api = parse_api_signature(evidence["raw_signature"])
        if evidence["id"] in ids or api.raw in signatures:
            raise ValueError("Duplicate API evidence ID or signature")
        ids.add(evidence["id"])
        signatures.add(api.raw)
        check_refs(evidence["source_ids"])
        if sources[evidence["api_source_id"]]["role"] != "api_reference":
            raise ValueError("Method source must be an API reference")
        if evidence["api_source_id"] not in evidence["source_ids"]:
            raise ValueError("Method source is missing from evidence source list")
        requirement_id = evidence["permission_requirement_id"]
        if requirement_id is not None and requirement_id not in catalog["permission_requirements"]:
            raise ValueError("Unknown permission requirement")
        risk_refs = evidence["security_risk_source_ids"]
        if risk_refs:
            check_refs(risk_refs)
            if any(sources[ref]["role"] != "security_risks" or sources[ref]["usage"].startswith("navigation_only") for ref in risk_refs):
                raise ValueError("Risk evidence must reference a specific security guide")
        if evidence["review_status"] != "source_checked_pending_human_review":
            raise ValueError("Unsupported evidence review status in pilot catalog")
        added, deprecated = evidence["added_api"], evidence["deprecated_api"]
        if type(added) is not int or added < 1:
            raise ValueError("Invalid API introduction level")
        if deprecated is not None and (type(deprecated) is not int or deprecated < added):
            raise ValueError("Invalid API deprecation level")
        expected_anchor = f"{api.method}({','.join(api.parameter_types)})"
        if evidence["api_anchor"] != expected_anchor:
            raise ValueError("Documentation anchor does not match exact overload")

    group_ids = set()
    for group in catalog["analysis_groups"]:
        members = group["evidence_ids"]
        if group["id"] in group_ids:
            raise ValueError("Duplicate analysis group")
        group_ids.add(group["id"])
        if not members or len(set(members)) != len(members) or not set(members) <= ids:
            raise ValueError("Duplicate or unresolved group member")
        if group["review_status"] != "pending_human_review" or group["enabled_for_scoring"] is not False:
            raise ValueError("Pilot groups are previews, not approved scoring rules")
        if not group.get("inclusion_basis") or not group.get("exclusion_basis"):
            raise ValueError("Analysis groups need inclusion and exclusion criteria")
    validate_security_contexts(catalog)


def build_inventory(features: list[str], catalog: dict) -> dict:
    validate_catalog(catalog)
    if len(features) != len(set(features)):
        raise ValueError("Duplicate features would make evidence indices ambiguous")
    bindings = {item["raw_signature"]: item for item in catalog["api_evidence"]}
    members: dict[str, list[str]] = {}
    for group in catalog["analysis_groups"]:
        for evidence_id in group["evidence_ids"]:
            members.setdefault(evidence_id, []).append(group["id"])
    rows = []
    for index, raw in enumerate(features):
        row = {"feature_index": index, "raw_signature": raw}
        try:
            api = parse_api_signature(raw)
        except ValueError as error:
            row.update(parse_status="invalid", error=str(error), evidence_id=None,
                       group_ids=[], documentation_status="unresolved")
        else:
            evidence = bindings.get(raw)
            row.update(
                parse_status="parsed", owner=api.owner, method=api.method,
                descriptor=api.descriptor, parameter_types=list(api.parameter_types),
                return_type=api.return_type, evidence_id=evidence["id"] if evidence else None,
                group_ids=members.get(evidence["id"], []) if evidence else [],
                documentation_status=evidence["review_status"] if evidence else "not_reviewed",
            )
        rows.append(row)
    matched = sum(row["evidence_id"] is not None for row in rows)
    return {
        "schema_version": 1, "catalog_version": catalog["catalog_version"],
        "catalog_hash": catalog_hash(catalog),
        "feature_schema_hash": schema_hash(features),
        "summary": {
            "feature_count": len(features),
            "parsed_count": sum(row["parse_status"] == "parsed" for row in rows),
            "source_matched_count": matched, "unreviewed_or_unresolved_count": len(rows) - matched,
            "source_match_coverage": matched / len(features) if features else 0.0,
            "approved_scoring_group_count": 0,
        },
        "catalog_signatures_absent_from_input": sorted(set(bindings) - set(features)),
        "features": rows,
    }


def read_sample(path: Path, row_index: int, expected_features: list[str]) -> list[float]:
    """Read through one zero-based CSV data-row index, without exposing app IDs."""
    if row_index < 0:
        raise ValueError("Sample index must be nonnegative")
    header, features = read_feature_header(path)
    if features != expected_features:
        raise ValueError("Sample feature order differs from the inventory")
    feature_positions = [i for i, name in enumerate(header) if name.lower() not in META_COLUMNS]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        for index, row in enumerate(reader):
            if index != row_index:
                continue
            if len(row) != len(header):
                raise ValueError("Sample row width differs from header")
            values = [float(row[i]) for i in feature_positions]
            if any(not math.isfinite(value) or value < 0 for value in values):
                raise ValueError("Sample features must be finite, nonnegative numbers")
            return values
    raise ValueError("Sample index is outside the CSV")


def explain_sample(values: list[float], inventory: dict, catalog: dict) -> dict:
    validate_catalog(catalog)
    if inventory["catalog_hash"] != catalog_hash(catalog):
        raise ValueError("Catalog differs from the inventory's source catalog")
    if len(values) != len(inventory["features"]):
        raise ValueError("Sample feature count differs from inventory")
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("Sample features must be finite, nonnegative numbers")
    evidence_by_id = {item["id"]: item for item in catalog["api_evidence"]}
    active = [row for row, value in zip(inventory["features"], values) if value > 0]
    explanations = []
    for row in active:
        if not row["evidence_id"]:
            continue
        evidence = evidence_by_id[row["evidence_id"]]
        source = catalog["sources"][evidence["api_source_id"]]
        explanations.append({
            "feature_index": row["feature_index"], "raw_signature": row["raw_signature"],
            "observed_fact": "positive_feature_value", "evidence_id": evidence["id"],
            "documented_operation": evidence["documented_operation"],
            "api_reference_url": source["url"] + "#" + evidence["api_anchor"],
            "documentation_review_status": evidence["review_status"],
            "documented_added_api": evidence["added_api"],
            "documented_deprecated_api": evidence["deprecated_api"],
            "permission_requirement": catalog["permission_requirements"].get(evidence["permission_requirement_id"]),
            "app_permission_declared": None, "app_permission_granted": None,
            "app_version_applicability": "unknown", "execution_observed": None,
            "additional_checks": evidence["additional_checks"],
            "security_risk_source_ids": evidence["security_risk_source_ids"],
            "security_risk_mapping_status": evidence["security_risk_mapping_status"],
            "standard_refs": evidence["standard_refs"],
            **describe_api_evidence(evidence, catalog),
        })
    groups = []
    for group in catalog["analysis_groups"]:
        matched = [item["feature_index"] for item in explanations if item["evidence_id"] in group["evidence_ids"]]
        available = [row["feature_index"] for row in inventory["features"] if row["evidence_id"] in group["evidence_ids"]]
        groups.append({
            **group, "available_feature_indices": available, "active_feature_indices": matched,
            "observation_status": "observed" if matched else "not_observed_in_input_features",
            "schema_coverage": "complete" if len(available) == len(group["evidence_ids"]) else "partial",
        })
    return {
        "mode": "knowledge_preview_only", "catalog_version": inventory["catalog_version"],
        "catalog_hash": inventory["catalog_hash"], "feature_schema_hash": inventory["feature_schema_hash"],
        "active_feature_count": len(active), "explained_active_feature_count": len(explanations),
        "schema_feature_count": len(inventory["features"]),
        "source_matched_schema_count": inventory["summary"]["source_matched_count"],
        "unreviewed_active_feature_count": len(active) - len(explanations),
        "input_evidence_level": "api_features_only",
        "explanations": explanations, "candidate_groups": groups,
        "source_registry": catalog["sources"],
        "limitations": catalog["limitations"],
    }
