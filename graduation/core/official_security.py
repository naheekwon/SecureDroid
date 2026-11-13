"""Offline official-source normalization, conservative API matching and check candidates."""

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re

import yaml

from graduation.core.api_knowledge import schema_hash
from graduation.core.api_signatures import parse_api_signature


MATCHER_VERSION = "mastg-api-conservative-v1"
LEVELS = ("exact_signature", "qualified_method_candidate", "class_and_method_candidate",
          "qualified_class_candidate", "short_class_candidate", "method_name_candidate")
LABELS = {"exact_signature": "정확한 서명", "qualified_method_candidate": "메서드 후보 · 오버로드 미확정",
          "class_and_method_candidate": "같은 테스트의 클래스·메서드 후보",
          "qualified_class_candidate": "클래스 후보", "short_class_candidate": "클래스명 후보",
          "method_name_candidate": "메서드명 후보 · 소유 클래스 미확정"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def object_hash(document):
    return digest(json.dumps(document, sort_keys=True, ensure_ascii=False, allow_nan=False).encode())


def markdown_document(text):
    lines = text.splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            raise ValueError("Unterminated YAML front matter")
        metadata = yaml.safe_load("".join(lines[1:end])) or {}
        body = "".join(lines[end + 1:]).strip()
    else:
        metadata, body = {}, text.strip()
    if not isinstance(metadata, dict):
        raise ValueError("Front matter must be a mapping")
    # safe_load can return date values; preserve their ISO representation in JSON.
    metadata = json.loads(json.dumps(metadata, default=str))
    sections, name, buffer = {}, None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if name is not None:
                sections[name] = "\n".join(buffer).strip()
            name, buffer = line[3:].strip(), []
        else:
            buffer.append(line)
    if name is not None:
        sections[name] = "\n".join(buffer).strip()
    return metadata, body, sections


def build_catalog(manifest, root):
    """Only explicit published metadata becomes an official relation."""
    records, relations = {}, []

    def edge(source, target, relation, pointer, provenance):
        relations.append({"source": source, "target": target, "relation": relation,
                          "origin": "official_published", "publisher": provenance["publisher"],
                          "source_pointer": pointer, "provenance": provenance})

    for entry in manifest["files"]:
        if entry.get("kind") not in {"mastg", "maswe", "masvs"} or not entry["path"].endswith(".md"):
            continue
        text = (root / entry["path"]).read_text(encoding="utf-8")
        metadata, body, sections = markdown_document(text)
        record_id = metadata.get("id", Path(entry["path"]).stem)
        if not re.fullmatch(r"(?:MASTG-TEST-\d+|MASWE-\d+|MASVS-[A-Z]+-\d+)", record_id):
            continue
        if record_id in records:
            raise ValueError("Duplicate official record ID: " + record_id)
        provenance = {key: entry[key] for key in ("url", "commit", "sha256", "publisher", "license")}
        record = {"id": record_id, "kind": entry["kind"], "title": metadata.get("title", record_id),
                  "metadata": metadata, "body": body, "sections": sections, "provenance": provenance,
                  "description_origin": "official_original", "language": "en",
                  "status": metadata.get("status", "not_declared")}
        records[record_id] = record
        if entry["kind"] == "mastg":
            for key, relation in (("apis", "lists_api"), ("maswe", "tests_weakness"), ("masvs_v2_id", "tests_control")):
                targets = metadata.get(key, [])
                if isinstance(targets, str):
                    targets = [targets]
                if not isinstance(targets, list) or any(not isinstance(target, str) for target in targets):
                    raise ValueError(f"Invalid {key} metadata in {record_id}")
                for index, target in enumerate(targets):
                    edge(record_id, target, relation, f"frontmatter.{key}[{index}]", provenance)
        if entry["kind"] == "maswe":
            for key, relation in (("masvs-v2", "maps_to_control"), ("cwe", "maps_to_weakness"), ("maswe-beta", "previous_identifier")):
                for index, target in enumerate(metadata.get("mappings", {}).get(key, [])):
                    target = "CWE-" + str(target) if key == "cwe" else target
                    edge(record_id, target, relation, f"frontmatter.mappings.{key}[{index}]", provenance)
    attack_entry = next((entry for entry in manifest["files"] if entry["kind"] == "attack_mobile"), None)
    if attack_entry:
        bundle = json.loads((root / attack_entry["path"]).read_text())
        if bundle.get("type") != "bundle":
            raise ValueError("Expected a STIX bundle")
        for obj in bundle["objects"]:
            if obj["type"] == "attack-pattern" and "Android" in obj.get("x_mitre_platforms", []):
                external = next((r for r in obj.get("external_references", []) if r.get("source_name") == "mitre-attack"), None)
                if not external:
                    continue
                records[external["external_id"]] = {
                    "id": external["external_id"], "kind": "attack_mobile", "title": obj["name"],
                    "body": obj.get("description", ""), "metadata": obj, "sections": {},
                    "status": "revoked" if obj.get("revoked") else "deprecated" if obj.get("x_mitre_deprecated") else "current",
                    "description_origin": "official_original", "language": "en",
                    "provenance": {"url": external["url"], "snapshot_url": attack_entry["url"],
                                   "sha256": attack_entry["sha256"], "commit": attack_entry["commit"],
                                   "publisher": "MITRE ATT&CK", "version": obj.get("x_mitre_version"), "modified": obj["modified"]}}
            elif obj["type"] == "relationship":
                relations.append({"source": obj["source_ref"], "target": obj["target_ref"], "relation": obj["relationship_type"],
                                  "origin": "official_published", "publisher": "MITRE ATT&CK", "source_pointer": obj["id"],
                                  "revoked": obj.get("revoked", False), "deprecated": obj.get("x_mitre_deprecated", False),
                                  "provenance": {"url": attack_entry["url"], "commit": attack_entry["commit"], "sha256": attack_entry["sha256"]}})
    for entry in manifest["files"]:
        if entry["kind"] != "cwe_weaknesses":
            continue
        for obj in json.loads((root / entry["path"]).read_text())["Weaknesses"]:
            record_id = "CWE-" + str(obj["ID"])
            records[record_id] = {"id": record_id, "kind": "cwe", "title": obj["Name"], "body": obj["Description"],
                                  "metadata": obj, "sections": {}, "status": obj["Status"], "description_origin": "official_original",
                                  "language": "en", "provenance": {"url": entry["url"], "sha256": entry["sha256"],
                                                                     "version": entry["version"], "publisher": "CWE Program"}}
            provenance = records[record_id]["provenance"]
            if entry.get("source_format") == "official_xml":
                provenance.update(source_format="official_xml", original_sha256=entry["original_sha256"],
                                  original_path=entry["original_path"], source_pointer=f"Weakness[@ID='{obj['ID']}']")
            for index, related in enumerate(obj.get("RelatedWeaknesses", [])):
                pointer = (f"Weakness[@ID='{obj['ID']}']/Related_Weaknesses/Related_Weakness[{index + 1}]"
                           if entry.get("source_format") == "official_xml" else f"RelatedWeaknesses[{index}]")
                edge(record_id, "CWE-" + str(related["CweID"]), related["Nature"], pointer, provenance)
                relations[-1]["view_id"] = str(related["ViewID"])
                relations[-1]["ordinal"] = related.get("Ordinal")
            for index, capec_id in enumerate(obj.get("RelatedAttackPatterns", [])):
                pointer = (f"Weakness[@ID='{obj['ID']}']/Related_Attack_Patterns/Related_Attack_Pattern[{index + 1}]"
                           if entry.get("source_format") == "official_xml" else f"RelatedAttackPatterns[{index}]")
                edge(record_id, "CAPEC-" + str(capec_id), "related_attack_pattern", pointer, provenance)
    unresolved = sorted({edge["target"] for edge in relations if edge["relation"] in {"tests_weakness", "tests_control", "maps_to_control", "maps_to_weakness"} and edge["target"] not in records})
    return {"schema_version": 1, "snapshot_name": manifest["snapshot_name"], "records": records,
            "relations": relations, "unresolved_targets": unresolved, "source_status": manifest["source_status"]}


def match_api(api, tokens):
    """Never use uniqueness in our dataset to resolve an unspecified overload."""
    hits = []
    short_owner = api.owner.rsplit(".", 1)[-1].replace("$", ".")
    for token in tokens:
        level = None
        try:
            declared = parse_api_signature(token)
        except ValueError:
            declared = None
        if declared:
            if declared == api:
                level = "exact_signature"
        elif "#" in token:
            owner, method = token.split("#", 1)
            if owner == api.owner and method == api.method:
                level = "qualified_method_candidate"
            elif owner == short_owner and method == api.method:
                level = "class_and_method_candidate"
        elif token == api.owner:
            level = "qualified_class_candidate"
        elif token == short_owner:
            level = "short_class_candidate"
        elif token == api.method:
            level = "method_name_candidate"
        if level:
            hits.append({"level": level, "token": token})
    # Co-listing is a project matching heuristic, not an official owner/method pair.
    if any(hit["level"] in {"qualified_class_candidate", "short_class_candidate"} for hit in hits) and api.method in tokens:
        hits.append({"level": "class_and_method_candidate", "token": api.method})
    if not hits:
        return None
    best = min((hit["level"] for hit in hits), key=LEVELS.index)
    return {"level": best, "label": LABELS[best], "tokens": sorted({hit["token"] for hit in hits}),
            "origin": "project_matcher", "matcher_version": MATCHER_VERSION,
            "overload_confirmed": best == "exact_signature"}


def audit_features(features, catalog):
    tests = [r for r in catalog["records"].values() if r["kind"] == "mastg"]
    rows, counts = [], Counter()
    for index, feature in enumerate(features):
        api = parse_api_signature(feature)
        matches = []
        for test in tests:
            tokens = test["metadata"].get("apis", [])
            if isinstance(tokens, str):
                tokens = [tokens]
            match = match_api(api, tokens)
            if match:
                matches.append({**match, "test_id": test["id"], "test_status": test["status"]})
        matches.sort(key=lambda item: (LEVELS.index(item["level"]), item["test_id"]))
        best = matches[0]["level"] if matches else "unmatched"
        counts[best] += 1
        rows.append({"feature_index": index, "signature": feature, "best_match": best, "matches": matches})
    return {"matcher_version": MATCHER_VERSION, "feature_schema_hash": schema_hash(features),
            "feature_count": len(features), "exclusive_counts": {level: counts[level] for level in (*LEVELS, "unmatched")},
            "test_count": len(tests), "tests_with_apis": sum(bool(r["metadata"].get("apis")) for r in tests),
            "tests_with_maswe": sum(bool(r["metadata"].get("maswe")) for r in tests),
            "unique_api_tokens": len({r["target"] for r in catalog["relations"] if r["relation"] == "lists_api"}), "features": rows}


def load_snapshot(path):
    """No HTTP, git, YAML parsing or updates on the inference path."""
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text())
    expected = manifest.pop("manifest_hash", None)
    if expected != object_hash(manifest):
        raise ValueError("Official-source manifest checksum mismatch")
    if manifest.get("schema_version") != 1 or set(manifest.get("compiled", {})) != {"catalog.json", "feature_matches.json"}:
        raise ValueError("Unsupported official-source snapshot schema")
    documents = {}
    for name, checksum in manifest["compiled"].items():
        if name not in {"catalog.json", "feature_matches.json"}:
            raise ValueError("Unexpected compiled snapshot file")
        raw = (path / name).read_bytes()
        if digest(raw) != checksum:
            raise ValueError("Official-source snapshot checksum mismatch")
        documents[name] = json.loads(raw)
    if (documents["catalog.json"].get("schema_version") != 1
            or documents["feature_matches.json"].get("matcher_version") != MATCHER_VERSION):
        raise ValueError("Unsupported official-source catalog or matcher version")
    return {"manifest": {**manifest, "manifest_hash": expected}, "catalog": documents["catalog.json"], "audit": documents["feature_matches.json"]}


