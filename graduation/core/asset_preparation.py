"""Offline reference preparation. No detector fitting, rule approval or web requests."""

from dataclasses import asdict, dataclass
import hashlib
from importlib.metadata import version
import math
import os
from pathlib import Path
import platform
import tempfile

import community as community_louvain
import networkx as nx
import numpy as np
import pandas as pd

from auto_xai_layer import build_community_drift_baseline, build_drift_baseline, compute_ppmi_graph
from graduation.core.api_knowledge import read_feature_header, read_sample, schema_hash
from graduation.core.drift_assets import FixedDriftAssets, content_hash, finite_number, load_assets, save_assets
from graduation.core.paths import ARTIFACTS_DIR, GRADUATION_ROOT
from graduation.core.sensitivity import analyze_groups


@dataclass(frozen=True)
class PreparationConfig:
    graph_years: tuple[int, ...] = (2014, 2015, 2016)
    reference_year: int = 2017
    seed: int = 42
    min_ppmi: float = .1
    max_edges: int = 30000
    resolution: float = 1.0
    graph_limit: int = 0
    baseline_size: int = 5000
    community_baseline_size: int = 5000
    weights: tuple[float, float, float] = (.5, .3, .2)
    allow_reference_overlap: bool = False

    def __post_init__(self):
        if (not self.graph_years or len(set(self.graph_years)) != len(self.graph_years)
                or any(type(year) is not int or year < 1 for year in (*self.graph_years, self.reference_year))):
            raise ValueError("Graph years and reference year must be positive integers without duplicates")
        if self.reference_year in self.graph_years and not self.allow_reference_overlap:
            raise ValueError("Reference year overlaps graph years; explicit overlap permission is required")
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("Seed must be an unsigned 32-bit integer")
        for count in (self.graph_limit, self.baseline_size, self.community_baseline_size, self.max_edges):
            if type(count) is not int or count < 0:
                raise ValueError("Row limits and edge cap must be nonnegative integers; 0 means all")
        if not finite_number(self.min_ppmi) or self.min_ppmi < 0:
            raise ValueError("PPMI threshold must be finite and nonnegative")
        if not finite_number(self.resolution) or self.resolution <= 0:
            raise ValueError("Louvain resolution must be finite and positive")
        if (len(self.weights) != 3 or any(not finite_number(w) or w < 0 for w in self.weights)
                or not math.isfinite(sum(self.weights)) or sum(self.weights) <= 0):
            raise ValueError("Three finite nonnegative metric weights are required")


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _select_rows(indices: list[int], limit: int, seed: int) -> list[int]:
    if limit > 0 and len(indices) > limit:
        indices = pd.Series(indices).sample(n=limit, random_state=seed).tolist()
    return sorted(int(index) for index in indices)


def inspect_sources(train: Path, compare: Path, config: PreparationConfig) -> dict:
    """Hash the training file and read only headers/year metadata, not API values."""
    train_hash = file_hash(train)
    header, features = read_feature_header(train)
    _, other_features = read_feature_header(compare)
    if features != other_features:
        raise ValueError("Training and comparison feature schemas/order differ")
    if "year" not in header:
        raise ValueError("Reference training CSV needs a year column")
    years = pd.read_csv(train, usecols=["year"])["year"]
    numbers = pd.to_numeric(years, errors="raise").to_numpy(dtype=float)
    if not len(numbers) or not np.isfinite(numbers).all() or (numbers != np.floor(numbers)).any():
        raise ValueError("Training years must be nonempty, finite integers")
    available = set(int(year) for year in numbers)
    if not set(config.graph_years) <= available or config.reference_year not in available:
        raise ValueError("A requested graph/reference year is absent from the training CSV")
    graph_candidates = np.flatnonzero(np.isin(numbers, config.graph_years)).tolist()
    reference_candidates = np.flatnonzero(numbers == config.reference_year).tolist()
    graph_rows = _select_rows(graph_candidates, config.graph_limit, config.seed)
    reference_rows = _select_rows(reference_candidates, config.baseline_size, config.seed)
    community_rows = _select_rows(graph_rows, config.community_baseline_size, config.seed)
    overlap = len(set(graph_rows) & set(reference_rows))
    return {
        "features": features, "feature_schema_hash": schema_hash(features),
        "source": {"name": train.name, "sha256": train_hash, "size_bytes": train.stat().st_size,
                   "row_count": len(numbers),
                   "year_counts": {str(year): int(sum(numbers == year)) for year in sorted(available)}},
        "comparison": {"name": compare.name, "feature_schema_hash": schema_hash(other_features), "header_only": True},
        "config": asdict(config), "graph_candidate_count": len(graph_candidates),
        "reference_candidate_count": len(reference_candidates),
        "selected_rows": {"graph": graph_rows, "global_baseline": reference_rows, "community_baseline": community_rows},
        "graph_reference_overlap_count": overlap,
        "graph_scope": "all_selected_year_rows" if len(graph_rows) == len(graph_candidates) else "sampled_rows",
        "warnings": ["graph_and_global_reference_overlap"] if overlap else [],
    }


