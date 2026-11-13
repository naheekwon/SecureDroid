"""Resolve documented facts and conditional investigation guidance, never findings."""


STANDARD_ROLES = {"attack_mobile", "masvs", "mastg", "cwe"}
ROLE_LABELS = {
    "api_reference": "Android API 기능",
    "permissions": "Android 권한 조건",
    "security_risks": "Android 보안 권고",
    "attack_mobile": "ATT&CK Mobile 행위 맥락",
    "masvs": "OWASP MASVS 요구사항",
    "mastg": "OWASP MASTG 점검 절차",
    "cwe": "CWE 조건부 약점 유형",
}


def validate_security_contexts(catalog: dict) -> None:
    contexts = catalog.get("security_contexts", {})
    if catalog["schema_version"] == 2 and not contexts:
        raise ValueError("Security evidence contexts are required in schema 2")
    for context in contexts.values():
        if context.get("review_status") != "pending_human_review":
            raise ValueError("Security connections require independent human review")
        if not context.get("resource") or not context.get("tool_interpretation"):
            raise ValueError("Security context needs a resource and a separate interpretation")
        checks = context["checks"]
        check_ids = {item["id"] for item in checks}
        if len(check_ids) != len(checks) or not checks:
            raise ValueError("Checks need unique IDs")
        links = context["links"]
        if len({link["source_id"] for link in links}) != len(links):
            raise ValueError("Duplicate context source")
        for link in links:
            source = catalog["sources"].get(link["source_id"])
            if not source or source["usage"].startswith("navigation_only"):
                raise ValueError("A specific, resolved source is required for security context")
            for key in ("section", "documented_fact", "connection_reason", "required_conditions"):
                if not isinstance(link.get(key), str) or not link[key].strip():
                    raise ValueError("Connections need separate facts, reasons and conditions")
            if link.get("application_status") != "not_assessed":
                raise ValueError("Feature evidence cannot establish security findings")
            if not link["check_ids"] or not set(link["check_ids"]) <= check_ids:
                raise ValueError("Connection has unresolved follow-up checks")
        for check in checks:
            if check.get("status") != "not_checked":
                raise ValueError("Catalog checks have not been performed on an app")
            if any(not check.get(key) for key in ("title", "question", "applicability", "required_artifacts", "source_ids")):
                raise ValueError("Checks need conditions, artifacts and sources")
            for source_id in check["source_ids"]:
                if not any(link["source_id"] == source_id and check["id"] in link["check_ids"] for link in links):
                    raise ValueError("Check source is not justified by a matching connection")
    for api in catalog["api_evidence"]:
        context_id = api.get("security_context_id")
        if context_id is not None and context_id not in contexts:
            raise ValueError("Unresolved API security context")
        if catalog["schema_version"] == 2 and not context_id:
            raise ValueError("Schema 2 APIs need an explicit reviewed-scope context")


def source_detail(catalog: dict, source_id: str, *, section: str = "", anchor: str = "") -> dict:
    source = catalog["sources"][source_id]
    return {
        "source_id": source_id, "title": source["title"],
        "identifier": source.get("identifier"), "role": source["role"],
        "role_label": ROLE_LABELS[source["role"]],
        "url": source["url"] + ("#" + anchor if anchor else ""),
        "section": section, "checked_on": source["checked_on"],
        "version_scope": source.get("version_scope", "확인일 기준 현행 문서; 과거 앱 적용 여부 미확인"),
    }


def describe_api_evidence(api: dict, catalog: dict) -> dict:
    """Also used on the review screen, where API presence is NOT yet an observation."""
    method = source_detail(catalog, api["api_source_id"], section=api["api_anchor"], anchor=api["api_anchor"])
    facts = [{"kind": "operation", "statement": api["documented_operation"], "source": method}]
    requirement = catalog["permission_requirements"].get(api["permission_requirement_id"])
    if requirement:
        facts.append({"kind": "permission", "statement": (" OR " if requirement["operator"] == "any_of" else " AND ").join(requirement["permissions"]),
                      "scope": requirement["scope"], "source": method})
    context = catalog.get("security_contexts", {}).get(api.get("security_context_id"))
    connections, checks = [], []
    if context:
        connections = [{**link, "source": source_detail(catalog, link["source_id"], section=link["section"])}
                       for link in context["links"]]
        checks = [{**check, "sources": [source_detail(catalog, source_id) for source_id in check["source_ids"]]}
                  for check in context["checks"]]
    method_check = {
        "id": "method_" + api["id"], "title": "정확한 호출·인자·데이터 처리",
        "applicability": "해당 오버로드의 호출 코드를 확보한 뒤",
        "question": " · ".join(api["additional_checks"]),
        "required_artifacts": ["원본 APK의 DEX 또는 소스", "허가된 테스트의 호출·반환값/콜백 기록"],
        "source_ids": [api["api_source_id"]], "sources": [method], "status": "not_checked",
    }
    return {
        "documented_facts": facts,
        "resource": context["resource"] if context else "미확인",
        "security_interpretation": context["tool_interpretation"] if context else "추가 근거 검토 필요",
        "security_connection_review_status": "pending_human_review",
        "security_connections": connections,
        "security_risk_source_ids": [link["source_id"] for link in connections if link["source"]["role"] == "security_risks"],
        "standard_refs": [link for link in connections if link["source"]["role"] in STANDARD_ROLES],
        "follow_up_checks": [method_check, *checks],
        "security_risk_mapping_status": "conditional_context_not_a_finding" if connections else "not_assigned_in_pilot",
        "security_findings": [],
        "unknowns": ["Manifest 선언", "런타임 권한 승인", "OS·targetSdk 적용 조건", "실제 호출 위치·인자·실행",
                     "위치 반환·콜백 수신", "저장·로그·전송 경로", "취약점·공격 수행 여부"],
    }
