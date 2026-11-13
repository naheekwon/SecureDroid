"""Read-only presentation of pinned evidence; no retrieval or rule mutation."""

from urllib.parse import urljoin, urlsplit

from markdown_it import MarkdownIt
from markupsafe import Markup, escape

from graduation.web.sensitivity_presentation import official_document_url


def review_label(status):
    return {"pending_human_review": "사람 검토 대기", "approved_in_local_record": "로컬 기록에서 승인",
            "approved": "검토 승인", "rejected": "검토 반려", "pending": "검토 대기"}.get(status, "검토 상태 미확인")


def reference_label(source):
    labels = {"ANDROID-CLIENT": "HTTP 인증 요청의 콜백 처리", "ANDROID-NETWORK": "안전한 네트워크 통신",
              "ANDROID-EXPORTED": "컴포넌트 외부 노출 설정", "ANDROID-LOCATION-log_info_disclosure": "로그의 민감 정보 노출",
              "ANDROID-LOCATION-location_permissions": "위치 권한·버전별 조건"}
    return labels.get(source["id"], source.get("short_title") or source.get("title", "공식 설명"))


def reference_citation(source):
    family, id = source.get("family", "공식 자료"), source["id"]
    if family.startswith("OWASP "):
        return "OWASP " + id
    if family == "CWE":
        return id
    if family == "MITRE ATT&CK Mobile":
        return "MITRE ATT&CK Mobile · " + id
    return family


def evidence_view(card, reference=None, api=None):
    """Only sources/API bodies actually linked to the selected community."""
    meaning = card.get("meaning", {}) if card else {}
    sources = meaning.get("sources", [])
    document = None
    if reference is not None and api is not None:
        raise ValueError("Select one evidence document")
    if reference is not None:
        document = next((s for s in sources if s["id"] == reference), None)
        if document is None:
            raise ValueError("Source is not linked to this community")
    if api is not None:
        doc = meaning.get("documents", {}).get(str(api))
        if doc is None:
            raise ValueError("API document is not linked to this community")
        document = {**doc["source"], "body": doc["body"], "url": doc["url"],
                    "title": doc["display_name"], "api_signature": doc["signature"]}
    return {"sources": sources, "document": document}


def render_official_markdown(body, base_url=""):
    """Render pinned Markdown without executable HTML or automatic image loads."""
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    tokens = md.parse(body or "공식 본문 미수집")

    def normalize(items):
        for token in items:
            if token.type == "link_open":
                href = token.attrGet("href") or ""
                href = official_document_url(urljoin(base_url, href))
                # Relative links must resolve to a verified web source; never file/data/script.
                token.attrSet("href", href if urlsplit(href).scheme in {"https", "http"} else "#")
                token.attrSet("rel", "noopener noreferrer")
            if token.children:
                normalize(token.children)

    normalize(tokens)
    md.renderer.rules["image"] = lambda ts, i, options, env: str(escape(ts[i].content))
    return Markup(md.renderer.render(tokens, md.options, {}))