def recommend_checks(values, features, snapshot):
    audit, catalog = snapshot["audit"], snapshot["catalog"]
    if schema_hash(features) != audit["feature_schema_hash"] or len(values) != len(features):
        raise ValueError("Official API matching schema differs from input")
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError("API features must be finite nonnegative numbers")
    if (len(audit["features"]) != len(features)
            or any(row["feature_index"] != index or row["signature"] != features[index]
                   for index, row in enumerate(audit["features"]))):
        raise ValueError("Official API audit indices differ from input")
    candidates = {}
    for row in audit["features"]:
        if values[row["feature_index"]] <= 0:
            continue
        for match in row["matches"]:
            if match["test_status"] in {"deprecated", "retired", "replaced"}:
                continue
            test = catalog["records"][match["test_id"]]
            item = candidates.setdefault(test["id"], {"test_id": test["id"], "title": test["title"], "matches": [],
                "test_status": "not_run", "application_conditions": "not_verified", "app_evidence": "api_features_only",
                "official_test": test, "official_relations": [], "related_records": {},
                "required_evidence_origin": "project_rule", "required_app_evidence": [], "selection_origin": "project_matcher"})
            item["matches"].append({**match, "feature_index": row["feature_index"], "signature": row["signature"]})
    for item in candidates.values():
        test = item["official_test"]
        item["best_match"] = min((m["level"] for m in item["matches"]), key=LEVELS.index)
        item["match_label"] = LABELS[item["best_match"]]
        item["recommendation_tier"] = "method_candidate" if LEVELS.index(item["best_match"]) <= 2 else "broad_candidate"
        for match in item["matches"]:
            api = parse_api_signature(match["signature"])
            match["display_name"] = api.owner.rsplit(".", 1)[-1] + "." + api.method
        item["primary_matches"] = [m for m in item["matches"] if LEVELS.index(m["level"]) <= 2]
        item["observed_methods"] = sorted({m["display_name"] for m in item["primary_matches"]})
        direct = [r for r in catalog["relations"] if r["source"] == test["id"] and r["relation"] in {"tests_weakness", "tests_control"}]
        weakness_ids = {r["target"] for r in direct if r["relation"] == "tests_weakness"}
        item["official_relations"] = direct + [r for r in catalog["relations"] if r["source"] in weakness_ids and r["relation"] in {"maps_to_weakness", "maps_to_control"}]
        item["related_records"] = {r["target"]: catalog["records"].get(r["target"]) for r in item["official_relations"]}
        types = test["metadata"].get("type", [])
        rules = catalog["project_rules"]
        item["required_app_evidence"] = list(rules["base_evidence"])
        if "dynamic" in types:
            item["required_app_evidence"].extend(rules["dynamic_evidence"])
        item["project_rule_version"] = rules["version"]
        item["project_rule_review_status"] = rules["review_status"]
    ordered = sorted(candidates.values(), key=lambda item: (LEVELS.index(item["best_match"]), item["test_id"]))
    return {"status": "available", "snapshot_id": snapshot["manifest"]["manifest_hash"], "snapshot_name": catalog["snapshot_name"],
            "matcher_version": MATCHER_VERSION, "coverage": {key: audit[key] for key in ("feature_count", "exclusive_counts", "tests_with_apis", "test_count")},
            "source_status": snapshot["manifest"]["source_status"], "source_lock": snapshot["manifest"]["source_lock"],
            "project_rules": catalog["project_rules"], "recommendations": ordered,
            "score_effect": "not_computed_for_standard_candidates", "security_findings": []}


