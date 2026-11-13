"""Explicit public-demo boundary; local research workflows remain unchanged."""

from collections import deque
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from flask import abort, current_app, request
from werkzeug.middleware.proxy_fix import ProxyFix


PUBLIC_ENDPOINTS = frozenset({
    "index", "analyze", "static", "health", "sensitivity.home", "sensitivity.run",
    "sensitivity.result", "sensitivity.download",
})
PUBLIC_VIEWS = frozenset({"communities", "checks", "supplement", "calculation", "evidence"})


def public_origin():
    configured = current_app.config.get("PUBLIC_ORIGIN")
    path = current_app.config.get("PUBLIC_ORIGIN_FILE")
    if not configured and path:
        try:
            configured = Path(path).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return None  # Tunnel has not announced its hostname yet.
    if not configured:
        return None
    value = urlsplit(configured)
    if (value.scheme != "https" or not value.hostname or value.username or value.password
            or value.path not in {"", "/"} or value.query or value.fragment or value.port not in {None, 443}):
        raise ValueError("PUBLIC_ORIGIN must be an HTTPS origin without credentials or path")
    return "https://" + value.hostname.lower()


class SubmissionLimit:
    """Bound total CPU/disk work, without storing visitor addresses long term."""
    def __init__(self, per_client=6, total=12, window=60):
        self.events = deque()
        self.lock = Lock()
        self.per_client, self.total, self.window = per_client, total, window

    def accept(self, client):
        with self.lock:
            now = monotonic()
            while self.events and self.events[0][0] <= now - self.window:
                self.events.popleft()
            if len(self.events) >= self.total or sum(key == client for _, key in self.events) >= self.per_client:
                return False
            self.events.append((now, client))
            return True


def require_public_submission():
    origin = public_origin()
    if not origin or request.headers.get("Origin", "").rstrip("/") != origin or request.host_url.rstrip("/") != origin:
        abort(403, description="공개 사이트의 샘플 선택 화면에서 분석을 실행해 주세요.")
    # Only the loopback-bound cloudflared origin listener uses this policy.
    client = request.headers.get("CF-Connecting-IP", request.remote_addr or "unknown")[:64]
    if not current_app.extensions["public_submission_limit"].accept(client):
        abort(429, description="분석 요청이 많습니다. 잠시 후 다시 시도해 주세요.")


def configure_public_access(app):
    app.config.setdefault("PUBLIC_DEPLOYMENT", False)
    if not app.config["PUBLIC_DEPLOYMENT"]:
        return
    if not isinstance(app.secret_key, str) or len(app.secret_key) < 32:
        raise ValueError("Public deployment requires a persistent secret key of at least 32 characters")
    app.config.update(DEBUG=False, TESTING=False, SENSITIVITY_RESEARCH_TOOLS=False,
                      SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_NAME="securedroid_public")
    # Gunicorn binds ONLY to loopback. Cloudflare sets the external scheme.
    # Do not trust forwarded Host or IP for endpoint/host authorization.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_port=0, x_prefix=0)
    app.extensions["public_submission_limit"] = SubmissionLimit()

    @app.before_request
    def public_boundary():
        if request.endpoint not in PUBLIC_ENDPOINTS:
            abort(404)
        origin = public_origin()
        host = urlsplit(request.host_url).hostname
        if host not in {"127.0.0.1", "localhost", "::1"} and (not origin or host != urlsplit(origin).hostname):
            abort(400, description="등록되지 않은 접속 주소입니다.")
        if request.endpoint == "sensitivity.result" and request.args.get("view", "communities") not in PUBLIC_VIEWS:
            abort(404)
        if request.endpoint == "static":
            name = (request.view_args or {}).get("filename", "")
            if (Path(name).suffix.lower() not in {".css", ".js", ".svg", ".png", ".jpg", ".webp", ".ico", ".woff2"}
                    and name != "api-community-preview.json"):
                abort(404)
            if name.startswith("motion-debug"):
                abort(404)

    @app.after_request
    def public_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if response.status_code == 429:
            response.headers["Retry-After"] = "60"
        return response


def public_result(document):
    """Precision-preserving numerical export, never raw reviews/uploads/source archives."""
    group_fields = {"group_id", "community_id", "label", "kind", "active_count", "member_count",
                    "removed_apis", "removed_feature_indices", "active_internal_edges", "before", "after", "change", "status"}
    def groups(rows):
        return [{key: value for key, value in row.items() if key in group_fields} for row in rows]
    exported = {
        "export_scope": "public_analysis_values",
        "sample_row_index": document["sample_row_index"],
        "delta_convention": document.get("delta_convention"),
        "before": document.get("before"),
        "status": document.get("status"),
        "groups": groups(document.get("groups", [])),
        "community_analysis": {"groups": groups(document.get("community_analysis", {}).get("groups", []))},
    }
    # An S/A value without its recorded definition is ambiguous. Export only
    # public score metadata, never density parameters, source archives or reviews.
    if 'service_score' in document:
        fields = {'version', 'name', 'symbol', 'formula', 'delta_formula', 'weights',
                  'reference_version', 'asset_hash', 'definition_hash', 'threshold',
                  'empty_input_policy', 'ranking'}
        exported['service_score'] = {k: v for k, v in document['service_score'].items() if k in fields}
    if 'service_result_version' in document:
        exported['service_result_version'] = document['service_result_version']
    return exported
