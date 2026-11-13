#!/usr/bin/env python3
"""Auto-XAI post-processing layer for the k-NN + SNA malware detector.

This script keeps the detector side conventional and adds deterministic
explanation artifacts on top of train-only PPMI/Louvain structure:

    APK features -> k-NN probability -> SNA drift score -> adaptive threshold
          -> semantic community attribution -> JSONL/HTML/charts

The implementation is intentionally rule/template based so the generated
explanations are reproducible for paper experiments.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from sklearn.metrics import f1_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import normalize

try:
    import community as community_louvain
except Exception:  # pragma: no cover - optional import fallback
    community_louvain = None


METRIC_MEANING_KO = {
    "H": "앱의 API 사용이 여러 기능 커뮤니티에 넓게 분산되어 있음을 의미합니다",
    "R": "서로 다른 기능 커뮤니티 간의 비정상적인 연결이 증가했음을 의미합니다",
    "C": "중심성이 높은 핵심 API 사용이 증가했음을 의미합니다",
}


@dataclass(frozen=True)
class DriftBaseline:
    h_mean: float
    h_std: float
    r_mean: float
    r_std: float
    c_mean: float
    c_std: float


@dataclass(frozen=True)
class CommunityDriftBaseline:
    stats: dict[int, dict[str, float]]
    default_std: float = 1e-9


DEFAULT_K_CANDIDATES = [21, 41, 61, 81, 101, 151]
DEFAULT_WEIGHT_CANDIDATES = ["uniform", "distance"]
DEFAULT_META_COLUMNS = {"apkname", "apk_id", "package", "appid", "year", "label"}


@dataclass(frozen=True)
class DetectorBundle:
    clf: KNeighborsClassifier
    selected_k: int
    selected_weights: str
    tau0_dev: float
    dev_f1: float
    train_rows: int
    dev_rows: int


def parse_int_list(value: str) -> list[int]:
    return [int(part.strip()) for part in value.split(",") if part.strip()]


def parse_float_triplet(value: str) -> tuple[float, float, float]:
    parts = [float(part.strip()) for part in value.split(",") if part.strip()]
    if len(parts) != 3:
        raise ValueError("Expected three comma-separated weights, e.g. '0.5,0.3,0.2'.")
    return float(parts[0]), float(parts[1]), float(parts[2])


def select_feature_columns(df: pd.DataFrame) -> list[str]:
    if "year" not in df.columns or "label" not in df.columns:
        raise ValueError("Input CSV must contain 'year' and 'label' columns.")
    feature_cols = [c for c in df.columns if c.lower() not in DEFAULT_META_COLUMNS]
    if not feature_cols:
        raise ValueError("No feature columns detected after excluding metadata columns.")
    return feature_cols


def choose_tau0_from_probs(y_dev: np.ndarray, p_dev: np.ndarray) -> tuple[float, float]:
    thresholds = np.linspace(0.05, 0.95, 181)
    f1s = [f1_score(y_dev, (p_dev >= t).astype(int), zero_division=0) for t in thresholds]
    best_idx = int(np.argmax(f1s))
    return float(thresholds[best_idx]), float(f1s[best_idx])


def fit_baseline_compatible_knn(
    train_df: pd.DataFrame,
    feature_cols: list[str],
    args: argparse.Namespace,
) -> DetectorBundle:
    train_years = parse_int_list(args.train_years)
    dev_year = int(args.dev_year)
    fit_df = train_df[train_df["year"].isin(train_years)].copy()
    dev_df = train_df[train_df["year"] == dev_year].copy()

    if args.exclude_dev_from_fit:
        fit_df = fit_df[fit_df["year"] != dev_year].copy()

    if fit_df.empty:
        raise ValueError("Detector training split is empty. Check --train-years and --exclude-dev-from-fit.")
    if dev_df.empty:
        raise ValueError("Dev split is empty. Check --dev-year.")

    X_fit = normalize(fit_df[feature_cols].astype(float).to_numpy(), norm="l1", axis=1)
    y_fit = fit_df["label"].astype(int).to_numpy()
    X_dev = normalize(dev_df[feature_cols].astype(float).to_numpy(), norm="l1", axis=1)
    y_dev = dev_df["label"].astype(int).to_numpy()

    candidates = parse_int_list(args.k_candidates) if args.knn_mode == "auto" else [int(args.k)]
    weight_candidates = args.weight_candidates.split(",") if args.knn_mode == "auto" else [args.weights]
    candidates = [k for k in candidates if 1 <= k <= len(fit_df)]
    if not candidates:
        raise ValueError("No valid k candidates remain after checking training split size.")

    best: tuple[float, int, str, float, KNeighborsClassifier] | None = None
    for k in candidates:
        for weights in weight_candidates:
            weights = weights.strip()
            clf = KNeighborsClassifier(
                n_neighbors=k,
                weights=weights,
                metric=args.metric,
                algorithm=args.algorithm,
                n_jobs=1,
            )
            clf.fit(X_fit, y_fit)
            p_dev = clf.predict_proba(X_dev)[:, 1]
            tau0, dev_f1 = choose_tau0_from_probs(y_dev, p_dev)
            if best is None or dev_f1 > best[0]:
                best = (dev_f1, k, weights, tau0, clf)

    assert best is not None
    dev_f1, selected_k, selected_weights, tau0_dev, clf = best
    return DetectorBundle(
        clf=clf,
        selected_k=selected_k,
        selected_weights=selected_weights,
        tau0_dev=tau0_dev,
        dev_f1=dev_f1,
        train_rows=len(fit_df),
        dev_rows=len(dev_df),
    )


def sanitize_api_name(api_name: str) -> str:
    return (
        api_name.replace("/", ".")
        .replace("Landroid.", "android.")
        .replace("Ljava.", "java.")
        .replace("Ljavax.", "javax.")
        .strip(";")
    )


def extract_api_family(api_name: str) -> str:
    """Return a reproducible namespace/family descriptor for an Android API."""

    pretty = sanitize_api_name(api_name)
    if ";." in pretty:
        owner = pretty.split(";.", 1)[0]
    else:
        owner = pretty.split(":", 1)[0]

    owner = owner.strip("L;.")
    parts = [p for p in owner.split(".") if p]
    if len(parts) >= 3:
        return ".".join(parts[:3])
    if len(parts) >= 2:
        return ".".join(parts[:2])
    return owner or "Unknown"


def extract_api_method(api_name: str) -> str:
    pretty = sanitize_api_name(api_name)
    if ";." in pretty:
        return pretty.split(";.", 1)[1].split(":", 1)[0]
    return pretty.rsplit(".", 1)[-1].split(":", 1)[0]


def extract_profile_tokens(api_name: str) -> list[str]:
    pretty = sanitize_api_name(api_name)
    method = extract_api_method(api_name)
    family = extract_api_family(api_name)
    raw_tokens = re.split(r"[^A-Za-z0-9]+", f"{family} {method}")
    stop = {
        "Landroid",
        "android",
        "java",
        "javax",
        "lang",
        "util",
        "os",
        "content",
        "app",
        "view",
        "get",
        "set",
        "is",
        "to",
        "of",
        "String",
        "Object",
        "void",
    }
    tokens = []
    for token in raw_tokens:
        if len(token) < 3 or token in stop:
            continue
        tokens.append(token)
    return tokens


def build_community_profile_label(
    family_counter: Counter[str],
    method_counter: Counter[str],
    token_counter: Counter[str],
) -> str:
    top_family = family_counter.most_common(1)[0][0] if family_counter else "Unknown"
    method_terms = [name for name, _ in method_counter.most_common(3) if name and name != "Unknown"]
    token_terms = [name for name, _ in token_counter.most_common(3) if name and name != "Unknown"]
    descriptors = method_terms or token_terms
    if descriptors:
        return f"Community Profile: {top_family} ({', '.join(descriptors[:3])})"
    return f"Community Profile: {top_family}"


def build_semantic_community_table(
    G: nx.Graph,
    part: dict[int, int],
    idx2feat: dict[int, str],
) -> list[dict[str, Any]]:
    comm_to_nodes: dict[int, list[int]] = defaultdict(list)
    for node, cid in part.items():
        comm_to_nodes[int(cid)].append(int(node))

    rows = []
    for cid, nodes in sorted(comm_to_nodes.items()):
        family_counter: Counter[str] = Counter()
        method_counter: Counter[str] = Counter()
        token_counter: Counter[str] = Counter()
        api_names = []
        for n in nodes:
            api = idx2feat[n]
            api_names.append(api)
            family_counter[extract_api_family(api)] += 1
            method_counter[extract_api_method(api)] += 1
            token_counter.update(extract_profile_tokens(api))

        dominant_family, family_count = family_counter.most_common(1)[0]
        namespace_purity = family_count / max(1, len(nodes))
        profile_label = build_community_profile_label(family_counter, method_counter, token_counter)
        semantic_label = profile_label
        label_source = "louvain_community_profile"
        semantic_purity = namespace_purity
        degree_ranked = sorted(nodes, key=lambda x: G.degree(x, weight="weight"), reverse=True)

        rows.append(
            {
                "community_id": cid,
                "semantic_label": semantic_label,
                "label_source": label_source,
                "semantic_purity": float(semantic_purity),
                "namespace_label": dominant_family,
                "namespace_purity": float(namespace_purity),
                "profile_label": profile_label,
                "num_apis": len(nodes),
                "top_apis": [idx2feat[n] for n in degree_ranked[:10]],
                "top_api_families": dict(family_counter.most_common(10)),
                "top_api_methods": dict(method_counter.most_common(10)),
                "top_profile_tokens": dict(token_counter.most_common(10)),
            }
        )

    return rows


def compute_community_attribution(
    active_nodes: list[int],
    G: nx.Graph,
    part: dict[int, int],
    deg_c: dict[int, float],
    idx2feat: dict[int, str] | None = None,
    semantic_table: list[dict[str, Any]] | None = None,
    community_baseline: CommunityDriftBaseline | None = None,
    metric_weights: tuple[float, float, float] = (0.5, 0.3, 0.2),
    eps: float = 1e-9,
) -> list[dict[str, Any]]:
    sem_map = {row["community_id"]: row for row in semantic_table or []}
    component_rows = compute_community_drift_components(active_nodes, G, part, deg_c)
    rows = []
    weights_arr = np.array(metric_weights, dtype=float)
    if np.any(weights_arr < 0):
        raise ValueError("metric_weights must be non-negative.")
    weight_sum = float(weights_arr.sum())
    if weight_sum <= 0:
        raise ValueError("At least one metric weight must be positive.")
    w_h, w_r, w_c = (weights_arr / weight_sum).tolist()

    for component in component_rows:
        cid = int(component["community_id"])
        nodes = component["active_api_nodes"]
        if community_baseline:
            base = community_baseline.stats.get(cid, {})
            z_h = (component["H_k"] - base.get("H_k_mean", 0.0)) / max(base.get("H_k_std", community_baseline.default_std), 1e-9)
            z_r = (component["R_k"] - base.get("R_k_mean", 0.0)) / max(base.get("R_k_std", community_baseline.default_std), 1e-9)
            z_c = (component["C_k"] - base.get("C_k_mean", 0.0)) / max(base.get("C_k_std", community_baseline.default_std), 1e-9)
        else:
            z_h = component["H_k"]
            z_r = component["R_k"]
            z_c = component["C_k"]
        sem = sem_map.get(cid, {})

        rows.append(
            {
                "community_id": cid,
                "semantic_label": sem.get("semantic_label", "Unknown"),
                "semantic_purity": float(sem.get("semantic_purity", 0.0)),
                "num_active_apis": len(nodes),
                "activation_share": float(component["activation_share"]),
                "centrality_score": float(component["centrality_score"]),
                "cross_ratio": float(component["cross_ratio"]),
                "H_k": float(component["H_k"]),
                "R_k": float(component["R_k"]),
                "C_k": float(component["C_k"]),
                "z_H_k": float(z_h),
                "z_R_k": float(z_r),
                "z_C_k": float(z_c),
                "abs_z_H_k": float(abs(z_h)),
                "abs_z_R_k": float(abs(z_r)),
                "abs_z_C_k": float(abs(z_c)),
                "active_api_nodes": nodes[:100],
                "active_api_names": [idx2feat[n] for n in nodes[:30] if idx2feat and n in idx2feat],
            }
        )

    h_total = sum(r["abs_z_H_k"] for r in rows)
    r_total = sum(r["abs_z_R_k"] for r in rows)
    c_total = sum(r["abs_z_C_k"] for r in rows)

    for row in rows:
        rho_h = row["abs_z_H_k"] / (h_total + eps) if h_total > 0 else 0.0
        rho_r = row["abs_z_R_k"] / (r_total + eps) if r_total > 0 else 0.0
        rho_c = row["abs_z_C_k"] / (c_total + eps) if c_total > 0 else 0.0
        metric_evidence_h = w_h * rho_h
        metric_evidence_r = w_r * rho_r
        metric_evidence_c = w_c * rho_c
        phi_k = metric_evidence_h + metric_evidence_r + metric_evidence_c

        row["rho_H_k"] = float(rho_h)
        row["rho_R_k"] = float(rho_r)
        row["rho_C_k"] = float(rho_c)
        row["weighted_H_evidence"] = float(metric_evidence_h)
        row["weighted_R_evidence"] = float(metric_evidence_r)
        row["weighted_C_evidence"] = float(metric_evidence_c)
        row["phi_k"] = float(phi_k)
        row["raw_contribution"] = float(phi_k)
        row["attribution_formula"] = "Phi_k=sum_m w_m*rho_mk"

    total = sum(r["raw_contribution"] for r in rows) + eps
    for row in rows:
        row["normalized_contribution"] = float(row["raw_contribution"] / total)

    return sorted(rows, key=lambda x: x["normalized_contribution"], reverse=True)


def generate_auto_explanation(sample_xai: dict[str, Any]) -> str:
    pred = sample_xai["prediction"]
    p = sample_xai["malicious_probability"]
    tau = sample_xai["adjusted_threshold"]
    decision = sample_xai["decision"]
    drift_level = sample_xai["drift_level"]
    dominant_metric = sample_xai["dominant_metric"]
    top_communities = sample_xai.get("top_communities", [])

    pred_text = "악성" if pred == 1 else "정상"
    explanation = (
        f"해당 앱은 드리프트 보정 임계값 {tau:.3f}를 기준으로 {pred_text}으로 분류되었습니다. "
        f"모델의 악성 확률은 {p:.3f}입니다. "
        f"주요 구조적 근거는 {dominant_metric} 지표의 변화이며, "
        f"이는 {METRIC_MEANING_KO.get(dominant_metric, '구조적 변화가 발생했음을 의미합니다')}. "
    )

    if top_communities:
        top1 = top_communities[0]
        top_label = top1["semantic_label"]
        top_contrib = top1["normalized_contribution"] * 100
        explanation += (
            f"가장 큰 영향을 준 API 커뮤니티는 '{top_label}'이며, "
            f"전체 커뮤니티 기여도의 {top_contrib:.1f}%를 차지했습니다. "
        )
    else:
        explanation += "활성 API가 거의 없어 특정 영향 커뮤니티는 확인되지 않았습니다. "

    if decision == "reject":
        explanation += (
            "또한 해당 샘플은 결정 경계에 가깝거나 구조적 드리프트가 높아 모델이 자동으로 판단을 유보했습니다. "
            "따라서 샌드박스 분석 또는 추가 정적 분석 대상으로 분류하는 것이 적절합니다."
        )
    elif pred == 1 and drift_level == "high":
        explanation += (
            "구조적 드리프트가 높은 상태에서 악성 확률도 임계값을 초과했으므로, "
            "자동 격리 대상으로 분류됩니다."
        )
    else:
        explanation += (
            "구조적 드리프트가 허용 가능한 범위에 있으므로, "
            "현재 판단은 비교적 안정적인 것으로 해석됩니다."
        )

    return explanation


def compute_self_reliability(
    p: float,
    tau: float,
    drift_score: float,
    attribution: list[dict[str, Any]],
) -> dict[str, float]:
    margin = abs(p - tau)
    margin_score = min(1.0, margin / 0.5)
    drift_uncertainty = min(1.0, abs(drift_score) / 5.0)
    drift_stability = 1.0 - drift_uncertainty
    explanation_concentration = attribution[0]["normalized_contribution"] if attribution else 0.0

    reliability = 0.4 * margin_score + 0.3 * drift_stability + 0.3 * explanation_concentration
    reliability = max(0.0, min(1.0, reliability))

    return {
        "reliability_score": float(reliability),
        "margin_score": float(margin_score),
        "drift_stability": float(drift_stability),
        "explanation_concentration": float(explanation_concentration),
    }


def compute_ppmi_graph(
    train_features: pd.DataFrame,
    min_ppmi: float = 0.1,
    max_edges: int = 30000,
) -> nx.Graph:
    X = (train_features.to_numpy(dtype=np.float32, copy=True) > 0).astype(np.float32)
    n_samples, n_features = X.shape
    feature_counts = X.sum(axis=0)
    cooc = X.T @ X
    np.fill_diagonal(cooc, 0.0)

    denom = np.outer(feature_counts, feature_counts)
    with np.errstate(divide="ignore", invalid="ignore"):
        pmi = np.log((cooc * n_samples) / np.maximum(denom, 1.0))
    ppmi = np.where(np.isfinite(pmi) & (pmi > min_ppmi) & (cooc > 0), pmi, 0.0)

    upper = np.triu_indices(n_features, k=1)
    weights = ppmi[upper]
    nonzero = np.flatnonzero(weights > 0)
    if max_edges > 0 and len(nonzero) > max_edges:
        keep = nonzero[np.argpartition(weights[nonzero], -max_edges)[-max_edges:]]
    else:
        keep = nonzero

    G = nx.Graph()
    G.add_nodes_from(range(n_features))
    for idx in keep:
        u = int(upper[0][idx])
        v = int(upper[1][idx])
        G.add_edge(u, v, weight=float(weights[idx]))

    return G


def detect_louvain_communities(G: nx.Graph) -> dict[int, int]:
    if community_louvain is not None and G.number_of_edges() > 0:
        return {int(k): int(v) for k, v in community_louvain.best_partition(G, weight="weight").items()}

    communities = nx.algorithms.community.greedy_modularity_communities(G, weight="weight")
    part = {}
    for cid, nodes in enumerate(communities):
        for node in nodes:
            part[int(node)] = int(cid)
    for node in G.nodes:
        part.setdefault(int(node), len(part))
    return part


def community_entropy(active_nodes: list[int], part: dict[int, int]) -> float:
    if not active_nodes:
        return 0.0
    counts = Counter(part.get(n, -1) for n in active_nodes)
    probs = np.array(list(counts.values()), dtype=float) / len(active_nodes)
    return float(-(probs * np.log(probs + 1e-12)).sum())


def cross_community_edge_ratio(active_nodes: list[int], G: nx.Graph, part: dict[int, int]) -> float:
    active_set = set(active_nodes)
    cross_edges = 0
    total_edges = 0
    for u in active_nodes:
        if u not in G:
            continue
        for v in G.neighbors(u):
            if v in active_set and u < v:
                total_edges += 1
                if part.get(u, -1) != part.get(v, -1):
                    cross_edges += 1
    return float(cross_edges / max(1, total_edges))


def mean_degree_centrality(active_nodes: list[int], deg_c: dict[int, float]) -> float:
    if not active_nodes:
        return 0.0
    return float(np.mean([deg_c.get(n, 0.0) for n in active_nodes]))


def compute_community_drift_components(
    active_nodes: list[int],
    G: nx.Graph,
    part: dict[int, int],
    deg_c: dict[int, float],
) -> list[dict[str, Any]]:
    """Decompose sample-level SNA drift into community-local components.

    H_k is the entropy contribution of community k, R_k is its incident
    cross-community active-edge contribution, and C_k is its share-weighted
    centrality contribution. These are later converted into train-baseline
    z-scores and combined as phi_k.
    """

    if not active_nodes:
        return []

    comm_active: dict[int, list[int]] = defaultdict(list)
    for n in active_nodes:
        comm_active[int(part.get(n, -1))].append(int(n))

    active_set = set(active_nodes)
    total_active = max(1, len(active_nodes))
    total_active_edges = 0
    cross_incident_by_comm: Counter[int] = Counter()
    edge_incident_by_comm: Counter[int] = Counter()

    for u in active_nodes:
        if u not in G:
            continue
        for v in G.neighbors(u):
            if v not in active_set or u >= v:
                continue
            total_active_edges += 1
            cu = int(part.get(u, -1))
            cv = int(part.get(v, -1))
            edge_incident_by_comm[cu] += 1
            edge_incident_by_comm[cv] += 1
            if cu != cv:
                cross_incident_by_comm[cu] += 1
                cross_incident_by_comm[cv] += 1

    rows = []
    for cid, nodes in comm_active.items():
        activation_share = len(nodes) / total_active
        centrality_score = float(np.mean([deg_c.get(n, 0.0) for n in nodes])) if nodes else 0.0
        h_k = float(-activation_share * math.log(activation_share + 1e-12))
        r_k = float(cross_incident_by_comm[cid] / max(1, total_active_edges))
        c_k = float(activation_share * centrality_score)
        cross_ratio = float(cross_incident_by_comm[cid] / max(1, edge_incident_by_comm[cid]))

        rows.append(
            {
                "community_id": cid,
                "active_api_nodes": nodes,
                "activation_share": float(activation_share),
                "centrality_score": float(centrality_score),
                "cross_ratio": cross_ratio,
                "H_k": h_k,
                "R_k": r_k,
                "C_k": c_k,
            }
        )

    return rows


def compute_sample_metrics(active_nodes: list[int], G: nx.Graph, part: dict[int, int], deg_c: dict[int, float]) -> dict[str, float]:
    return {
        "H": community_entropy(active_nodes, part),
        "R": cross_community_edge_ratio(active_nodes, G, part),
        "C": mean_degree_centrality(active_nodes, deg_c),
    }


def build_drift_baseline(
    train_features: pd.DataFrame,
    G: nx.Graph,
    part: dict[int, int],
    deg_c: dict[int, float],
    sample_size: int = 5000,
    random_state: int = 42,
) -> DriftBaseline:
    if sample_size > 0 and len(train_features) > sample_size:
        baseline_df = train_features.sample(sample_size, random_state=random_state)
    else:
        baseline_df = train_features

    metrics = []
    for values in baseline_df.to_numpy(dtype=np.float32):
        active_nodes = np.flatnonzero(values > 0).astype(int).tolist()
        metrics.append(compute_sample_metrics(active_nodes, G, part, deg_c))
    df = pd.DataFrame(metrics)
    return DriftBaseline(
        h_mean=float(df["H"].mean()),
        h_std=float(df["H"].std(ddof=0) + 1e-9),
        r_mean=float(df["R"].mean()),
        r_std=float(df["R"].std(ddof=0) + 1e-9),
        c_mean=float(df["C"].mean()),
        c_std=float(df["C"].std(ddof=0) + 1e-9),
    )


def build_community_drift_baseline(
    train_features: pd.DataFrame,
    G: nx.Graph,
    part: dict[int, int],
    deg_c: dict[int, float],
    sample_size: int = 5000,
    random_state: int = 42,
) -> CommunityDriftBaseline:
    if sample_size > 0 and len(train_features) > sample_size:
        baseline_df = train_features.sample(sample_size, random_state=random_state)
    else:
        baseline_df = train_features

    communities = sorted(set(int(cid) for cid in part.values()))
    values: dict[int, dict[str, list[float]]] = {
        cid: {"H_k": [], "R_k": [], "C_k": []}
        for cid in communities
    }

    for sample_values in baseline_df.to_numpy(dtype=np.float32):
        active_nodes = np.flatnonzero(sample_values > 0).astype(int).tolist()
        component_map = {
            int(row["community_id"]): row
            for row in compute_community_drift_components(active_nodes, G, part, deg_c)
        }
        for cid in communities:
            row = component_map.get(cid)
            values[cid]["H_k"].append(float(row["H_k"]) if row else 0.0)
            values[cid]["R_k"].append(float(row["R_k"]) if row else 0.0)
            values[cid]["C_k"].append(float(row["C_k"]) if row else 0.0)

    stats = {}
    for cid, metric_values in values.items():
        stats[cid] = {
            "H_k_mean": float(np.mean(metric_values["H_k"])),
            "H_k_std": float(np.std(metric_values["H_k"]) + 1e-9),
            "R_k_mean": float(np.mean(metric_values["R_k"])),
            "R_k_std": float(np.std(metric_values["R_k"]) + 1e-9),
            "C_k_mean": float(np.mean(metric_values["C_k"])),
            "C_k_std": float(np.std(metric_values["C_k"]) + 1e-9),
        }

    return CommunityDriftBaseline(stats=stats)


def signed_drift_score(
    metrics: dict[str, float],
    baseline: DriftBaseline,
    weights: tuple[float, float, float],
) -> tuple[float, dict[str, float]]:
    z = {
        "H": (metrics["H"] - baseline.h_mean) / baseline.h_std,
        "R": (metrics["R"] - baseline.r_mean) / baseline.r_std,
        "C": (metrics["C"] - baseline.c_mean) / baseline.c_std,
    }
    w_h, w_r, w_c = weights
    score = float(w_h * z["H"] + w_r * z["R"] + w_c * z["C"])
    return score, {k: float(v) for k, v in z.items()}


def threshold_from_signed_z(z: float, args: argparse.Namespace) -> tuple[float, float]:
    if z >= 0:
        delta = args.alpha_up * min(z, args.z_up)
        tau = args.tau_base + delta
        signed_delta = delta
    else:
        delta = args.alpha_down * min(-z, args.z_down)
        tau = args.tau_base - delta
        signed_delta = -delta
    return float(np.clip(tau, args.tau_min, args.tau_max)), float(signed_delta)


def should_reject_sample(p: float, tau: float, signed_z: float, args: argparse.Namespace) -> bool:
    if args.reject_policy == "baseline":
        return bool(abs(signed_z) > args.reject_drift_z and abs(p - 0.5) <= args.reject_prob_delta)
    if args.reject_policy == "threshold_margin":
        return bool(abs(p - tau) <= args.reject_margin)
    return bool(abs(p - tau) <= args.reject_margin or abs(signed_z) >= args.reject_drift_z)


def load_year_thresholds(results_path: Path | None) -> dict[int, float]:
    if not results_path or not results_path.exists():
        return {}
    df = pd.read_csv(results_path)
    if "year" not in df.columns or "tau_mean" not in df.columns:
        return {}
    return {int(row.year): float(row.tau_mean) for row in df.itertuples()}


def compact_api_label(api_name: str) -> str:
    pretty = sanitize_api_name(api_name)
    if ";." in pretty:
        return pretty.split(";.", 1)[1].split(":", 1)[0]
    return pretty.rsplit(".", 1)[-1].split(":", 1)[0][-36:]


def json_ready(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): json_ready(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_ready(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def save_reliability_radar(reliability: dict[str, float], output_path: Path) -> None:
    categories = ["Prediction Margin", "Drift Stability", "Explanation Concentration"]
    values = [
        reliability["margin_score"],
        reliability["drift_stability"],
        reliability["explanation_concentration"],
    ]
    fig = go.Figure()
    fig.add_trace(
        go.Scatterpolar(
            r=values + [values[0]],
            theta=categories + [categories[0]],
            fill="toself",
            name="Reliability",
        )
    )
    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 1])),
        showlegend=False,
        title="Self-Reliability Radar Chart",
    )
    fig.write_html(output_path)


def save_community_influence_chart(attribution_rows: list[dict[str, Any]], output_path: Path) -> None:
    data = [
        {
            "community": f"C{r['community_id']}: {r.get('semantic_label', 'Unknown')}",
            "contribution": r["normalized_contribution"],
        }
        for r in attribution_rows[:10]
    ]
    if not data:
        data = [{"community": "No active community", "contribution": 0.0}]
    df = pd.DataFrame(data)
    fig = px.bar(
        df,
        x="contribution",
        y="community",
        orientation="h",
        title="Top Contributing API Communities",
        range_x=[0, max(1.0, float(df["contribution"].max()))],
    )
    fig.update_layout(yaxis={"categoryorder": "total ascending"})
    fig.write_html(output_path)


def save_api_influence_graph(
    active_nodes: list[int],
    attribution_rows: list[dict[str, Any]],
    G: nx.Graph,
    part: dict[int, int],
    idx2feat: dict[int, str],
    output_path: Path,
    max_nodes: int = 80,
) -> None:
    top_cids = {r["community_id"] for r in attribution_rows[:3]}
    selected_nodes = [n for n in active_nodes if part.get(n, -1) in top_cids and n in G]
    selected_nodes = sorted(selected_nodes, key=lambda n: G.degree(n, weight="weight"), reverse=True)[:max_nodes]
    sub = G.subgraph(selected_nodes).copy()

    if sub.number_of_nodes() == 0:
        fig = go.Figure()
        fig.update_layout(title="API Influence Graph: no active graph nodes")
        fig.write_html(output_path)
        return

    pos = nx.spring_layout(sub, seed=42, weight="weight", k=1 / math.sqrt(max(1, sub.number_of_nodes())))
    edge_x, edge_y = [], []
    for u, v in sub.edges():
        edge_x.extend([pos[u][0], pos[v][0], None])
        edge_y.extend([pos[u][1], pos[v][1], None])

    node_x = [pos[n][0] for n in sub.nodes()]
    node_y = [pos[n][1] for n in sub.nodes()]
    node_text = [
        f"{idx2feat[n]}<br>Community: {part.get(n, -1)}<br>Semantic: {next((r.get('semantic_label', 'Unknown') for r in attribution_rows if r['community_id'] == part.get(n, -1)), 'Unknown')}"
        for n in sub.nodes()
    ]
    node_label = [compact_api_label(idx2feat[n]) for n in sub.nodes()]
    node_size = [10 + 4 * math.log1p(sub.degree(n, weight="weight")) for n in sub.nodes()]
    node_color = [part.get(n, -1) for n in sub.nodes()]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=edge_x, y=edge_y, mode="lines", line=dict(width=0.6, color="#9aa0a6"), hoverinfo="none"))
    fig.add_trace(
        go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            text=node_label,
            textposition="top center",
            hovertext=node_text,
            hoverinfo="text",
            marker=dict(size=node_size, color=node_color, colorscale="Viridis", showscale=True),
        )
    )
    fig.update_layout(
        title="API Influence Graph",
        showlegend=False,
        xaxis=dict(showgrid=False, zeroline=False, visible=False),
        yaxis=dict(showgrid=False, zeroline=False, visible=False),
        height=750,
    )
    fig.write_html(output_path)


def render_html_report(xai: dict[str, Any], output_path: Path) -> None:
    pred_class = "malware" if xai["prediction"] == 1 else "benign"
    if xai["decision"] == "reject":
        pred_class = "reject"

    top_items = "\n".join(
        f"<li>Community {c['community_id']} - {html.escape(c['semantic_label'])}: "
        f"{c['normalized_contribution'] * 100:.1f}%</li>"
        for c in xai.get("top_communities", [])[:5]
    )
    top_items = top_items or "<li>No active community attribution.</li>"

    report = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Auto-XAI Malware Detection Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 40px; background: #f7f8fa; color: #222; }}
    .card {{ background: white; padding: 24px; margin-bottom: 20px; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); }}
    .score {{ font-size: 28px; font-weight: bold; }}
    .malware {{ color: #c0392b; }}
    .benign {{ color: #247a3b; }}
    .reject {{ color: #b36b00; }}
    pre {{ white-space: pre-wrap; line-height: 1.5; }}
  </style>
</head>
<body>
  <h1>Auto-XAI Malware Detection Report</h1>
  <div class="card">
    <h2>Prediction Summary</h2>
    <p class="score {pred_class}">{html.escape(xai['prediction_label'])}</p>
    <p>Sample ID: {html.escape(str(xai['sample_id']))}</p>
    <p>Year: {xai['year']}</p>
    <p>Malicious probability: {xai['malicious_probability']:.3f}</p>
    <p>Adjusted threshold: {xai['adjusted_threshold']:.3f}</p>
    <p>Decision: {html.escape(xai['decision'])}</p>
  </div>
  <div class="card">
    <h2>Automated Interpretation</h2>
    <pre>{html.escape(xai['explanation'])}</pre>
  </div>
  <div class="card">
    <h2>Self-Reliability</h2>
    <p>Reliability score: {xai['reliability']['reliability_score']:.3f}</p>
    <p>Prediction margin: {xai['reliability']['margin_score']:.3f}</p>
    <p>Drift stability: {xai['reliability']['drift_stability']:.3f}</p>
    <p>Explanation concentration: {xai['reliability']['explanation_concentration']:.3f}</p>
  </div>
  <div class="card">
    <h2>Top Contributing Communities</h2>
    <ul>{top_items}</ul>
  </div>
</body>
</html>
"""
    output_path.write_text(report, encoding="utf-8")


