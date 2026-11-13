"""One Flask application for SecureDroid pages, static assets and local analysis."""

import json
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, url_for

from graduation.core.paths import HISTORICAL_REPORTS


def _public_report(report: dict) -> dict:
    keys = ("sample_id", "year", "prediction_label", "malicious_probability",
            "adjusted_threshold", "decision", "D", "H", "R", "C", "z_metrics")
    public = {key: report.get(key) for key in keys}
    public["communities"] = [
        {key: community.get(key) for key in (
            "community_id", "semantic_label", "num_active_apis", "phi_k",
            "normalized_contribution", "active_api_names", "H_k", "R_k", "C_k",
        )}
        for community in report.get("top_communities", [])
    ]
    return public


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(REPORTS_PATH=HISTORICAL_REPORTS, MAX_CONTENT_LENGTH=1024 * 1024)
    # Server-side settings only; explicit factory config takes precedence.
    app.config.from_prefixed_env(prefix="SECUREDROID")
    if config:
        app.config.update(config)
    from graduation.web.public_access import configure_public_access
    configure_public_access(app)
    from graduation.web.sensitivity import register
    register(app)
    reports = {}
    source = Path(app.config["REPORTS_PATH"])
    if source.is_file():
        with source.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    report = _public_report(json.loads(line))
                    reports[int(report["sample_id"])] = report

    @app.context_processor
    def template_assets():
        def asset_url(filename):
            try:
                version = (Path(app.static_folder) / filename).stat().st_mtime_ns
            except FileNotFoundError:
                if filename != "api-community-preview.json":
                    raise
                # The code-only repository excludes this local research export.
                return url_for("static", filename=filename)
            return url_for("static", filename=filename, v=version)
        return {"asset_url": asset_url}

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/analyze")
    def analyze():
        # Old archive IDs are not CSV row indices; never carry them into new analysis.
        return redirect(url_for("sensitivity.home"))

    @app.get("/reports/<int:sample_id>.json")
    def download_report(sample_id: int):
        if sample_id not in reports:
            abort(404, description="This sample is not in the research archive.")
        response = jsonify({
            "mode": "archived_research_result",
            "recomputed": False,
            "source": "xai_outputs_rho/xai_sample_reports.jsonl",
            "limitations": [
                "Only the saved top communities and truncated API lists are available.",
                "Drift and community values are not security risk scores.",
                "The k-NN score is a stored neighbor-vote score, not a calibrated probability.",
            ],
            "report": reports[sample_id],
        })
        response.headers["Content-Disposition"] = f'attachment; filename="securedroid-sample-{sample_id:05d}.json"'
        return response

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(403)
    @app.errorhandler(409)
    @app.errorhandler(503)
    @app.errorhandler(413)
    @app.errorhandler(429)
    def invalid_request(error):
        return render_template("error.html", status=error.code, message=error.description), error.code

    @app.errorhandler(500)
    def server_error(error):
        return render_template("error.html", status=500,
                               message="분석 요청을 처리하지 못했습니다. 서버 로그를 확인한 뒤 다시 시도해 주세요."), 500

    return app
