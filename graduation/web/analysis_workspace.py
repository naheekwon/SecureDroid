"""Compact, sample-scoped presentation; never change stored scores or reviews."""

import json

from graduation.core.api_signatures import parse_api_signature
from graduation.core.drift_assets import content_hash
from graduation.core.paths import KNOWLEDGE_DIR
from graduation.web.sensitivity_presentation import community_views, group_views
from graduation.web.result_display import community_sections


METRICS = {"H": "커뮤니티 분포 엔트로피", "R": "활성 API 간 간선의 커뮤니티 교차 비율", "C": "활성 API의 고정 그래프 차수 중심성 평균"}
CHECK_SUMMARIES = {
    "permissions": "Manifest 선언, 실제 권한 승인, 정밀도와 전경·배경 실행 조건을 확인합니다.",
    "purpose": "수집 목적에 필요한 정밀도·빈도와 사용자 동의, 제3자 전달 범위를 확인합니다.",
    "storage": "위치 데이터를 저장한다면 파일·DB·캐시의 접근 보호를 확인합니다.",
    "network": "위치 데이터를 전송한다면 수신자와 암호화·인증서 검증을 확인합니다.",
    "logging": "위치 값이 로그로 흐른다면 출시 빌드의 노출·정제·접근 범위를 확인합니다.",
    "adversary_context": "무단 수집 정황이 있다면 실제 수집·수신자와 동의 여부를 대조합니다.",
}


def load_notes():
    notes = json.loads((KNOWLEDGE_DIR / "community_api_notes.json").read_text(encoding="utf-8"))
    signatures = [row["signature"] for row in notes["methods"]]
    if len(set(signatures)) != len(signatures) or notes["review_status"] != "pending_human_review":
        raise ValueError("Invalid supplemental community documentation")
    for row in notes["methods"]:
        parse_api_signature(row["signature"])
        if row["source"] not in notes["sources"]:
            raise ValueError("Missing community documentation source")
    return notes


def unique(items, key):
    return list({item[key]: item for item in items}.values())