def save_yearwise_figures(reports: list[dict[str, Any]], figures_dir: Path) -> None:
    if not reports:
        return
    rows = []
    for report in reports:
        for community in report.get("top_communities", [])[:3]:
            rows.append(
                {
                    "year": report["year"],
                    "semantic_label": community["semantic_label"],
                    "contribution": community["normalized_contribution"],
                }
            )
    if rows:
        df = pd.DataFrame(rows)
        pivot = df.pivot_table(index="semantic_label", columns="year", values="contribution", aggfunc="mean", fill_value=0.0)
        fig = px.imshow(
            pivot,
            text_auto=".2f",
            aspect="auto",
            title="Semantic Drift Heatmap",
            labels=dict(x="Year", y="Semantic Label", color="Mean Contribution"),
        )
        fig.write_html(figures_dir / "semantic_drift_heatmap.html")

    summary = pd.DataFrame(
        [
            {
                "year": r["year"],
                "reliability": r["reliability"]["reliability_score"],
                "drift_score": r["D"],
                "rejected": int(r["decision"] == "reject"),
                "predicted_malware": int(r["prediction"] == 1),
            }
            for r in reports
        ]
    )
    year_summary = summary.groupby("year", as_index=False).agg(
        reliability=("reliability", "mean"),
        drift_score=("drift_score", "mean"),
        reject_rate=("rejected", "mean"),
        malware_rate=("predicted_malware", "mean"),
    )
    fig = px.line(
        year_summary,
        x="year",
        y=["reliability", "drift_score", "reject_rate", "malware_rate"],
        markers=True,
        title="Year-wise XAI Summary",
    )
    fig.write_html(figures_dir / "yearwise_xai_summary.html")


