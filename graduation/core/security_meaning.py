"""Offline, observed-signature-scoped interpretations; no score or finding generation."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re

from graduation.core.api_signatures import parse_api_signature
from graduation.core.official_security import object_hash
from graduation.core.paths import ARTIFACTS_DIR


DEFAULT_BUNDLE = ARTIFACTS_DIR / "security-meaning-2026-11-02-v5" / "meaning.json"
FAMILIES = {"android": "Android Developers", "masvs": "OWASP MASVS", "maswe": "OWASP MASWE",
            "mastg": "OWASP MASTG", "cwe": "CWE", "attack_mobile": "MITRE ATT&CK Mobile", "unknown": "근거 미수집"}


def validate_bundle(bundle):
    if bundle.get("schema_version") != 1 or object_hash({k:v for k,v in bundle.items() if k != "snapshot_hash"}) != bundle.get("snapshot_hash"):
        raise ValueError("Security interpretation snapshot checksum mismatch")
    seen = set()
    for signature, doc in bundle["api_documents"].items():
        parse_api_signature(signature)
        if doc["signature"] != signature or doc["source_id"] not in bundle["sources"]:
            raise ValueError("Unresolved API documentation")
        if doc.get('body_id') and doc['body_id'] not in bundle.get('method_bodies', {}):
            raise ValueError('Missing published method body')
    for rule in bundle["rules"]:
        if not re.fullmatch(r"[a-z][a-z0-9_]+", rule["id"]) or rule["id"] in seen:
            raise ValueError("Invalid or duplicate interpretation rule")
        seen.add(rule["id"])
        if (rule["origin"] != "project_rule" or rule["match_type"] != "exact_feature_signature"
                or rule["review_status"] != "pending_human_review" or rule["test_status"] != "not_run"
                or rule["application_status"] != "not_verified"):
            raise ValueError("Project rules cannot assert approval or app findings")
        if not all(rule.get(key) for key in ("signatures", "why", "condition", "question", "required_artifacts", "references")):
            raise ValueError("Incomplete interpretation rule")
        for signature in rule["signatures"]:
            parse_api_signature(signature)
        for ref in rule["references"]:
            if ref["source_id"] not in bundle["sources"] or not ref.get("reason"):
                raise ValueError("Unresolved or unjustified source")
    for relation in bundle["official_relations"]:
        if relation["origin"] != "official_published" or not relation.get("provenance") or not relation.get("source_pointer"):
            raise ValueError("Official relations need publisher provenance")
    return bundle


def load_bundle(path=DEFAULT_BUNDLE):
    if path is None or not Path(path).is_file():
        return None
    return validate_bundle(json.loads(Path(path).read_text(encoding="utf-8")))


def resolved_source(source, reason=""):
    url = source.get("url") or source.get("provenance", {}).get("url", "")
    if source["kind"] == "cwe" and source.get("id", "").startswith("CWE-"):
        url = "https://cwe.mitre.org/data/definitions/" + source["id"][4:] + ".html"
    return {**source, "family": FAMILIES.get(source["kind"], source["kind"]), "reason": reason,
            "available": source.get("availability", "collected") == "collected",
            "url": url}


def condition_report_label(records):
    """Report analyst assertions without promoting them to findings or test results."""
    if not records:
        return "조건 확인 전"
    states = Counter(row["record"].get("application_conditions", "not_verified") for row in records)
    labels = [("analyst_reported_supported", "조건 충족"),
              ("analyst_reported_not_supported", "조건 미충족"), ("not_verified", "미확인")]
    return "분석자 보고: " + " · ".join(f"{label} {states[key]}건" for key, label in labels if states[key])


def community_meaning(result, community, bundle, evidence=()):
    members = community["removed_apis"]
    docs, checks, candidates = {}, [], []
    for api in members:
        doc = bundle["api_documents"].get(api["signature"]) if bundle else None
        if doc:
            docs[str(api["feature_index"])] = {**doc, "display_name": api["display_name"],
                "body": bundle.get('method_bodies', {}).get(doc.get('body_id'), doc.get('body', '')),
                "feature_index": api["feature_index"], "source": resolved_source(bundle["sources"][doc["source_id"]])}
    for rule in bundle["rules"] if bundle else []:
        matched = [api for api in members if api["signature"] in rule["signatures"]]
        if not matched:
            continue
        refs = [resolved_source(bundle["sources"][ref["source_id"]], ref["reason"]) for ref in rule["references"]]
        ids = {r["id"] for r in refs}
        target = f"security:{community['community_id']}:{rule['id']}"
        records = [row for row in evidence if row["record"]["target"] == target]
        checks.append({**rule, "matches": matched, "api_indices": [a["feature_index"] for a in matched],
            "match_label": "API 특징 서명 일치 · 프로젝트 조건부 규칙", "references": refs,
            "official_relations": [r for r in bundle["official_relations"] if r["source"] in ids and r["target"] in ids],
            "target": target, "evidence_records": records, "evidence_count": len(records),
            "connection_status": "source_connected" if all(r["available"] for r in refs) else "source_incomplete"})
    existing = {c["test_id"]: c for c in result.get("official_security", {}).get("recommendations", [])}
    for candidate in community.get("check_candidates", []):
        original = existing.get(candidate["test_id"])
        if not original:
            continue
        matches = [m for m in candidate["matches"] if any(m["feature_index"] == a["feature_index"] and m["signature"] == a["signature"] for a in members)]
        if not matches:
            continue
        record = original["official_test"]
        refs = [resolved_source(record, "공식 테스트의 절차를 참고합니다. 관측 API와의 연결은 프로젝트 매칭 후보입니다.")]
        for id, r in original["related_records"].items():
            supplement = bundle["sources"].get(id) if bundle else None
            source = r or supplement
            if source:
                refs.append(resolved_source(source, "해당 MASTG 테스트의 공식 관계를 따라 연결된 요구사항·약점입니다."))
            else:
                refs.append(resolved_source({"id": id, "kind": "cwe" if id.startswith("CWE-") else "unknown", "title": "정의 본문 미수집", "availability": "unavailable"}, "공식 관계의 식별자만 확인됐습니다."))
        item = {"id": candidate["test_id"], "title": candidate["title"], "matches": matches,
            "api_indices": [m["feature_index"] for m in matches], "match_label": candidate["match_label"] + " · 정확 서명 연결 아님" if candidate["best_match"] != "exact_signature" else candidate["match_label"],
            "match_type": candidate["best_match"], "origin": "project_matcher", "review_status": "pending_human_review",
            "test_status": "not_run", "application_status": "not_verified", "references": refs,
            "why": "공식 MASTG API 메타데이터와 관측 특징의 이름이 일치해 제안한 조사 후보입니다.",
            "condition": "정확한 호출·오버로드·인자와 공식 Observation/Evaluation의 적용 조건을 추가 확인해야 합니다.",
            "question": "호출 코드를 확인한 뒤 공식 테스트의 Observation·Evaluation과 대조하세요. 이름 일치는 테스트 적용 또는 통과·실패를 뜻하지 않습니다.",
            "required_artifacts": candidate["required_app_evidence"], "official_relations": original["official_relations"],
            "target": candidate["test_id"], "evidence_records": [e for e in evidence if e["record"]["target"] == candidate["test_id"]],
            "evidence_count": sum(e["record"]["target"] == candidate["test_id"] for e in evidence), "connection_status": "candidate",
            "official_test_id": candidate["test_id"]}
        # Search/name candidates are retained for audit, never promoted to recommendations.
        candidates.append(item)
    for check in checks + candidates:
        check["condition_label"] = condition_report_label(check["evidence_records"])
        for source in check['references']:
            source['short_title'] = (bundle or {}).get('reference_labels', {}).get(source['id'], source['title'])
        check['observed_names'] = list(dict.fromkeys(a['display_name'] for a in check['matches']))
    checks.sort(key=lambda c:c.get('display_priority', 30))
    functions = Counter(doc["function"] for doc in docs.values())
    known = len(docs)
    grouped = []
    checked_ids = {i for c in checks for i in c['api_indices']}
    for function,count in functions.most_common():
        members_docs = [d for d in docs.values() if d['function']==function]
        grouped.append({'label':function,'count':count,'api_indices':[d['feature_index'] for d in members_docs],
            'summary':members_docs[0].get('function_summary', members_docs[0]['fact']),
            'security_state': 'recommended' if any(d['feature_index'] in checked_ids for d in members_docs)
                else 'no_specific_recommendation' if all(d.get('security_mapping')=='no_specific_recommendation' for d in members_docs)
                else 'not_mapped'})
    label = " · ".join(f['label'] for f in grouped[:2]) if functions else "관측 API 기능"
    supporting = sorted(grouped[2:], key=lambda f: f['security_state']!='recommended')
    selected_summary = next((f['summary'] for f in grouped if f['security_state']=='recommended'), grouped[0]['summary'] if grouped else '')
    summary = (" · ".join(f"{f['label']} {f['count']}개" for f in grouped[:2]) + "가 관측됐습니다. "
               + ("함께 관측된 기능은 " + ", ".join(f['label'] for f in supporting[:3])
                  + (f" 등 {len(grouped)-2}종입니다." if len(grouped)>5 else "입니다.") if len(grouped)>2
                  else selected_summary) if grouped else "이 API 구성에 대한 기능 분류는 아직 연결되지 않았습니다.")
    if known < len(members):
        summary += f" 나머지 {len(members) - known}개는 공식 문서 대조가 필요합니다."
    sources = {r["id"]:r for check in checks for r in check["references"]}
    return {"label": label, "summary": summary, "documents": docs, "documented_count": known,
            'function_groups': grouped, 'unmapped_count': len(members)-known,
            'exact_document_count':sum(d.get('document_binding')!='qualified_class_context' for d in docs.values()),
            'empty_state':'no_specific_recommendation' if grouped and all(g['security_state']=='no_specific_recommendation' for g in grouped) else 'not_mapped',
            "checks": checks, "candidates": candidates, "sources": list(sources.values()),
            "families": list(dict.fromkeys(r["family"] for r in sources.values() if r["available"])),
            "bundle_hash": bundle["snapshot_hash"] if bundle else None,
            "availability": "available" if bundle else "snapshot_unavailable", "test_status": "not_run"}


def meaning_targets(result, bundle):
    targets = {}
    for group in result.get("community_analysis", {}).get("groups", []):
        active = {a["signature"] for a in group["removed_apis"]}
        for rule in bundle["rules"] if bundle else []:
            if active.intersection(rule["signatures"]):
                targets[f"security:{group['community_id']}:{rule['id']}"] = f"C{group['community_id']} · {rule['title']}"
    return targets
