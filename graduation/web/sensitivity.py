"""Bounded local CSV analysis, with independent evidence review management."""

from datetime import date
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from threading import RLock
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.exceptions import NotFound

from graduation.core.api_knowledge import load_catalog, read_feature_header
from graduation.core.paths import ARTIFACTS_DIR, KNOWLEDGE_DIR, OUTPUTS_DIR, TEST_CSV
from graduation.web.sample_selection import available_samples, sample_index, sample_page
from graduation.web.selection_summary import SelectionSummaryCache, file_revision


bp = Blueprint("sensitivity", __name__, url_prefix="/sensitivity")
RECORD_LIMITS = {"results": 16 * 1024 * 1024, "reviews": 5 * 1024 * 1024, "evidence": 5 * 1024 * 1024}


def register(app):
    from graduation.core.structure_deviation import VERSION
    from graduation.web.research_access import register_research_access
    register_research_access(app)
    app.config.setdefault("SENSITIVITY_ASSETS", ARTIFACTS_DIR / "reference_2014_2016_dev2017_v1" / "assets.json")
    app.config.setdefault("SENSITIVITY_CATALOG", KNOWLEDGE_DIR / "android_location_pilot.json")
    app.config.setdefault("SENSITIVITY_CSV", TEST_CSV)
    app.config.setdefault("SENSITIVITY_STORE", OUTPUTS_DIR / "web_analysis")
    app.config.setdefault("SENSITIVITY_SAMPLES", None)
    app.config.setdefault("SENSITIVITY_SECURITY_SNAPSHOT", ARTIFACTS_DIR / "official-security-2026-11-02-v3")
    app.config.setdefault("SENSITIVITY_MEANING", ARTIFACTS_DIR / "security-meaning-2026-11-02-v5" / "meaning.json")
    app.config.setdefault("SENSITIVITY_GRAPH_AUDIT", ARTIFACTS_DIR / "community-audit-v1/audit.json")
    app.config.setdefault("SENSITIVITY_RETRIEVAL_INDEX", ARTIFACTS_DIR / 'security-search-2026-11-04-v12/index.json')
    app.config.setdefault("SENSITIVITY_SCORE_VERSION", VERSION)
    if app.config["SENSITIVITY_SCORE_VERSION"] != VERSION:
        raise ValueError("New web analyses require structural-deviation-l1-v1; old records remain archived")
    app.secret_key = app.secret_key or secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    if app.config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = 22 * 1024 * 1024
    from graduation.web.analysis_requests import AnalysisCoordinator
    app.extensions["analysis_coordinator"] = AnalysisCoordinator()
    app.extensions["sensitivity_lock"] = RLock()
    app.extensions["selection_summary"] = SelectionSummaryCache()
    from graduation.web.result_display import api_interaction_data
    app.jinja_env.filters["api_interaction_data"] = api_interaction_data
    app.register_blueprint(bp)


def official_snapshot():
    path = current_app.config["SENSITIVITY_SECURITY_SNAPSHOT"]
    if path is None or not Path(path).exists():
        return None
    from graduation.core.official_security import load_snapshot
    # Read and verify local compiled data only. A corrupt snapshot must not silently disappear.
    return load_snapshot(path)


def meaning_snapshot(document=None):
    from graduation.core.security_meaning import load_bundle, validate_bundle
    # Preserve the recorded bundle; an explicitly configured newer interpretation may supplement it.
    configured = current_app.config["SENSITIVITY_MEANING"]
    current = load_bundle(configured) if configured is not None else None
    if document and "security_meaning" in document:
        recorded = validate_bundle(document["security_meaning"])
        if current and current.get('interpretation_engine') == 'community-functions-v1':
            return current
        return recorded
    return current


def evidence_document(document):
    bundle = meaning_snapshot(document)
    return {**document, "security_meaning": bundle} if bundle else document