def write_year_summary(reports: list[dict[str, Any]], output_path: Path) -> None:
    if not reports:
        pd.DataFrame().to_csv(output_path, index=False)
        return
    rows = []
    for year, group in pd.DataFrame(reports).groupby("year"):
        group_reports = [reports[i] for i in group.index]
        top_labels = Counter(
            c["semantic_label"]
            for report in group_reports
            for c in report.get("top_communities", [])[:1]
        )
        rows.append(
            {
                "year": year,
                "num_samples": len(group_reports),
                "explanation_coverage": float(np.mean([bool(r.get("explanation")) for r in group_reports])),
                "mean_reliability": float(np.mean([r["reliability"]["reliability_score"] for r in group_reports])),
                "mean_explanation_concentration": float(
                    np.mean(
                        [
                            r["top_communities"][0]["normalized_contribution"]
                            for r in group_reports
                            if r.get("top_communities")
                        ]
                        or [0.0]
                    )
                ),
                "reject_rate": float(np.mean([r["decision"] == "reject" for r in group_reports])),
                "predicted_malware_rate": float(np.mean([r["prediction"] == 1 for r in group_reports])),
                "top_semantic_label": top_labels.most_common(1)[0][0] if top_labels else "Unknown",
            }
        )
    pd.DataFrame(rows).to_csv(output_path, index=False)


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate Auto-XAI JSON/HTML reports for KCI malware detector outputs.")
    parser.add_argument("--train", default="final_train_data.csv", help="Training feature CSV.")
    parser.add_argument("--test", default="final_test_data.csv", help="Test feature CSV.")
    parser.add_argument("--results", default="results_secure_knn_sna_louvain_true_reject.csv", help="Existing year-level detector result CSV.")
    parser.add_argument("--output-dir", default="outputs", help="Directory for Auto-XAI artifacts.")
    parser.add_argument("--max-samples", type=int, default=500, help="Maximum test samples to explain. Use 0 for all samples.")
    parser.add_argument("--sample-policy", choices=["head", "suspicious"], default="suspicious", help="Which test samples to emit when max-samples is set.")
    parser.add_argument("--max-html", type=int, default=50, help="Maximum per-sample HTML/chart reports.")
    parser.add_argument("--max-graph", type=int, default=25, help="Maximum API influence graph HTML files.")
    parser.add_argument("--max-edges", type=int, default=30000, help="Maximum PPMI graph edges retained.")
    parser.add_argument("--min-ppmi", type=float, default=0.1, help="Minimum positive PMI edge weight.")
    parser.add_argument("--train-years", default="2014,2015,2016,2017", help="Years used to fit the baseline detector and train-only graph.")
    parser.add_argument("--dev-year", type=int, default=2017, help="Dev year used for k-NN/tau0 selection and drift z-reference.")
    parser.add_argument("--exclude-dev-from-fit", action="store_true", help="Exclude --dev-year from detector fitting for leakage-safe reruns.")
    parser.add_argument("--knn-mode", choices=["auto", "fixed"], default="auto", help="Use baseline-style Dev search or a fixed k/weights pair.")
    parser.add_argument("--k-candidates", default="21,41,61,81,101,151", help="Comma-separated k candidates used when --knn-mode=auto.")
    parser.add_argument("--weight-candidates", default="uniform,distance", help="Comma-separated weight candidates used when --knn-mode=auto.")
    parser.add_argument("--k", type=int, default=21, help="Fixed k used when --knn-mode=fixed.")
    parser.add_argument("--weights", choices=["uniform", "distance"], default="distance", help="Fixed k-NN weights used when --knn-mode=fixed.")
    parser.add_argument("--metric", default="cosine", help="k-NN distance metric.")
    parser.add_argument("--algorithm", default="brute", help="k-NN algorithm.")
    parser.add_argument("--z-weights", default="0.5,0.3,0.2", help="Comma-separated H,R,C weights for signed drift score.")
    parser.add_argument("--alpha-up", type=float, default=0.05, help="Baseline-style threshold increase scale for positive signed drift.")
    parser.add_argument("--alpha-down", type=float, default=0.02, help="Baseline-style threshold decrease scale for negative signed drift.")
    parser.add_argument("--z-up", type=float, default=5.0, help="Positive signed-z clipping value.")
    parser.add_argument("--z-down", type=float, default=3.0, help="Negative signed-z clipping value.")
    parser.add_argument("--tau-min", type=float, default=0.05, help="Minimum adaptive threshold.")
    parser.add_argument("--tau-max", type=float, default=0.98, help="Maximum adaptive threshold.")
    parser.add_argument("--tau-base", type=float, default=0.50, help="Baseline threshold before signed-z adjustment.")
    parser.add_argument("--reject-policy", choices=["baseline", "threshold_margin", "margin_or_drift"], default="baseline", help="Reject rule for generated XAI decisions.")
    parser.add_argument("--reject-margin", type=float, default=0.05, help="Reject if probability is close to adjusted threshold for margin-based policies.")
    parser.add_argument("--reject-prob-delta", type=float, default=0.14, help="Baseline reject ambiguity window around 0.5.")
    parser.add_argument("--reject-drift-z", type=float, default=1.2, help="Reject if absolute signed drift z exceeds this value.")
    parser.add_argument("--random-state", type=int, default=42, help="Random seed.")
    return parser


