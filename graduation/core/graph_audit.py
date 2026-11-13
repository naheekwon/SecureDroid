"""Explain isolation using the existing filter, without changing any saved graph."""

from collections import Counter

import numpy as np

from graduation.core.community_sensitivity import graph_summary


def audit_filtering(values, assets):
    config = assets.provenance["config"]
    binary = (np.asarray(values) > 0).astype(np.float32)
    if binary.ndim != 2 or binary.shape[1] != len(assets.features) or not len(binary):
        raise ValueError("Audit input must contain graph-training rows in feature order")
    counts = binary.sum(axis=0)
    cooc = binary.T @ binary
    np.fill_diagonal(cooc, 0)
    denominator = np.outer(counts, counts)
    with np.errstate(divide="ignore", invalid="ignore"):
        pmi = np.log((cooc * len(binary)) / np.maximum(denominator, 1.0))
    keep = (pmi > config["min_ppmi"]) & (cooc > 0) & np.isfinite(pmi)
    left, right = np.where(np.triu(keep, k=1))
    weights = pmi[left, right]
    cap = config["max_edges"]
    if cap and len(weights) > cap:
        selected = np.argpartition(weights, -cap)[-cap:]
    else:
        selected = np.arange(len(weights))
    rebuilt = {(int(left[i]), int(right[i])): float(weights[i]) for i in selected}
    saved = {(min(a, b), max(a, b)): data["weight"] for a, b, data in assets.graph.edges(data=True)}
    if rebuilt != saved:
        raise ValueError("Reproduced filter differs from stored graph; do not attribute isolation causes")
    positive_neighbors = (cooc > 0).sum(axis=1)
    threshold_neighbors = keep.sum(axis=1)
    reasons = Counter()
    rows = []
    for index, signature in enumerate(assets.features):
        degree = assets.graph.degree[index]
        reason = ("retained_edges" if degree else "absent_in_graph_rows" if counts[index] == 0
                  else "no_cooccurring_other_api" if positive_neighbors[index] == 0
                  else "no_pair_above_threshold" if threshold_neighbors[index] == 0
                  else "all_eligible_edges_removed_by_global_cap")
        reasons[reason] += 1
        rows.append({"feature_index": index, "signature": signature, "graph_row_occurrences": int(counts[index]),
                     "cooccurring_neighbor_count": int(positive_neighbors[index]),
                     "threshold_neighbor_count": int(threshold_neighbors[index]), "retained_degree": degree,
                     "isolation_reason": reason})
    return {"graph": graph_summary(assets), "graph_row_count": len(binary),
            "threshold": config["min_ppmi"], "max_edges": cap, "strict_threshold": True,
            "eligible_pair_count": len(weights), "retained_min_weight": min(rebuilt.values(), default=None),
            "stored_graph_exactly_reproduced": True, "reason_counts": dict(reasons), "features": rows}
