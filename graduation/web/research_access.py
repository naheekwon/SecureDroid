"""Keep research maintenance outside the default user application.

This switch controls HTTP access only. Loading recorded decisions, pinned rules,
and evidence for analysis must never depend on it.
"""

from flask import abort, request


RESEARCH_ENDPOINTS = frozenset({
    "sensitivity.review", "sensitivity.download_review",
    "sensitivity.download_meaning", "sensitivity.download_documentation",
})
RESEARCH_VIEWS = frozenset({"provenance"})


def register_research_access(app):
    app.config.setdefault("SENSITIVITY_RESEARCH_TOOLS", False)

    @app.before_request
    def restrict_research_http():
        if app.config.get("SENSITIVITY_RESEARCH_TOOLS") is True:
            return
        if (request.endpoint in RESEARCH_ENDPOINTS or
                (request.endpoint == "sensitivity.result" and
                 request.args.get("view") in RESEARCH_VIEWS)):
            abort(404)
        # A normal analysis always uses the existing latest valid review. Do not
        # allow a forged form to select an older decision and bypass exclusions.
        if request.endpoint == "sensitivity.run" and request.form.get("review_id"):
            abort(403, description="검토 기록 선택은 개발용 실행에서만 사용할 수 있습니다.")

    @app.context_processor
    def research_context():
        return {"research_tools_enabled": app.config.get("SENSITIVITY_RESEARCH_TOOLS") is True}