def select_test_rows(
    test_df: pd.DataFrame,
    probs: np.ndarray,
    year_thresholds: dict[int, float],
    max_samples: int,
    policy: str,
) -> pd.DataFrame:
    if max_samples <= 0 or len(test_df) <= max_samples:
        return test_df
    if policy == "head":
        return test_df.head(max_samples)

    tmp = test_df[["year", "label"]].copy()
    tmp["_prob"] = probs
    tmp["_tau"] = tmp["year"].map(year_thresholds).fillna(0.5).astype(float)
    tmp["_suspicion"] = np.maximum(tmp["_prob"] - tmp["_tau"], 0.0) + 0.25 * np.abs(tmp["_prob"] - tmp["_tau"])
    years = sorted(tmp["year"].dropna().unique())
    if not years:
        return test_df.head(max_samples)

    per_year = int(math.ceil(max_samples / len(years)))
    chosen: list[int] = []
    for _, group in tmp.groupby("year", sort=True):
        chosen.extend(group.sort_values("_suspicion", ascending=False).head(per_year).index.tolist())

    chosen = chosen[:max_samples]
    return test_df.loc[chosen].sort_values(["year", "label"]).sort_index()


def run(args: argparse.Namespace) -> None:
    output_dir = Path(args.output_dir)
    html_dir = output_dir / "html_reports"
    graph_dir = output_dir / "graphs"
    figures_dir = output_dir / "figures"
    for directory in [output_dir, html_dir, graph_dir, figures_dir]:
        directory.mkdir(parents=True, exist_ok=True)

    train_df = pd.read_csv(args.train, low_memory=False)
    test_df = pd.read_csv(args.test, low_memory=False)
    feature_cols = select_feature_columns(train_df)
    missing_features = [c for c in feature_cols if c not in test_df.columns]
    if missing_features:
        raise ValueError(f"Test CSV is missing {len(missing_features)} feature columns, e.g. {missing_features[:5]}")
    idx2feat = {i: c for i, c in enumerate(feature_cols)}

    train_years = parse_int_list(args.train_years)
    graph_train_df = train_df[train_df["year"].isin(train_years)].copy()
    dev_df = train_df[train_df["year"] == int(args.dev_year)].copy()
    if graph_train_df.empty:
        raise ValueError("Train-only graph split is empty. Check --train-years.")
    if dev_df.empty:
        raise ValueError("Dev split is empty. Check --dev-year.")

    train_features = graph_train_df[feature_cols]
    dev_features = dev_df[feature_cols]
    test_features = test_df[feature_cols]

    G = compute_ppmi_graph(train_features, min_ppmi=args.min_ppmi, max_edges=args.max_edges)
    part = detect_louvain_communities(G)
    deg_c = nx.degree_centrality(G)
    semantic_table = build_semantic_community_table(
        G,
        part,
        idx2feat,
    )
    pd.DataFrame(semantic_table).to_csv(output_dir / "xai_semantic_communities.csv", index=False)

    community_baseline = build_community_drift_baseline(train_features, G, part, deg_c, random_state=args.random_state)
    pd.DataFrame(
        [{"community_id": cid, **stats} for cid, stats in sorted(community_baseline.stats.items())]
    ).to_csv(output_dir / "xai_community_drift_baseline.csv", index=False)

    drift_reference = build_drift_baseline(dev_features, G, part, deg_c, random_state=args.random_state)
    detector = fit_baseline_compatible_knn(train_df, feature_cols, args)
    test_l1 = normalize(test_features.astype(float).to_numpy(), norm="l1", axis=1)
    probs_all = detector.clf.predict_proba(test_l1)[:, 1]
    probs_by_index = pd.Series(probs_all, index=test_df.index)

    year_thresholds = load_year_thresholds(Path(args.results) if args.results else None)
    if not year_thresholds:
        year_thresholds = {int(y): detector.tau0_dev for y in sorted(test_df["year"].dropna().unique())}
    results_path = Path(args.results) if args.results else None
    if results_path and results_path.exists():
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(results_path, output_dir / results_path.name)
    selected_test = select_test_rows(test_df, probs_all, year_thresholds, args.max_samples, args.sample_policy)

    run_metadata = {
        "feature_count": len(feature_cols),
        "train_years": train_years,
        "dev_year": int(args.dev_year),
        "exclude_dev_from_fit": bool(args.exclude_dev_from_fit),
        "graph_train_rows": len(graph_train_df),
        "detector_train_rows": detector.train_rows,
        "dev_rows": detector.dev_rows,
        "knn_mode": args.knn_mode,
        "selected_k": detector.selected_k,
        "selected_weights": detector.selected_weights,
        "metric": args.metric,
        "algorithm": args.algorithm,
        "tau0_dev": detector.tau0_dev,
        "dev_f1": detector.dev_f1,
        "z_weights": parse_float_triplet(args.z_weights),
        "threshold_policy": "baseline_signed_z",
        "attribution_policy": "metric_wise_evidence_redistribution",
        "attribution_formula": "rho_mk=abs(z_mk)/(sum_j abs(z_mj)+eps); Phi_k=sum_m w_m*rho_mk",
        "reject_policy": args.reject_policy,
        "reject_prob_delta": args.reject_prob_delta,
        "reject_drift_z": args.reject_drift_z,
    }
    (output_dir / "xai_run_metadata.json").write_text(
        json.dumps(json_ready(run_metadata), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    reports = []
    html_count = 0
    graph_count = 0
    selected_indices = selected_test.index.to_list()
    selected_values = test_features.loc[selected_indices].to_numpy(dtype=np.float32)

    for local_pos, (idx, values) in enumerate(zip(selected_indices, selected_values), start=1):
        row = test_df.loc[idx]
        active_nodes = np.flatnonzero(values > 0).astype(int).tolist()
        p = float(probs_by_index.loc[idx])
        year = int(row["year"])
        tau0_dev = detector.tau0_dev

        metrics = compute_sample_metrics(active_nodes, G, part, deg_c)
        D, z = signed_drift_score(metrics, drift_reference, parse_float_triplet(args.z_weights))
        tau, delta_from_base = threshold_from_signed_z(D, args)
        pred = int(p >= tau)
        decision = "reject" if should_reject_sample(p, tau, D, args) else "accept"
        drift_level = "high" if abs(D) >= args.reject_drift_z else "medium" if abs(D) >= 0.5 else "low"

        attribution = compute_community_attribution(
            active_nodes,
            G,
            part,
            deg_c,
            idx2feat,
            semantic_table,
            community_baseline=community_baseline,
            metric_weights=parse_float_triplet(args.z_weights),
        )
        reliability = compute_self_reliability(p, tau, D, attribution)
        dominant_metric = max(z, key=lambda key: abs(z[key]))

        xai = {
            "sample_id": int(idx),
            "apkname": str(row.get("apkname", idx)),
            "year": year,
            "true_label": int(row["label"]),
            "prediction": pred,
            "prediction_label": "Malware" if pred == 1 else "Benign",
            "malicious_probability": p,
            "base_threshold": args.tau_base,
            "tau0_dev": tau0_dev,
            "adjusted_threshold": tau,
            "delta_from_base": delta_from_base,
            "delta_from_tau0": float(tau - tau0_dev),
            "decision": decision,
            "drift_level": drift_level,
            "H": float(metrics["H"]),
            "R": float(metrics["R"]),
            "C": float(metrics["C"]),
            "D": D,
            "z_metrics": z,
            "dominant_metric": dominant_metric,
            "top_communities": attribution[:5],
            "reliability": reliability,
            "detector_config": {
                "k": detector.selected_k,
                "weights": detector.selected_weights,
                "metric": args.metric,
                "tau0_dev": detector.tau0_dev,
            },
        }
        xai["explanation"] = generate_auto_explanation(xai)
        reports.append(xai)

        should_render = decision == "reject" or pred == 1 or local_pos <= min(5, args.max_html)
        if should_render and html_count < args.max_html:
            stem = f"sample_{int(idx):05d}"
            render_html_report(xai, html_dir / f"{stem}_report.html")
            save_reliability_radar(reliability, figures_dir / f"reliability_radar_{stem}.html")
            save_community_influence_chart(attribution, figures_dir / f"community_influence_{stem}.html")
            html_count += 1
            if graph_count < args.max_graph:
                save_api_influence_graph(active_nodes, attribution, G, part, idx2feat, graph_dir / f"{stem}_influence_graph.html")
                graph_count += 1

    with (output_dir / "xai_sample_reports.jsonl").open("w", encoding="utf-8") as f:
        for report in reports:
            f.write(json.dumps(json_ready(report), ensure_ascii=False) + "\n")

    write_year_summary(reports, output_dir / "xai_year_summary.csv")
    save_yearwise_figures(reports, figures_dir)

    print(f"Generated {len(reports)} sample XAI reports in {output_dir}")
    print(f"Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} PPMI edges, {len(set(part.values()))} communities")
    print(f"HTML reports: {html_count}, influence graphs: {graph_count}")


if __name__ == "__main__":
    run(build_argument_parser().parse_args())
