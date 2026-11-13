"""Group sourced facts for display without changing the stored evidence or score."""

import math
import re
from urllib.parse import urlsplit

from graduation.core.api_signatures import parse_api_signature
from graduation.core.security_evidence import describe_api_evidence


def official_document_url(source_url):
    """Link to published OWASP pages without rewriting immutable source provenance."""
    parsed = urlsplit(source_url)
    if parsed.scheme != "https" or parsed.netloc != "github.com":
        return source_url
    match = re.fullmatch(r"/OWASP/(mastg|maswe|masvs)/blob/[0-9a-f]{40}/(.+)", parsed.path)
    if not match:
        return source_url
    repository, path = match.groups()
    category = r"MASVS-(?:STORAGE|CRYPTO|AUTH|NETWORK|PLATFORM|CODE|RESILIENCE|PRIVACY)"
    if repository == "mastg":
        document = re.fullmatch(rf"tests(?:-beta)?/(android|ios)/({category})/(MASTG-TEST-[0-9]+)\.md", path)
        if document:
            return "https://mas.owasp.org/MASTG/tests/" + "/".join(document.groups()) + "/"
    elif repository == "maswe":
        document = re.fullmatch(rf"weaknesses/({category})/(MASWE-[0-9]+)\.md", path)
        if document:
            return "https://mas.owasp.org/MASWE/" + "/".join(document.groups()) + "/"
    elif repository == "masvs":
        document = re.fullmatch(rf"controls/({category}-[0-9]+)\.md", path)
        if document:
            return "https://mas.owasp.org/MASVS/controls/" + document[1] + "/"
    return source_url


def group_views(result, catalog):
    definitions = {item["id"]: item for item in catalog["api_evidence"]}
    views = {}
    for group in result["groups"]:
        observed = {item["evidence_id"]: item for item in group["removed_apis"]}
        apis, connections, checks, permissions, interpretations, resources = [], {}, {}, {}, {}, {}
        for evidence_id in group["evidence_ids"]:
            api = definitions[evidence_id]
            evidence = describe_api_evidence(api, catalog)
            signature = parse_api_signature(api["raw_signature"])
            apis.append({"id": evidence_id, "name": signature.owner.rsplit(".", 1)[-1] + "." + signature.method,
                         "parameters": ", ".join(signature.parameter_types), "signature": signature.raw,
                         "operation": api["documented_operation"], "added": api["added_api"],
                         "deprecated": api["deprecated_api"], "source": evidence["documented_facts"][0]["source"],
                         "observed": observed.get(evidence_id)})
            for fact in evidence["documented_facts"]:
                if fact["kind"] == "permission":
                    permissions[fact["statement"]] = fact
            interpretations[evidence["security_interpretation"]] = None
            resources[evidence["resource"]] = None
            for link in evidence["security_connections"]:
                connections[link["source_id"]] = link
            for check in evidence["follow_up_checks"]:
                if not check["id"].startswith("method_"):
                    checks[check["id"]] = check
        control = group["interpretation"].get("control_magnitude")
        comparison_note = None
        if control:
            magnitude = abs(group["change"]["delta_signed"])
            if math.isclose(magnitude, control["median"], rel_tol=1e-10, abs_tol=1e-12):
                relation = "같은 수준입니다"
            elif magnitude < control["median"]:
                relation = "작습니다"
            else:
                relation = "큽니다"
            comparison_note = f"|ΔD|는 같은 개수의 다른 API 제거 {control['draw_count']}회 비교의 중앙값({control['median']:.8f})과 " + (
                relation if relation == "같은 수준입니다" else "비교해 " + relation)
        methods = {}
        for api in apis:
            if api["observed"]:
                methods.setdefault(api["name"], []).append(api["observed"])
        views[group["group_id"]] = {
            "apis": apis, "methods": methods, "connections": list(connections.values()),
            "checks": list(checks.values()), "permissions": list(permissions.values()),
            "interpretations": list(interpretations), "resources": list(resources),
            "operation": apis[0]["operation"] if len(apis) == 1 else group["label"] + ". 수신 방식·적용 버전은 오버로드별로 다릅니다.",
            "comparison_note": comparison_note,
            "review_label": "로컬 검토 완료" if group["effective_review_status"] == "approved_in_local_record" else "근거 매핑 미검토",
        }
    return views


def chart_payload(result):
    # Provenance and review identities stay in the JSON export and rule manager.
    return {"groups": [{key: group[key] for key in ("group_id", "comparison", "change")} for group in result["groups"]]}


def community_views(result, location_views):
    """Use only evidence for the selected community's observed API signatures."""
    extra = {group["group_id"]: group for group in result.get("documented_functions", {}).get("groups", [])}
    views = {}
    for community in result.get("community_analysis", {}).get("groups", []):
        functions = []
        for link in community["function_evidence"]:
            observed = set(link["feature_indices"])
            apis = [api for api in community["removed_apis"] if api["feature_index"] in observed]
            if link["kind"] == "location":
                view = location_views[link["group_id"]]
                facts = [api for api in view["apis"] if api["observed"] and api["observed"]["feature_index"] in observed]
                functions.append({**link, "apis": apis, "facts": facts, "permissions": view["permissions"],
                    "interpretations": view["interpretations"], "checks": view["checks"],
                    "details_anchor": "group-" + link["group_id"]})
            else:
                group = extra[link["group_id"]]
                signatures = {api["signature"] for api in apis}
                functions.append({**link, "apis": apis, "contracts": [method for method in group["method_contracts"] if method["signature"] in signatures],
                    "interpretations": [group["security_interpretation"]], "checks": group["checks"],
                    "details_anchor": "documented-" + link["group_id"]})
        views[community["group_id"]] = functions
    return views
