"""Analyst-supplied artifacts are evidence candidates, not automatic test findings."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from graduation.core.official_security import digest


MAX_ARTIFACT_BYTES = 20 * 1024 * 1024
MAX_TEXT_BYTES = 1024 * 1024
EXTENSIONS = {"source": {".java", ".kt", ".smali", ".txt"}, "manifest": {".xml"},
              "runtime": {".log", ".txt", ".json"}, "apk": {".apk"}}


def evidence_targets(result):
    targets = {"function:" + group["group_id"]: group["label"] for group in result["groups"]}
    targets.update({"function:" + group["group_id"]: group["label"] for group in result.get("documented_functions", {}).get("groups", [])})
    targets.update({item["test_id"]: item["title"] for item in result.get("official_security", {}).get("recommendations", [])})
    targets.update({"community:" + str(group["community_id"]): "C" + str(group["community_id"]) + " / active APIs"
                    for group in result.get("community_analysis", {}).get("groups", [])})
    from graduation.core.security_meaning import meaning_targets
    targets.update(meaning_targets(result, result.get("security_meaning")))
    return targets


def artifact_metadata(filename, kind, raw):
    filename = PurePosixPath(filename.replace("\\", "/")).name
    if kind not in EXTENSIONS or PurePosixPath(filename).suffix.lower() not in EXTENSIONS[kind]:
        raise ValueError("자료 종류와 파일 확장자가 맞지 않습니다.")
    if not raw or len(raw) > MAX_ARTIFACT_BYTES or len(filename) > 200 or any(ord(c) < 32 for c in filename):
        raise ValueError("파일명 또는 파일 크기가 허용 범위를 벗어났습니다.")
    preview = None
    if kind == "apk":
        try:
            with ZipFile(BytesIO(raw)) as archive:
                if "AndroidManifest.xml" not in archive.namelist():
                    raise ValueError("APK 컨테이너에 AndroidManifest.xml 항목이 없습니다.")
        except BadZipFile as exc:
            raise ValueError("APK ZIP 컨테이너를 읽을 수 없습니다.") from exc
        # No extraction, invocation, installation or claim of valid signing/identity.
        validation = "zip_manifest_entry_only_not_APK_semantic_validation"
    else:
        if len(raw) > MAX_TEXT_BYTES:
            raise ValueError("텍스트 증거는 1 MiB 이하여야 합니다.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("텍스트 증거는 UTF-8이어야 합니다. 바이너리 Manifest는 지원하지 않습니다.") from exc
        if "\x00" in text:
            raise ValueError("바이너리 자료는 텍스트 증거로 등록할 수 없습니다.")
        preview = text[:12000]
        validation = "utf8_only_not_semantic_validation"
    return {"filename": filename, "kind": kind, "sha256": digest(raw), "size_bytes": len(raw),
            "validation": validation, "text_preview": preview,
            "preview_truncated": kind != "apk" and len(text) > 12000}


def make_evidence_record(result_id, result, form, artifact):
    fields = {}
    for key, limit in (("target", 150), ("analyst", 80), ("app_build", 200), ("locator", 500), ("observation", 4000)):
        value = form.get(key, "").strip()
        if not value or len(value) > limit:
            raise ValueError("대상·기록자·앱/빌드·자료 위치·관찰 내용을 제한 길이 안에서 입력하세요.")
        fields[key] = value
    if fields["target"] not in evidence_targets(result):
        raise ValueError("이 분석에 포함되지 않은 점검 대상입니다.")
    if form.get("authorized") != "yes":
        raise ValueError("분석 권한이 있는 자료인지 확인해야 합니다.")
    condition = form.get("condition", "not_verified")
    if condition not in {"not_verified", "analyst_reported_supported", "analyst_reported_not_supported"}:
        raise ValueError("지원하지 않는 적용 조건 상태입니다.")
    same_app = form.get("same_app") == "yes"
    if condition != "not_verified" and (not same_app or artifact["kind"] == "apk"):
        raise ValueError("조건 판단은 동일 앱임을 확인한 코드·Manifest·실행 자료와 관찰 기록이 필요합니다. APK 첨부만으로 판단할 수 없습니다.")
    return {"schema_version": 1, "result_id": result_id, "input_hash": result["input_hash"],
            "meaning_snapshot_hash": (result.get("security_meaning") or {}).get("snapshot_hash"),
            "asset_hash": result["asset_hash"], "snapshot_id": result.get("official_security", {}).get("snapshot_id"),
            **fields, "artifact": artifact, "origin": "analyst_supplied_artifact",
            "created_at": datetime.now(timezone.utc).isoformat(), "application_conditions": condition,
            "app_link": "analyst_attested_same_app_not_automatically_verified" if same_app else "unverified",
            "test_status": "not_run", "security_findings": [], "authorized_attested": True}