def project_contexts(values, features, snapshot, catalog):
    """Resolve existing conditional rules to pinned originals, without officializing the rule."""
    indices = {feature: index for index, feature in enumerate(features)}
    contexts = {}
    for api in catalog["api_evidence"]:
        index = indices.get(api["raw_signature"])
        if index is None or values[index] <= 0 or not api.get("security_context_id"):
            continue
        context_id = api["security_context_id"]
        contexts.setdefault(context_id, []).append(index)
    result = []
    for context_id, observed in contexts.items():
        context = catalog["security_contexts"][context_id]
        for link in context["links"]:
            source = catalog["sources"][link["source_id"]]
            identifier = source.get("identifier")
            if source["role"] not in {"attack_mobile", "masvs", "mastg", "cwe"} or not identifier:
                continue
            record = snapshot["catalog"]["records"].get(identifier)
            result.append({"origin": "project_rule", "context_id": context_id, "target": identifier,
                           "catalog_version": catalog["catalog_version"], "review_status": context["review_status"],
                           "observed_feature_indices": observed, "connection_reason": link["connection_reason"],
                           "required_conditions": link["required_conditions"], "source_url": source["url"],
                           "official_record": record, "application_conditions": "not_verified", "test_status": "not_run"})
    return result


def attach_official_evidence(result, values, features, snapshot, catalog, *, assets=None):
    result["official_security"] = recommend_checks(values, features, snapshot)
    result["official_security"]["project_contexts"] = project_contexts(values, features, snapshot, catalog)
    if snapshot["catalog"].get("android_methods"):
        result["official_security"]["android_methods"] = snapshot["catalog"]["android_methods"]
    if assets is not None and snapshot["catalog"].get("function_rules"):
        from graduation.core.documented_sensitivity import analyze_documented_functions
        functions = analyze_documented_functions(values, features, assets, snapshot,
                                                 repetitions=result["repetitions"], seed=result["seed"])
        if functions["before"] != result["before"] or functions["input_hash"] != result["input_hash"]:
            raise ValueError("Additional function calculation differs from original input or reference")
        result["documented_functions"] = functions