def inputs():
    # Lazy imports preserve archive-only operation in a code-only checkout.
    try:
        from graduation.core.drift_assets import load_assets
        paths = [Path(current_app.config[key]) for key in ("SENSITIVITY_ASSETS", "SENSITIVITY_CATALOG")]
        stamp = tuple(file_revision(path) for path in paths)
        with current_app.extensions["sensitivity_lock"]:
            cached = current_app.extensions.get("sensitivity_inputs")
            if cached is None or cached[0] != stamp:
                cached = (stamp, load_assets(paths[0]), load_catalog(paths[1]))
                current_app.extensions["sensitivity_inputs"] = cached
        assets, catalog = cached[1:]
        _, features = read_feature_header(Path(current_app.config["SENSITIVITY_CSV"]))
        if tuple(features) != assets.features:
            raise ValueError("CSV schema differs from assets")
        return assets, catalog, features
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        current_app.logger.warning("Sensitivity inputs unavailable or incompatible", exc_info=True)
        abort(503, description="고정 자산·특징 CSV·계산 의존성이 없거나 버전이 맞지 않습니다.")


def store_root():
    root = Path(current_app.config["SENSITIVITY_STORE"]).resolve()
    if not root.is_relative_to(OUTPUTS_DIR.resolve()):
        raise ValueError("Analysis storage must be inside graduation/outputs")
    return root


def record_path(kind, record_id):
    if kind not in {"reviews", "results", "evidence"} or not isinstance(record_id, str) or not re.fullmatch(r"[0-9a-f]{64}", record_id):
        abort(404, description="분석 기록을 찾을 수 없습니다.")
    root = store_root()
    path = root / kind / (record_id + ".json")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Analysis record escapes storage directory")
    return path


