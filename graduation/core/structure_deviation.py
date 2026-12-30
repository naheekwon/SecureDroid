"""Versioned magnitude of fixed H/R/C deviations; independent of security evidence.

The signed research scorer remains untouched. This module adds a new score to
newly computed records only, never migrates an existing result on read.
"""
import math

from graduation.core.drift_assets import content_hash

VERSION = "structural-deviation-l1-v1"
LEGACY = "signed-drift-v1"
METRICS = ("H", "R", "C")
REL_TOL = 1e-10
ABS_TOL = 1e-12


def score(z, weights=(.5, .3, .2)):
    if len(weights) != 3 or any(not math.isfinite(w) or w < 0 for w in weights) or sum(weights) <= 0:
        raise ValueError("Expected three finite nonnegative weights with a positive sum")
    if any(not math.isfinite(z[m]) for m in METRICS):
        raise ValueError("Nonfinite standardized metric")
    value = sum(w * abs(z[m]) for m, w in zip(METRICS, weights))
    if not math.isfinite(value):
        raise ValueError("Nonfinite structural deviation")
    return value


def definition(assets):
    return {
        "version": VERSION, "name": "구조 편차 점수", "symbol": "S",
        "formula": "S = sum(w_m * abs(z_m)); z_m = (m - reference_mean_m) / reference_std_m",
        "delta_formula": "delta_S = S_original - S_without_community",
        "weights": dict(zip(METRICS, assets.weights)),
        "weights_origin": "reused_research_weights_not_optimized_for_S",
        "asset_hash": assets.to_dict()["asset_hash"],
        "reference_version": assets.analysis_version,
        "empty_input_policy": "unsupported; all_features_removed_has_no_after_score",
        "ranking": "positive_delta_S_descending; negative_separate; tolerance_ties",
        "relative_tolerance": REL_TOL, "absolute_tolerance": ABS_TOL,
        "threshold": None,
        "scope": "three_standardized_metrics_not_full_structure_distance_or_security_probability",
    }


def _enrich_state(state, weights):
    if state is not None:
        state["S"] = score(state["z"], weights)
        state["S_terms"] = {m: w * abs(state["z"][m]) for m, w in zip(METRICS, weights)}


def add_scores(analysis, weights):
    """Add S, delta_S and per-metric terms in place, preserving signed D results."""
    _enrich_state(analysis.get("before"), weights)
    for group in analysis.get("groups", []):
        _enrich_state(group.get("after"), weights)
        if group.get("change") is not None:
            before, after = analysis["before"], group["after"]
            group["change"]["delta_S"] = before["S"] - after["S"]
            group["change"]["S_metric_terms"] = {
                m: before["S_terms"][m] - after["S_terms"][m] for m in METRICS}


def rank_communities(groups):
    """Separate signs; retain old rank fields solely as research metadata."""
    buckets = {key: [] for key in ('positive', 'negative', 'zero', 'uncomputed')}
    for group in groups:
        d = group['change']['delta_S'] if group.get('change') else None
        direction = ('uncomputed' if d is None else 'zero' if abs(d) <= ABS_TOL
                     else 'positive' if d > 0 else 'negative')
        buckets[direction].append(group)
        group['service_direction'] = direction
    ordered = []
    for direction, members in buckets.items():
        members.sort(key=lambda g: (-abs(g['change']['delta_S']) if g.get('change') else 0, g['community_id']))
        tiers = []
        for group in members:
            magnitude = abs(group['change']['delta_S']) if group.get('change') else None
            if tiers and magnitude is not None and math.isclose(magnitude, tiers[-1][0], rel_tol=REL_TOL, abs_tol=ABS_TOL):
                tiers[-1][1].append(group)
            else:
                tiers.append((magnitude, [group]))
        position = 1
        for magnitude, tier in tiers:
            for group in tier:
                group['service_rank'] = position if direction in {'positive', 'negative'} else None
                group['service_tie_count'] = len(tier)
            position += len(tier)
        ordered.extend(members)
    groups[:] = ordered


def attach_structure_score(result, assets):
    if "service_score" in result:
        raise ValueError("Do not migrate or overwrite an already versioned result")
    spec = definition(assets)
    result["service_score"] = {**spec, "definition_hash": content_hash(spec)}
    result["service_result_version"] = "structural-analysis-result-v1"
    add_scores(result, assets.weights)
    communities = result.get("community_analysis")
    if communities is not None:
        add_scores(communities, assets.weights)
        communities["service_ranking_basis"] = spec["ranking"]
        rank_communities(communities['groups'])
    # Auxiliary manual function experiments remain explicitly signed-D research
    # comparisons; do not relabel their controls as delta_S.
    return result


def validate_structure_score(result, assets):
    """Reject unknown or mixed score versions; a legacy record has no S fields."""
    spec = result.get("service_score")
    if spec is None:
        if result.get("before") and "S" in result["before"]:
            raise ValueError("Structural score is missing its version")
        return
    expected = definition(assets)
    if spec != {**expected, "definition_hash": content_hash(expected)}:
        raise ValueError("Unknown or inconsistent structural score definition")
    if result.get("service_result_version") != "structural-analysis-result-v1":
        raise ValueError("Invalid structural result version")
    for analysis in (result, result.get("community_analysis", {})):
        states = [analysis.get("before")] + [g.get("after") for g in analysis.get("groups", [])]
        for state in filter(None, states):
            terms = {m: w * abs(state["z"][m]) for m, w in zip(METRICS, assets.weights)}
            if state.get("S") != score(state["z"], assets.weights) or state.get("S_terms") != terms:
                raise ValueError("Structural score differs from stored standardized metrics")
        for group in analysis.get("groups", []):
            if group.get("change") is not None:
                before, after = analysis["before"], group["after"]
                if (group["change"].get("delta_S") != before["S"] - after["S"] or
                        group["change"].get("S_metric_terms") != {m: before["S_terms"][m] - after["S_terms"][m] for m in METRICS}):
                    raise ValueError("Structural removal result is inconsistent")