def build_workspace(result, assets, catalog, notes, meaning_bundle=None, evidence=()):
    locations = group_views(result, catalog)
    linked = community_views(result, locations)
    functions = {}
    for group in result["groups"]:
        view = locations[group["group_id"]]
        functions[group["group_id"]] = {**group, "view": view, "kind": "location",
            "summary": view["operation"], "checks": view["checks"],
            "sources": unique([api["source"] for api in view["apis"]], "url")}
    for group in result.get("documented_functions", {}).get("groups", []):
        functions[group["group_id"]] = {**group, "kind": "webview", "summary": group["security_interpretation"],
            "sources": [{"title": method["owner"].rsplit(".", 1)[-1] + "." + method["method"], "url": method["provenance"]["url"]}
                        for method in group["method_contracts"]],
            "checks": [{"id": str(i), "title": text, "question": text,
                        "required_artifacts": ["동일 앱의 소스/DEX", "허가된 실행 기록"]}
                       for i, text in enumerate(group["checks"])]}
    by_signature = {row["signature"]: row for row in notes["methods"]}
    official = result.get("official_security", {})
    documented = set(official.get("android_methods", {})) | set(by_signature)
    documented.update(api["signature"] for view in locations.values() for api in view["apis"])
    if meaning_bundle:
        documented.update(meaning_bundle["api_documents"])
    groups = result.get("community_analysis", {}).get("groups", [])
    cards = {}
    for group in groups:
        members = group["removed_apis"]
        extra = [{**by_signature[api["signature"]], "feature_index": api["feature_index"]}
                 for api in members if api["signature"] in by_signature]
        facts, sources, checks, labels = [], [], [], []
        for function in linked[group["group_id"]]:
            labels.append(function["label"])
            if function["kind"] == "location":
                facts.extend(fact["operation"] for fact in function["facts"])
                sources.extend(fact["source"] for fact in function["facts"])
                checks.extend({**check, "key": "location:" + check["id"], "function_id": function["group_id"]}
                              for check in function["checks"])
            else:
                facts.append(functions[function["group_id"]]["summary"])
                sources.extend({"title": contract["owner"].rsplit(".", 1)[-1] + "." + contract["method"], "url": contract["provenance"]["url"]}
                               for contract in function["contracts"])
                checks.extend({**check, "key": function["group_id"] + ":" + check["id"],
                               "sources": functions[function["group_id"]]["sources"], "function_id": function["group_id"]}
                              for check in functions[function["group_id"]]["checks"])
        if extra:
            labels.extend(dict.fromkeys(item["category"] for item in extra))
            sources.extend({**notes["sources"][item["source"]],
                            "url": notes["sources"][item["source"]]["url"] + "#" + item["anchor"]} for item in extra)
            checks.extend({**check, "key": check["id"], "sources": [notes["sources"][sid] for sid in check["source_ids"]]}
                          for check in notes["checks"])
        labels = list(dict.fromkeys(labels))
        if extra:
            summary = "관측 API는 " + " · ".join(labels) + "에 관련됩니다. 실제 통신 대상과 데이터 보호 방식은 코드·통신 기록에서 확인해야 합니다."
        elif len(labels) > 1:
            summary = "관측 API에서 " + " · ".join(labels) + " 관련 기능이 연결됩니다. 각 호출의 인자와 처리 결과는 추가 확인 대상입니다."
        elif len(facts) > 1:
            summary = "관측 API는 " + labels[0] + "에 관련됩니다. 수신 방식과 적용 조건은 오버로드별로 확인해야 합니다."
        elif facts:
            summary = facts[0]
        else:
            summary = "현재 공식 기능 설명이 연결되지 않았습니다. 실제 구성 API를 문서 대조 대상으로 확인할 수 있습니다."
        candidates = [item for item in group["check_candidates"] if item["tier"] == "method_candidate"]
        for item in candidates:
            checks.append({"key": item["test_id"], "title": item["title"], "question": item["required_app_evidence"][0] if item["required_app_evidence"] else "적용 조건 확인 필요",
                           "required_artifacts": item["required_app_evidence"], "check_id": item["test_id"],
                           "sources": [{"title": item["test_id"], "url": item["official_source"]["url"]}]})
        known = sum(api["signature"] in documented for api in members)
        checks = unique(checks, "key")
        for item in checks:
            item["brief"] = CHECK_SUMMARIES.get(item.get("id"), item["question"])
        states = [item["review_status"] for item in linked[group["group_id"]]]
        review_label = ("근거 매핑 미검토" if extra or any(state != "approved_in_local_record" for state in states)
                        else "로컬 검토 완료" if states else "기능 근거 미연결")
        cards[group["group_id"]] = {"summary": summary, "label": " · ".join(labels) or "기능 근거 미연결",
            "sources": unique(sources, "url"), "checks": checks, "notes": extra, "review_label": review_label,
            "documented_count": known, "functions": linked[group["group_id"]]}
        if meaning_bundle:
            from graduation.core.security_meaning import community_meaning
            meaning = community_meaning(result, group, meaning_bundle, evidence)
            card = cards[group["group_id"]]
            card.update(meaning=meaning, summary=meaning["summary"], label=meaning["label"],
                        documented_count=meaning["documented_count"],
                        sources=unique([{"title": doc["source"]["title"], "url": doc["url"]}
                                        for doc in meaning["documents"].values()], "url"))
            if meaning["documented_count"] and card["review_label"] == "기능 근거 미연결":
                card["review_label"] = "기능 근거 매핑 검토 대기"
    observed_groups = groups or list(functions.values())
    active_signatures = {api["signature"] for group in observed_groups for api in group["removed_apis"]}
    density = result.get('service_score',{}).get('symbol')=='A'
    structural = result.get('service_score',{}).get('symbol')=='S'
    delta_key = 'delta_A' if density else 'delta_S' if structural else 'delta_signed'
    return {"groups": groups, "cards": cards, "functions": functions, "metrics": METRICS,
            "structural": structural, "density": density, "score_key": 'A' if density else 'S' if structural else 'D',
            "delta_key": delta_key, "delta_symbol": 'ΔA' if density else 'ΔS' if structural else 'ΔD',
            **community_sections(groups, delta_key),
            "coverage_count": len(documented.intersection(assets.features)),
            "active_coverage": len(documented.intersection(active_signatures)),
            "notes": notes, "notes_hash": content_hash(notes),
            "meaning_bundle": meaning_bundle,
            "meaning_added_after_analysis": bool(meaning_bundle) and result.get('security_meaning', {}).get('snapshot_hash')!=meaning_bundle['snapshot_hash'],
            "notes_added_after_analysis": "community_documentation" not in result}


def community_graph(result, group, assets):
    """An exact induced subgraph, including isolated active members; no archive data."""
    nodes = [{"id": api["feature_index"], "name": api["display_name"], "signature": api["signature"],
              "degree": api["active_degree"]} for api in group["removed_apis"]]
    ids = {node["id"] for node in nodes}
    edges = [{"source": int(a), "target": int(b), "weight": float(data["weight"])}
             for a, b, data in assets.graph.subgraph(ids).edges(data=True)]
    return {"sample_row": result["sample_row_index"], "community_id": group["community_id"],
            "input_hash": result["input_hash"], "asset_hash": result["asset_hash"], "nodes": nodes, "edges": edges}