def save_record(kind, document):
    from graduation.core.drift_assets import content_hash
    record_id = content_hash(document)
    path = record_path(kind, record_id)
    encoded = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if len(encoded.encode("utf-8")) > RECORD_LIMITS[kind]:
        raise ValueError("Analysis record exceeds size limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    with current_app.extensions["sensitivity_lock"]:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".pending-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            # Publish only a complete record, without replacing an existing result.
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.read_text(encoding="utf-8") != encoded:
                    # Content IDs canonicalize object-key order. Across process
                    # restarts the same result can serialize keys differently;
                    # retain the original bytes when its canonical ID matches.
                    # A corrupt/different record must still fail closed.
                    stored = json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(stored, dict) or content_hash(stored) != record_id:
                        raise ValueError("Conflicting analysis record")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    if kind == "results":
        from graduation.web.analysis_history import record_result
        record_result(store_root(), record_id)
    return record_id


def read_record(kind, record_id):
    from graduation.core.drift_assets import content_hash
    path = record_path(kind, record_id)
    try:
        if path.stat().st_size > RECORD_LIMITS[kind]:
            raise ValueError("Analysis record exceeds size limit")
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        abort(404, description="분석 기록을 찾을 수 없습니다.")
    if not isinstance(document, dict) or content_hash(document) != record_id:
        raise ValueError("Analysis record checksum mismatch")
    return document


def reviewed_record(record_id, features, catalog):
    from graduation.core.group_review import approved_group_ids
    review = read_record("reviews", record_id)
    approved_group_ids(review, features, catalog, require_approved=False)
    return review


def review_history(features, catalog):
    from graduation.core.group_review import approved_group_ids
    history = []
    paths = sorted((store_root() / "reviews").glob("*.json"), key=lambda item: (item.stat().st_mtime_ns, item.name), reverse=True)
    for path in paths:
        if not re.fullmatch(r"[0-9a-f]{64}", path.stem):
            continue
        try:
            record = read_record("reviews", path.stem)
        except ValueError:
            history.append({"id": path.stem, "record": None, "current": False, "status": "무결성 확인 실패"})
            continue
        try:
            approved_group_ids(record, features, catalog, require_approved=False)
            current, status = True, "현재 근거와 일치"
        except (ValueError, KeyError, TypeError):
            current, status = False, "이전 버전 또는 미완료 기록 · 현재 계산에 미적용"
        history.append({"id": path.stem, "record": record, "current": current, "status": status})
    return history


def latest_review(features, catalog):
    return next((item for item in review_history(features, catalog) if item["current"]), None)


@bp.before_request
def local_forms():
    if request.method == "POST":
        if not current_app.config["PUBLIC_DEPLOYMENT"] and (request.remote_addr not in {"127.0.0.1", "::1"}
                or urlsplit(request.host_url).hostname not in {"127.0.0.1", "localhost", "::1"}):
            abort(403, description="검토 저장과 계산은 로컬 시연 환경에서만 허용합니다.")
        supplied = request.form.get("csrf_token", "")
        expected = session.get("sensitivity_csrf")
        if not expected or not secrets.compare_digest(supplied, expected):
            abort(400, description="요청 확인 토큰이 만료되었습니다. 페이지를 새로고침하세요.")
        if current_app.config["PUBLIC_DEPLOYMENT"]:
            from graduation.web.public_access import require_public_submission
            require_public_submission()
    session.setdefault("sensitivity_csrf", secrets.token_urlsafe(32))


@bp.after_request
def private_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@bp.context_processor
def form_context():
    from graduation.web.sensitivity_presentation import official_document_url
    from graduation.web.result_display import display_score, community_title, community_summary, check_preview, api_rows, check_title, check_condition, check_question
    from graduation.web.result_evidence import review_label, reference_label, reference_citation, render_official_markdown
    return {"csrf_token": session.get("sensitivity_csrf", ""), "official_document_url": official_document_url,
            "display_score": display_score, "community_title": community_title,
            "community_summary": community_summary, "check_preview": check_preview, "api_rows": api_rows,
            "check_title": check_title, "check_condition": check_condition, "check_question": check_question, "review_label": review_label,
            "reference_label": reference_label, "reference_citation": reference_citation,
            "render_official_markdown": render_official_markdown}


@bp.errorhandler(ValueError)
def invalid_record(error):
    current_app.logger.warning("Invalid analysis input or local record", exc_info=True)
    return render_template("error.html", status=400, message="입력값 또는 저장 자료를 확인할 수 없습니다. 샘플을 다시 선택해 주세요."), 400


@bp.errorhandler(OSError)
def storage_error(error):
    current_app.logger.warning("Sensitivity storage error", exc_info=True)
    return render_template("error.html", status=503, message="로컬 분석 자료를 읽거나 결과를 저장할 수 없습니다. 서버 로그를 확인한 뒤 다시 시도해 주세요."), 503


def selection_summary(assets, catalog, features):
    """Keep only validated row/count summaries, never the large result documents."""
    root = store_root()
    cache = current_app.extensions["selection_summary"]
    revision = tuple(file_revision(current_app.config[key]) for key in
                     ("SENSITIVITY_ASSETS", "SENSITIVITY_CATALOG", "SENSITIVITY_CSV"))
    reviews = tuple(file_revision(path) for path in sorted((root / "reviews").glob("*.json")))
    reference = None
    from graduation.web.retrieval import required_retrieval_version
    retrieval_version = required_retrieval_version()

    def load_row(path):
        nonlocal reference
        if not re.fullmatch(r"[0-9a-f]{64}", path.stem):
            return None
        try:
            result = read_record("results", path.stem)
            from graduation.core.structure_deviation import VERSION
            if result.get('service_score', {}).get('version') != VERSION:
                return None  # Old URLs remain readable, but never mix into S history.
            if retrieval_version is not None and result.get('security_retrieval_version') != retrieval_version:
                return None
            if reference is None:
                reference = assets.to_dict()["asset_hash"]
            validate_result(result, assets, catalog, features, asset_hash=reference)
            symbol = result.get('service_score',{}).get('symbol','D')
            return {"id": path.stem, "row": result["sample_row_index"], "D": result["before"]["D"] if result["before"] else None,
                    "score_symbol": symbol, "score": result["before"][symbol] if result["before"] else None,
                    "percentile": result['before'].get('atypicality_percentile') if result['before'] else None,
                    "pending": any(group["effective_review_status"] == "pending_human_review" for group in result["groups"])}
        except (ValueError, KeyError, TypeError, NotFound):
            return None

    recent = cache.recent(root, (revision, reviews, str(retrieval_version), 'S-only-v1'), load_row)
    snapshot_path = current_app.config["SENSITIVITY_SECURITY_SNAPSHOT"]
    sources = tuple(file_revision(Path(snapshot_path) / name) if snapshot_path else None
                    for name in ("manifest.json", "catalog.json", "feature_matches.json"))
    coverage_revision = (revision, sources, file_revision(current_app.config["SENSITIVITY_MEANING"]),
                         file_revision(KNOWLEDGE_DIR / "community_api_notes.json"))

    def load_coverage():
        snapshot = official_snapshot()
        feature_set = set(features)
        documented = {api["raw_signature"] for api in catalog["api_evidence"] if api["raw_signature"] in feature_set}
        if snapshot:
            documented.update(signature for signature in snapshot["catalog"].get("android_methods", {}) if signature in feature_set)
        from graduation.web.analysis_workspace import load_notes
        documented.update(item["signature"] for item in load_notes()["methods"] if item["signature"] in feature_set)
        meaning = meaning_snapshot()
        if meaning:
            documented.update(signature for signature in meaning["api_documents"] if signature in feature_set)
        return {"total": len(features), "matched": len(documented),
                "communities": len(set(assets.partition.values()))}

    return recent, cache.documented(coverage_revision, load_coverage)


def warm_selection():
    """Prepare this process before accepting production traffic; no saved writes."""
    assets, catalog, features = inputs()
    available_samples()
    selection_summary(assets, catalog, features)


@bp.get("")
def home():
    assets, catalog, features = inputs()
    try:
        selection = sample_page(available_samples(), sample=request.args.get("sample"), page=request.args.get("page"))
    except ValueError as error:
        abort(400, description=str(error))
    recent, coverage = selection_summary(assets, catalog, features)
    from graduation.web.analysis_requests import new_submission
    return render_template("sensitivity_home.html", assets=assets, submission_token=new_submission(),
                           coverage=coverage,
                           recent=recent, selection=selection,
                           error=None)


@bp.route("/review", methods=["GET", "POST"])
def review():
    from graduation.core.group_review import approved_group_ids, make_review_draft
    from graduation.core.security_evidence import describe_api_evidence
    assets, catalog, features = inputs()
    history = review_history(features, catalog)
    latest = next((item for item in history if item["current"]), None)
    draft = latest["record"] if latest and request.method == "GET" else make_review_draft(features, catalog)
    error = None
    if request.method == "POST":
        if (request.form.get("catalog_hash") != draft["catalog_hash"]
                or request.form.get("feature_schema_hash") != draft["feature_schema_hash"]):
            abort(409, description="검토 중 근거 또는 특징 버전이 바뀌었습니다. 다시 확인하세요.")
        draft.update(reviewer=request.form.get("reviewer", "").strip(), reviewed_on=request.form.get("reviewed_on"),
                     human_review_attested=request.form.get("attested") == "yes")
        for section in ("evidence_decisions", "group_decisions"):
            for key in draft[section]:
                draft[section][key] = {"decision": request.form.get(f"{section}.{key}.decision", "pending"),
                                       "note": request.form.get(f"{section}.{key}.note", "").strip()}
        try:
            if len(draft["reviewer"]) > 80 or any(len(item["note"]) > 2000 for section in ("evidence_decisions", "group_decisions") for item in draft[section].values()):
                raise ValueError("검토자 이름은 80자, 검토 메모는 2,000자 이내로 입력하세요.")
            if date.fromisoformat(draft["reviewed_on"]) > date.today():
                raise ValueError("미래 날짜로 검토 완료를 기록할 수 없습니다.")
            approved_group_ids(draft, features, catalog, require_approved=False)
        except (ValueError, TypeError) as exc:
            error = str(exc)
        else:
            record_id = save_record("reviews", draft)
            return redirect(url_for("sensitivity.review", review=record_id), code=303)
    by_id = {item["id"]: item for item in catalog["api_evidence"]}
    analysis_record = checked_result(request.args["result"]) if request.args.get("result") else None
    return render_template("sensitivity_review.html", draft=draft, catalog=catalog, evidence=by_id,
                           assets=assets, history=history, analysis_record=analysis_record, official_snapshot=official_snapshot(),
                           security_evidence={key: describe_api_evidence(item, catalog) for key, item in by_id.items()},
                           bindings={item["evidence_id"]: item for item in draft["binding_reference"]["evidence"]},
                           today=date.today().isoformat(), review_min_date=max(item["checked_on"] for item in catalog["sources"].values()),
                           error=error), 400 if error else 200


@bp.post("/run")
def run():
    from graduation.core.drift_assets import content_hash
    from graduation.web.analysis_requests import AnalysisBusy, submission_id
    from graduation.web.analysis_service import calculate_sample
    from graduation.web.analysis_workspace import load_notes

    nonce = submission_id(request.form.get("submission_token"))
    assets, catalog, features = inputs()
    if request.form.get("review_id"):
        review = reviewed_record(request.form["review_id"], features, catalog)
    else:
        current_review = latest_review(features, catalog)
        review = current_review["record"] if current_review else None
    try:
        requested_index = request.form.get("sample_number", "").strip() or request.form.get("sample_index")
        index = sample_index(requested_index, available_samples())
    except ValueError as error:
        current_app.logger.warning("Rejected invalid analysis sample selection")
        abort(400, description=str(error))
    csv_path = Path(current_app.config["SENSITIVITY_CSV"])
    csv_stat = csv_path.stat()
    from graduation.core.structure_deviation import VERSION
    from graduation.web.retrieval import required_retrieval_version
    retrieval_version = required_retrieval_version()
    # A replay belongs to the same sample, input revision and review decisions.
    key = (nonce, index, content_hash(review), str(csv_path.resolve()), csv_stat.st_mtime_ns,
           csv_stat.st_size, assets.to_dict()["asset_hash"], content_hash(catalog),
           VERSION, content_hash(retrieval_version)) if nonce else None

    def calculate_and_save():
        current_app.logger.info("Analysis started: sample=%s", index)
        document = calculate_sample(
            csv_path=csv_path, index=index, features=features, assets=assets, catalog=catalog,
            review=review, snapshot=official_snapshot(), meaning=meaning_snapshot(),
            documentation=load_notes(), audit_path=current_app.config["SENSITIVITY_GRAPH_AUDIT"],
            score_version=VERSION)
        if current_app.config["PUBLIC_DEPLOYMENT"]:
            document["deployment_scope"] = "public_demo"
        if retrieval_version is not None:
            document['security_retrieval_version'] = retrieval_version
        return save_record("results", document)

    try:
        result_id, reused = current_app.extensions["analysis_coordinator"].execute(key, calculate_and_save)
    except AnalysisBusy:
        abort(409, description="분석이 이미 실행 중입니다. 진행 중인 요청이 끝난 뒤 다시 확인해 주세요.")
    except (ValueError, OSError):
        raise  # Existing safe input/storage handlers log the cause.
    except Exception:
        current_app.logger.exception("Analysis failed: sample=%s", index)
        abort(500)
    current_app.logger.info("Analysis %s: sample=%s result=%s", "submission replayed" if reused else "computed", index, result_id)
    response = redirect(url_for("sensitivity.result", result_id=result_id), code=303)
    response.headers["X-Analysis-Execution"] = "replayed-submission" if reused else "computed"
    return response


def validate_result(result, assets, catalog, features, *, asset_hash=None):
    from graduation.core.atypicality import VERSION as DENSITY, validate_atypicality
    from graduation.core.structure_deviation import validate_structure_score
    if result.get('service_score',{}).get('version')==DENSITY:
        from graduation.web.density import density_model
        validate_atypicality(result, assets, density_model(result['service_score']['model_hash']))
    else:
        validate_structure_score(result, assets)
    from graduation.core.analysis_explanation import INTERPRETATION_VERSION
    from graduation.core.api_knowledge import catalog_hash, schema_hash
    from graduation.core.drift_assets import content_hash
    from graduation.core.group_review import approved_group_ids
    if (result.get("mode") not in {"reviewed_group_sensitivity", "catalog_group_sensitivity"} or result.get("web_publication_ready") is not True
            or result.get("asset_hash") != (asset_hash if asset_hash is not None else assets.to_dict()["asset_hash"])
            or result.get("catalog_hash") != catalog_hash(catalog)
            or result.get("feature_schema_hash") != schema_hash(features)
            or result.get("analysis_explanation", {}).get("version") != INTERPRETATION_VERSION):
        raise ValueError("검토 기록·자산·결과의 버전이 맞지 않습니다. 새로 계산하세요.")
    approved = []
    if result.get("review_hash"):
        review = reviewed_record(result["review_hash"], features, catalog)
        if content_hash(result.get("review_record")) != result["review_hash"]:
            raise ValueError("Result review snapshot differs from stored review")
        approved = approved_group_ids(review, features, catalog, require_approved=False)
    elif (result.get("review_record") is not None or result.get("mode") != "catalog_group_sensitivity"
          or result.get("security_rule_approval") != "pending_human_review"):
        raise ValueError("Missing review must remain explicitly unreviewed")
    for group in result["groups"]:
        expected = "approved_in_local_record" if group["group_id"] in approved else "pending_human_review"
        if group.get("effective_review_status") != expected:
            raise ValueError("Group review state differs from its recorded decisions")
    if "community_analysis" in result:
        from graduation.core.community_sensitivity import VERSION
        communities = result["community_analysis"]
        if (communities.get("version") != VERSION or communities.get("before") != result["before"]
                or any(communities.get(key) != result[key] for key in ("asset_hash", "input_hash", "feature_schema_hash"))):
            raise ValueError("Community analysis differs from recorded input or fixed assets")
        for group in communities["groups"]:
            if (group["defined_feature_indices"] != [i for i in range(len(features)) if assets.partition[i] == group["community_id"]]
                    or any(assets.partition[api["feature_index"]] != group["community_id"]
                           or features[api["feature_index"]] != api["signature"] for api in group["removed_apis"])):
                raise ValueError("Community membership differs from fixed partition")


def checked_result(result_id, *, recorded=None):
    assets, catalog, features = inputs()
    # result() already read and checksum-verified this record to select the
    # current/archive view. Reuse that request-local object, retaining all
    # asset, score and membership validation below.
    result = read_record("results", result_id) if recorded is None else recorded
    try:
        validate_result(result, assets, catalog, features)
    except ValueError as exc:
        abort(409, description=str(exc))
    return result


@bp.get("/results/<result_id>")
def result(result_id):
    from graduation.web.analysis_workspace import build_workspace, community_graph, load_notes
    from graduation.core.structure_deviation import VERSION
    recorded = read_record('results', result_id)
    from graduation.web.retrieval import required_retrieval_version
    retrieval_version = required_retrieval_version()
    recommendation_archive = retrieval_version is not None and recorded.get('security_retrieval_version') != retrieval_version
    if recorded.get('service_score', {}).get('version') != VERSION or recommendation_archive:
        # Verify stored content hash in read_record, but do not reinterpret an
        # archived score using today's assets, density model, or recommendation UI.
        from graduation.web.analysis_requests import new_submission
        row = recorded.get('sample_row_index')
        can_reanalyze = type(row) is int and row in available_samples()
        return render_template('legacy_result.html', result=recorded,
                               can_reanalyze=can_reanalyze, submission_token=new_submission(),
                               recommendation_archive=recommendation_archive)
    document = checked_result(result_id, recorded=recorded)
    assets, catalog, _ = inputs()
    history = [] if current_app.config["PUBLIC_DEPLOYMENT"] else evidence_history(result_id)
    bundle = meaning_snapshot(document)
    workspace = build_workspace(document, assets, catalog, document.get("community_documentation") or load_notes(), bundle, history)
    tab = request.args.get("view", "communities")
    if tab == 'supplement' or request.args.get('function'):
        # Keep research function/D comparisons out of the service workflow.
        abort(404)
    if tab not in {"communities", "checks", "supplement", "calculation", "evidence", "provenance", "verification"}:
        abort(404)
    groups = workspace["groups"]
    selected = next((group for group in groups if str(group["community_id"]) == request.args.get("community")), None)
    if request.args.get("community") is not None and selected is None:
        abort(404, description="이 샘플에서 관측된 커뮤니티가 아닙니다.")
    selected = selected or workspace["default_community"]
    selected_card = workspace["cards"].get(selected["group_id"]) if selected else None
    if selected_card:
        from graduation.web.result_display import impact_context
        selected_card['impact'] = impact_context(selected, groups, workspace['delta_key'])
        from graduation.web.retrieval import apply_retrieval
        apply_retrieval(selected_card, selected, bundle)
    from graduation.web.result_evidence import evidence_view
    try:
        provenance = evidence_view(selected_card, request.args.get("reference"), request.args.get("api")) if tab == "provenance" else None
    except ValueError as exc:
        abort(404, description=str(exc))
    function = workspace["functions"].get(request.args.get("function"))
    checks = document.get("official_security", {}).get("recommendations", [])
    check = next((item for item in checks if item["test_id"] == request.args.get("check")), None)
    if ("function" in request.args and function is None) or ("check" in request.args and check is None):
        abort(404)
    check_scope = request.args.get("scope", "app")
    if check_scope not in {"app", "community"}:
        abort(404)
    if check and check_scope == "community":
        local = next((item for item in selected["check_candidates"] if item["test_id"] == check["test_id"]), None) if selected else None
        if local is None:
            abort(404, description="이 커뮤니티에 연결된 점검 후보가 아닙니다.")
        check = {**check, "matches": local["matches"], "match_label": local["match_label"]}
    if check and bundle:
        check = {**check, "related_records": {id: record or bundle["sources"].get(id)
                                              for id, record in check["related_records"].items()}}
    def workspace_url(view="communities", **kwargs):
        return url_for("sensitivity.result", result_id=result_id, view=view,
                       **({"community": selected["community_id"]} | kwargs if selected else kwargs))
    calculation = function or selected
    chart_data = {"groups": [calculation] if calculation and calculation.get("comparison", {}).get("status") == "ok" else []}
    template = "community_selection.html" if request.args.get('partial') == 'community' and tab == 'communities' else "sensitivity_result.html"
    return render_template(template, result=document, result_id=result_id, workspace=workspace,
                           tab=tab, selected=selected, selected_card=selected_card, provenance=provenance,
                           function=function, check=check, check_scope=check_scope, checks=checks, calculation=calculation, workspace_url=workspace_url,
                           graph=community_graph(document, selected, assets) if selected and tab == "communities" else None,
                           chart_data=chart_data, app_evidence_count=len(history))


@bp.get("/results/<result_id>/meaning.json")
def download_meaning(result_id):
    document = checked_result(result_id)
    bundle = meaning_snapshot(document)
    response = jsonify(result_id=result_id, interpretation=bundle,
                       scope="recorded_with_analysis" if bundle and document.get('security_meaning', {}).get('snapshot_hash')==bundle['snapshot_hash'] else "supplement_added_after_analysis",
                       status="available" if bundle else "snapshot_unavailable")
    response.headers["Content-Disposition"] = 'attachment; filename="security-meaning.json"'
    return response


@bp.get("/results/<result_id>/documentation.json")
def download_documentation(result_id):
    from graduation.web.analysis_workspace import load_notes
    from graduation.core.drift_assets import content_hash
    document = checked_result(result_id)
    notes = document.get("community_documentation") or load_notes()
    response = jsonify(result_id=result_id, documentation=notes, documentation_hash=content_hash(notes),
                       scope="recorded_with_analysis" if "community_documentation" in document else "supplement_added_after_analysis")
    response.headers["Content-Disposition"] = 'attachment; filename="community-documentation.json"'
    return response


def evidence_history(result_id):
    rows = []
    for path in sorted((store_root() / "evidence").glob("*.json")):
        if re.fullmatch(r"[0-9a-f]{64}", path.stem):
            record = read_record("evidence", path.stem)
            if record["result_id"] == result_id:
                rows.append({"id": path.stem, "record": record})
    return sorted(rows, key=lambda item: item["record"]["created_at"], reverse=True)


def blob_path(checksum):
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError("Invalid evidence checksum")
    path = store_root() / "evidence_blobs" / checksum
    if not path.resolve().is_relative_to(store_root()):
        raise ValueError("Evidence escapes storage")
    return path


def save_blob(checksum, raw):
    path = blob_path(checksum)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError("Conflicting evidence content")
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


@bp.route("/results/<result_id>/evidence", methods=["GET", "POST"])
def evidence(result_id):
    from graduation.core.app_evidence import MAX_ARTIFACT_BYTES, artifact_metadata, evidence_targets, make_evidence_record
    document = evidence_document(checked_result(result_id))
    error = None
    if request.method == "POST":
        try:
            upload = request.files.get("artifact")
            if not upload or not upload.filename:
                raise ValueError("실제 증거 파일을 선택하세요.")
            raw = upload.stream.read(MAX_ARTIFACT_BYTES + 1)
            metadata = artifact_metadata(upload.filename, request.form.get("kind"), raw)
            record = make_evidence_record(result_id, document, request.form, metadata)
            with current_app.extensions["sensitivity_lock"]:
                save_blob(metadata["sha256"], raw)
                save_record("evidence", record)
            return redirect(url_for("sensitivity.evidence", result_id=result_id), code=303)
        except ValueError as exc:
            error = str(exc)
    return render_template("app_evidence.html", result_id=result_id, result=document,
                           targets=evidence_targets(document), selected=request.values.get("target"),
                           history=evidence_history(result_id), error=error), 400 if error else 200


@bp.get("/results/<result_id>/evidence.json")
def download_evidence(result_id):
    checked_result(result_id)
    response = jsonify({"result_id": result_id, "records": evidence_history(result_id), "test_status": "not_run"})
    response.headers["Content-Disposition"] = f'attachment; filename="securedroid-evidence-{result_id[:12]}.json"'
    return response


@bp.get("/results/<result_id>/evidence/<evidence_id>/artifact")
def download_artifact(result_id, evidence_id):
    from graduation.core.app_evidence import MAX_ARTIFACT_BYTES
    from graduation.core.official_security import digest
    checked_result(result_id)
    record = read_record("evidence", evidence_id)
    if record["result_id"] != result_id:
        abort(404)
    path = blob_path(record["artifact"]["sha256"])
    with path.open("rb") as stream:
        raw = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(raw) != record["artifact"]["size_bytes"] or digest(raw) != record["artifact"]["sha256"]:
        raise ValueError("Evidence checksum mismatch")
    from io import BytesIO
    return send_file(BytesIO(raw), mimetype="application/octet-stream", as_attachment=True,
                     download_name=record["artifact"]["filename"])


@bp.get("/results/<result_id>.json")
def download(result_id):
    from graduation.core.structure_deviation import VERSION
    document = read_record('results', result_id)
    if document.get('service_score', {}).get('version') == VERSION:
        document = checked_result(result_id)
    if current_app.config["PUBLIC_DEPLOYMENT"]:
        from graduation.web.public_access import public_result
        document = public_result(document)
    response = jsonify(document)
    response.headers["Content-Disposition"] = f'attachment; filename="securedroid-sensitivity-{result_id[:12]}.json"'
    return response


@bp.get("/reviews/<review_id>.json")
def download_review(review_id):
    response = jsonify(read_record("reviews", review_id))
    response.headers["Content-Disposition"] = f'attachment; filename="securedroid-review-{review_id[:12]}.json"'
    return response