def _read_selected_features(train: Path, plan: dict, chunksize: int = 1024) -> pd.DataFrame:
    features = plan["features"]
    wanted = set(plan["selected_rows"]["graph"]) | set(plan["selected_rows"]["global_baseline"])
    frames = []
    with pd.read_csv(train, usecols=features, dtype=np.float64, chunksize=chunksize) as reader:
        for chunk in reader:
            selected = chunk.loc[chunk.index.isin(wanted), features]
            if selected.empty:
                continue
            values = selected.to_numpy()
            if not np.isfinite(values).all() or (values < 0).any():
                raise ValueError("Selected feature rows must contain finite nonnegative values")
            frames.append(pd.DataFrame((values > 0).astype(np.uint8), columns=features, index=selected.index))
    if not frames:
        raise ValueError("Selected input rows are empty")
    frame = pd.concat(frames).sort_index()
    if set(frame.index) != wanted:
        raise ValueError("Selected row indices were not found in the CSV")
    if file_hash(train) != plan["source"]["sha256"]:
        raise ValueError("Training CSV changed during preparation")
    return frame


def seeded_louvain(graph: nx.Graph, *, seed: int, resolution: float) -> dict[int, int]:
    if not graph.number_of_edges():
        return {node: index for index, node in enumerate(sorted(graph))}
    ordered = nx.Graph()
    ordered.add_nodes_from(sorted(graph))
    ordered.add_weighted_edges_from(sorted((min(u, v), max(u, v), data["weight"])
                                          for u, v, data in graph.edges(data=True)))
    partition = community_louvain.best_partition(ordered, weight="weight", resolution=resolution, random_state=seed)
    if set(partition) != set(graph):
        raise ValueError("Louvain returned an incomplete partition")
    return {int(node): int(cid) for node, cid in partition.items()}


