"""Deterministic score accounting and investigation order, separate from risk."""

import math
from statistics import median


INTERPRETATION_VERSION = "evidence-triage-v1"
METRIC_LABELS = {"H": "활성 API의 커뮤니티 분포 엔트로피", "R": "활성 간선 중 커뮤니티 간 간선 비율",
                 "C": "활성 API의 고정 그래프 중심성 평균"}


def explain_analysis(result: dict, assets) -> dict:
    before = result["before"]
    rows = []
    if before:
        for metric, weight in zip(METRIC_LABELS, assets.weights):
            mean = getattr(assets.baseline, metric.lower() + "_mean")
            std = getattr(assets.baseline, metric.lower() + "_std")
            rows.append({"metric": metric, "label": METRIC_LABELS[metric], "value": before["metrics"][metric],
                         "reference_mean": mean, "reference_std": std, "z": before["z"][metric],
                         "weight": weight, "score_term": weight * before["z"][metric]})
        if not math.isclose(sum(row["score_term"] for row in rows), before["D"], rel_tol=1e-10, abs_tol=1e-12):
            raise ValueError("Score explanation does not sum to signed D")
    priority = []
    for group in result["groups"]:
        if group["status"] != "ok":
            group["interpretation"] = {"rank": None, "status": group["status"],
                                       "summary": "계산 가능한 제거 효과가 없어 조사 순위를 부여하지 않습니다."}
            continue
        delta = group["change"]["delta_signed"]
        direction = "낮아졌습니다" if delta > 0 else "높아졌습니다" if delta < 0 else "같습니다"
        dominant = max(group["change"]["metric_terms"], key=lambda key: abs(group["change"]["metric_terms"][key]))
        if all(value == 0 for value in group["change"]["metric_terms"].values()):
            dominant = None
        entry = {"group_id": group["group_id"], "label": group["label"], "magnitude": abs(delta),
                 "delta_signed": delta, "removed_count": len(group["removed_feature_indices"])}
        priority.append(entry)
        control = None
        if group["comparison"]["status"] == "ok":
            magnitudes = [abs(draw["delta_signed"]) for draw in group["comparison"]["draws"]]
            ties = sum(math.isclose(value, abs(delta), rel_tol=1e-10, abs_tol=1e-12) for value in magnitudes)
            lower = sum(value < abs(delta) and not math.isclose(value, abs(delta), rel_tol=1e-10, abs_tol=1e-12) for value in magnitudes)
            control = {"definition": "absolute_signed_change_not_delta_abs", "median": median(magnitudes),
                       "less_count": lower, "tie_count": ties, "greater_count": len(magnitudes) - lower - ties,
                       "midrank_fraction": (lower + .5 * ties) / len(magnitudes), "draw_count": len(magnitudes)}
        group["interpretation"] = {
            "status": "computed", "rank": None, "magnitude": abs(delta), "dominant_change_metric": dominant,
            "control_magnitude": control,
            "summary": f"활성 특징 {entry['removed_count']}개를 입력에서 제외하면 D가 {before['D']:+.8f}에서 "
                       f"{group['after']['D']:+.8f}로 {direction}. ΔD는 {delta:+.8f}입니다. "
                       "고정 자산에서의 입력 민감도이며 실제 APK 기능 제거의 효과는 아닙니다.",
        }
    priority.sort(key=lambda item: (-item["magnitude"], item["group_id"]))
    by_id = {group["group_id"]: group for group in result["groups"]}
    for entry in priority:
        entry["rank"] = 1 + sum(other["magnitude"] > entry["magnitude"] and not math.isclose(
            other["magnitude"], entry["magnitude"], rel_tol=1e-10, abs_tol=1e-12) for other in priority)
        by_id[entry["group_id"]]["interpretation"]["rank"] = entry["rank"]
    knowledge = result["knowledge"]
    provenance = assets.provenance
    positive = sorted((row for row in rows if row["score_term"] > 0), key=lambda row: -row["score_term"])
    negative = sorted((row for row in rows if row["score_term"] < 0), key=lambda row: row["score_term"])
    return {
        "version": INTERPRETATION_VERSION,
        "score_definition": "D = w_H*z_H + w_R*z_R + w_C*z_C; z_m = (m - reference_mean_m) / reference_std_m",
        "reference_year": provenance.get("config", {}).get("reference_year"),
        "reference_row_count": len(provenance["selected_row_indices"]["global_baseline"]) if "selected_row_indices" in provenance else None,
        "metric_rows": rows,
        "positive_score_drivers": [row["metric"] for row in positive],
        "negative_score_drivers": [row["metric"] for row in negative],
        "high_drift_assessment": "not_calibrated",
        "score_caveat": "양수 D는 기준 평균 대비 가중 합이 양수라는 뜻입니다. 높음/낮음 판정용 분포·임계값은 보정하지 않았습니다. 음수 항과 양수 항은 상쇄될 수 있으며 |D|도 보안 위험도나 다변량 거리가 아닙니다.",
        "priority_basis": "absolute_signed_change_within_computed_groups_not_security_risk",
        "priority_scope": ("catalog_groups_including_pending" if result["mode"] == "catalog_group_sensitivity"
                           else "candidate_preview" if result["mode"] == "unreviewed_group_sensitivity_preview"
                           else "locally_reviewed_groups_only"),
        "investigation_order": priority,
        "coverage": {key: knowledge[key] for key in ("schema_feature_count", "source_matched_schema_count", "active_feature_count", "explained_active_feature_count", "unreviewed_active_feature_count")},
        "limitations": ["조사 순서는 계산 가능한 지원 집합의 |ΔD|만 비교합니다. 전체 앱의 위험도·취약점 심각도 순위가 아닙니다.",
                        "같은 개수 제거 비교는 API 수만 맞춥니다. 구조·의미·실제 앱 유효성을 통제하지 않으며 상대 위치는 p-value가 아닙니다.",
                        "기능별 효과는 독립적인 제거 결과로 합산하지 않습니다. 미분류·미관측은 안전 판정이 아닙니다.",
                        "PPMI 간선은 학습 행의 API 공출현입니다. 실제 호출 순서·제어 흐름·데이터 흐름은 미확인입니다."],
    }
