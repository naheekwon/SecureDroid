"""Input-feature removal sensitivity, not malware or vulnerability attribution."""

from dataclasses import dataclass
import math
import random

import numpy as np

from auto_xai_layer import compute_sample_metrics, signed_drift_score
from graduation.core.api_knowledge import schema_hash
from graduation.core.drift_assets import FixedDriftAssets, content_hash, finite_number


METRICS = ("H", "R", "C")


@dataclass(frozen=True)
class FeatureGroup:
    """Caller-defined calculation set; this type conveys no security approval."""

    id: str
    feature_indices: tuple[int, ...]


def _evaluate(active: set[int], assets: FixedDriftAssets) -> dict:
    metrics = compute_sample_metrics(sorted(active), assets.graph, assets.partition, assets.degree_centrality)
    score, z = signed_drift_score(metrics, assets.baseline, assets.weights)
    if not all(math.isfinite(v) for v in [score, *metrics.values(), *z.values()]):
        raise ValueError("Non-finite score; check baseline scale and input")
    active_edges = assets.graph.subgraph(active).number_of_edges()
    return {"metrics": metrics, "z": z, "D": score, "active_feature_count": len(active),
            "active_edge_count": active_edges,
            "warnings": ["no_active_edges_R_is_zero"] if not active_edges else []}


def _compare(before: dict, after: dict, assets: FixedDriftAssets) -> dict:
    delta = {metric: before["metrics"][metric] - after["metrics"][metric] for metric in METRICS}
    terms = {metric: weight * delta[metric] / getattr(assets.baseline, metric.lower() + "_std")
             for metric, weight in zip(METRICS, assets.weights)}
    signed = before["D"] - after["D"]
    absolute = abs(before["D"]) - abs(after["D"])
    if not all(math.isfinite(value) for value in [signed, absolute, *delta.values(), *terms.values()]):
        raise ValueError("Non-finite sensitivity; check baseline scale")
    return {"delta_signed": signed, "delta_abs": absolute,
            "delta_metrics": delta, "metric_terms": terms}


def _summary(values: list[float], observed: float) -> dict:
    lower = sum(value < observed and not math.isclose(value, observed, rel_tol=1e-10, abs_tol=1e-12) for value in values)
    ties = sum(math.isclose(value, observed, rel_tol=1e-10, abs_tol=1e-12) for value in values)
    return {"median": float(np.median(values)), "p05": float(np.quantile(values, .05)),
            "p95": float(np.quantile(values, .95)), "min": min(values), "max": max(values),
            "zero_variance": min(values) == max(values),
            "less_count": lower, "tie_count": ties, "greater_count": len(values) - lower - ties,
            "midrank_fraction": (lower + .5 * ties) / len(values)}


def analyze_groups(values: list[float], feature_names: list[str], assets: FixedDriftAssets,
                   groups: list[FeatureGroup], *, repetitions: int = 100, seed: int = 42) -> dict:
    """Score each set independently; hold graph, partition, centrality and baseline fixed."""
    if tuple(feature_names) != assets.features or len(values) != len(assets.features):
        raise ValueError("Input must match the complete asset feature schema and order")
    if any(not finite_number(value) or value < 0 for value in values):
        raise ValueError("Features must be finite nonnegative numbers")
    if type(repetitions) is not int or not 0 <= repetitions <= 10000:
        raise ValueError("Repetitions must be an integer between 0 and 10000")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Seed must be an unsigned 32-bit integer")
    sets = {}
    for group in groups:
        if not isinstance(group.id, str) or not group.id.strip() or group.id in sets:
            raise ValueError("Group IDs must be nonempty and unique")
        if not group.feature_indices or any(type(i) is not int or not 0 <= i < len(values) for i in group.feature_indices):
            raise ValueError("Groups need valid feature indices within the asset schema")
        sets[group.id] = set(group.feature_indices)
    active = {i for i, value in enumerate(values) if value > 0}
    document = assets.to_dict()
    result = {
        "schema_version": 1, "analysis_version": assets.analysis_version,
        "asset_hash": document["asset_hash"], "feature_schema_hash": schema_hash(feature_names),
        "input_hash": content_hash([float(value) for value in values]),
        "source_kind": assets.source_kind, "mode": "feature_set_sensitivity_only",
        "security_rule_approval": "not_asserted_by_calculation_core",
        "delta_convention": "before_minus_after", "seed": seed, "repetitions": repetitions,
        "group_definition_hash": content_hash({key: sorted(indices) for key, indices in sets.items()}),
        "warnings": ["input_removal_is_not_an_app_intervention", "effects_are_not_additive",
                     "control_rank_is_not_a_p_value_or_risk_score"],
        "before": None, "groups": [],
    }
    if any(getattr(assets.baseline, metric.lower() + "_std") <= 1e-8 for metric in METRICS):
        result["warnings"].append("near_zero_reference_std")
    if not active:
        return {**result, "status": "unsupported_empty_input"}
    before = _evaluate(active, assets)
    result.update(status="ok", before=before)
    for group in groups:
        removed = active & sets[group.id]
        row = {
            "group_id": group.id, "defined_feature_indices": sorted(sets[group.id]),
            "removed_feature_indices": sorted(removed),
            "removed_apis": [{"feature_index": i, "signature": assets.features[i],
                              "community_id": assets.partition[i]} for i in sorted(removed)],
            "community_ids": sorted({assets.partition[i] for i in removed}),
            "overlap_with": {key: sorted(removed & indices) for key, indices in sets.items()
                             if key != group.id and removed & indices},
            "after": None, "change": None, "comparison": {"status": "not_applicable"},
        }
        result["groups"].append(row)
        if not removed:
            row["status"] = "not_observed_in_input_features"
            continue
        remainder = active - removed
        if not remainder:
            row["status"] = "all_features_removed"
            continue
        after = _evaluate(remainder, assets)
        change = _compare(before, after, assets)
        row.update(status="ok", after=after, change=change)
        if repetitions == 0:
            row["comparison"] = {"status": "disabled"}
            continue
        if len(remainder) < len(removed):
            row["comparison"] = {"status": "insufficient_other_active_features",
                                 "pool_size": len(remainder), "required_size": len(removed)}
            continue
        # Independent group streams keep controls unchanged when group ordering changes.
        # Keep the derived seed exactly representable in browser JSON numbers.
        control_seed = int(content_hash([seed, group.id, document["asset_hash"]])[:13], 16)
        rng = random.Random(control_seed)
        pool = sorted(remainder)
        draws = []
        unique = set()
        for _ in range(repetitions):
            chosen = tuple(sorted(rng.sample(pool, len(removed))))
            unique.add(chosen)
            difference = _compare(before, _evaluate(active - set(chosen), assets), assets)
            draws.append({"removed_feature_indices": list(chosen),
                          "delta_signed": difference["delta_signed"], "delta_abs": difference["delta_abs"]})
        row["comparison"] = {
            "status": "ok", "pool": "other_active_features", "pool_size": len(pool),
            "removed_count": len(removed), "seed": control_seed,
            "repetitions": repetitions, "unique_set_count": len(unique),
            "possible_set_count": math.comb(len(pool), len(removed)),
            "sampling": "without_replacement_within_draw_with_replacement_across_draws",
            "controls_only": "removed_active_feature_count",
            "draws": draws,
            "delta_signed": _summary([draw["delta_signed"] for draw in draws], change["delta_signed"]),
            "delta_abs": _summary([draw["delta_abs"] for draw in draws], change["delta_abs"]),
        }
    return result