def _provenance(plan: dict, verify_index: int, values: list[float]) -> dict:
    files = ("prepare_assets.py", "core/asset_preparation.py", "core/drift_assets.py", "core/sensitivity.py")
    return {
        "preparation_schema_version": 1, "source": plan["source"],
        "comparison_schema_check": plan["comparison"], "config": plan["config"],
        "selected_row_indices": plan["selected_rows"], "row_index_base": 0,
        "sampling": "pandas_sample_without_replacement_then_sort_indices",
        "graph_scope": plan["graph_scope"],
        "graph_reference_overlap_count": plan["graph_reference_overlap_count"],
        "graph_definition": "auto_xai_layer.compute_ppmi_graph; feature_value_gt_zero; undirected",
        "community_algorithm": "python_louvain_best_partition_or_singletons_when_no_edges",
        "community_label_scope": "this_analysis_version_only_not_historical_archive_labels",
        "global_baseline_source": "reference_year_selected_rows",
        "community_baseline_source": "graph_split_selected_rows",
        "std_definition": "population_std_plus_1e-9",
        "python_version": platform.python_version(),
        "library_versions": {name: version(name) for name in ("numpy", "pandas", "networkx", "python-louvain")},
        "thread_environment": {name: os.environ.get(name) for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")},
        "code_sha256": {name: file_hash(GRADUATION_ROOT / name) for name in files},
        "warnings": plan["warnings"],
        "verification_sample": {"source_name": plan["comparison"]["name"], "row_index": verify_index,
                                "feature_values_sha256": content_hash([float(v) for v in values]),
                                "purpose": "serialization_consistency_not_detection_accuracy"},
    }


def prepare_reference_assets(train: Path, compare: Path, output: Path, analysis_version: str,
                             config: PreparationConfig, *, verify_index: int = 3, progress=None) -> dict:
    destination = output.resolve()
    if not destination.is_relative_to(ARTIFACTS_DIR.resolve()):
        raise ValueError("Reference assets must stay inside graduation/artifacts")
    if destination.exists():
        raise FileExistsError("Asset destination already exists; use a new analysis version")
    if not analysis_version.strip():
        raise ValueError("An analysis version is required")
    if type(verify_index) is not int or verify_index < 0:
        raise ValueError("Verification sample index must be nonnegative")
    emit = progress or (lambda message: None)
    emit("Checking feature schemas, input hash and year split")
    plan = inspect_sources(train, compare, config)
    values = read_sample(compare, verify_index, plan["features"])
    if not any(values):
        raise ValueError("Verification sample has no active features; choose another row")
    emit("Reading selected API feature rows in bounded chunks")
    frame = _read_selected_features(train, plan)
    graph_rows = plan["selected_rows"]["graph"]
    emit(f"Building PPMI graph from {len(graph_rows)} rows")
    graph = compute_ppmi_graph(frame.loc[graph_rows], min_ppmi=config.min_ppmi, max_edges=config.max_edges)
    emit("Computing seeded Louvain partition and fixed degree centrality")
    partition = seeded_louvain(graph, seed=config.seed, resolution=config.resolution)
    centrality = nx.degree_centrality(graph)
    reference_rows = plan["selected_rows"]["global_baseline"]
    community_rows = plan["selected_rows"]["community_baseline"]
    emit(f"Computing global H/R/C reference on {len(reference_rows)} rows")
    baseline = build_drift_baseline(frame.loc[reference_rows], graph, partition, centrality, sample_size=0)
    emit(f"Computing community reference statistics on {len(community_rows)} rows")
    community_baseline = build_community_drift_baseline(frame.loc[community_rows], graph, partition, centrality, sample_size=0)
    assets = FixedDriftAssets(analysis_version, tuple(plan["features"]), graph, partition,
                              baseline, config.weights, "reference_dataset",
                              community_baseline=community_baseline, provenance=_provenance(plan, verify_index, values))
    before = analyze_groups(values, plan["features"], assets, [], repetitions=0)
    emit("Verifying disk round-trip and single-sample D/H/R/C before publication")
    root = ARTIFACTS_DIR.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=root) as temporary:
        staged = Path(temporary) / "assets.json"
        save_assets(assets, staged)
        restored = load_assets(staged)
        after = analyze_groups(values, plan["features"], restored, [], repetitions=0)
        if assets.to_dict() != restored.to_dict() or before != after:
            raise ValueError("Asset round-trip changed the stored data or sample score")
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Publish only the verified file; hard-link creation cannot overwrite a prior version.
        os.link(staged, destination)
    return {
        "status": "prepared_and_verified", "analysis_version": analysis_version,
        "artifact": str(destination.relative_to(root)), "asset_hash": restored.to_dict()["asset_hash"],
        "feature_schema_hash": plan["feature_schema_hash"], "feature_count": len(plan["features"]),
        "graph_rows": len(graph_rows), "global_baseline_rows": len(reference_rows),
        "community_baseline_rows": len(community_rows), "graph_scope": plan["graph_scope"],
        "graph_reference_overlap_count": plan["graph_reference_overlap_count"],
        "edge_count": graph.number_of_edges(), "community_count": len(set(partition.values())),
        "verification": {"row_index": verify_index, "before": before["before"], "after": after["before"], "exact_match": True},
        "warnings": plan["warnings"] + before["warnings"],
        "limitations": ["new_reference_version_not_historical_reproduction", "no_detector_fitted",
                        "no_security_rules_approved", "web_analysis_not_connected"],
    }
