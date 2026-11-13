"""Versioned, fixed inputs for drift scoring; importing does not run research."""

from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
from numbers import Real
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import networkx as nx

from auto_xai_layer import CommunityDriftBaseline, DriftBaseline
from graduation.core.api_knowledge import schema_hash
from graduation.core.paths import ARTIFACTS_DIR, RESEARCH_ROOT


def content_hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def finite_number(value: object) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def _freeze_json(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(item) for item in value)
    return value


def _plain_json(value):
    if isinstance(value, Mapping):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain_json(item) for item in value]
    return value


@dataclass(frozen=True)
class FixedDriftAssets:
    analysis_version: str
    features: tuple[str, ...]
    graph: nx.Graph
    partition: Mapping[int, int]
    baseline: DriftBaseline
    weights: tuple[float, float, float]
    source_kind: str
    community_baseline: CommunityDriftBaseline | None = None
    provenance: Mapping = field(default_factory=dict)
    degree_centrality: Mapping[int, float] = field(init=False)
    scorer_sha256: str = field(init=False)

    def __post_init__(self):
        if not isinstance(self.analysis_version, str) or not self.analysis_version.strip():
            raise ValueError("An analysis version is required")
        if self.source_kind not in {"synthetic_fixture", "reference_dataset"}:
            raise ValueError("Unknown asset source kind")
        features = tuple(self.features)
        if not features or any(not isinstance(name, str) or not name.strip() for name in features):
            raise ValueError("Features must be nonempty strings")
        if len(features) != len(set(features)):
            raise ValueError("Duplicate features")
        expected = set(range(len(features)))
        if self.graph.is_directed() or self.graph.is_multigraph() or nx.number_of_selfloops(self.graph):
            raise ValueError("Expected a simple undirected graph without self-loops")
        if set(self.graph) != expected or any(type(node) is not int for node in self.graph):
            raise ValueError("Graph must cover every feature index, including isolated nodes")
        if set(self.partition) != expected or any(type(key) is not int for key in self.partition):
            raise ValueError("A full partition in feature order is required")
        if any(type(cid) is not int or cid < 0 for cid in self.partition.values()):
            raise ValueError("Invalid community labels")
        graph = nx.Graph()
        graph.add_nodes_from(range(len(features)))
        for u, v, data in self.graph.edges(data=True):
            weight = data.get("weight")
            if not finite_number(weight) or weight <= 0:
                raise ValueError("Every stored PPMI edge needs a finite positive weight")
            graph.add_edge(u, v, weight=float(weight))
        if not isinstance(self.baseline, DriftBaseline):
            raise ValueError("Expected the research DriftBaseline type")
        for name, value in asdict(self.baseline).items():
            if not finite_number(value) or (name.endswith("_std") and value <= 0):
                raise ValueError("Baseline means must be finite and standard deviations positive")
        weights = tuple(self.weights)
        if (len(weights) != 3 or any(not finite_number(w) or w < 0 for w in weights)
                or not math.isfinite(sum(weights)) or sum(weights) <= 0):
            raise ValueError("Three finite nonnegative metric weights are required")
        object.__setattr__(self, "features", features)
        object.__setattr__(self, "weights", tuple(float(w) for w in weights))
        object.__setattr__(self, "graph", nx.freeze(graph))
        object.__setattr__(self, "partition", MappingProxyType(dict(self.partition)))
        object.__setattr__(self, "degree_centrality", MappingProxyType(nx.degree_centrality(graph)))
        object.__setattr__(self, "scorer_sha256", hashlib.sha256((RESEARCH_ROOT / "auto_xai_layer.py").read_bytes()).hexdigest())
        provenance = json.loads(json.dumps(_plain_json(self.provenance), allow_nan=False))
        if not isinstance(provenance, dict):
            raise ValueError("Provenance must be a JSON object")
        object.__setattr__(self, "provenance", _freeze_json(provenance))
        if self.community_baseline is not None:
            community = self.community_baseline
            if not finite_number(community.default_std) or community.default_std <= 0:
                raise ValueError("Community baseline default standard deviation must be positive")
            if set(community.stats) != set(self.partition.values()) or any(type(cid) is not int for cid in community.stats):
                raise ValueError("Community baseline must cover the full partition")
            keys = {f"{metric}_k_{suffix}" for metric in ("H", "R", "C") for suffix in ("mean", "std")}
            for stats in community.stats.values():
                if set(stats) != keys or any(not finite_number(v) or (k.endswith("_std") and v <= 0)
                                            for k, v in stats.items()):
                    raise ValueError("Invalid community baseline statistics")
            frozen_stats = MappingProxyType({cid: MappingProxyType(dict(stats)) for cid, stats in community.stats.items()})
            object.__setattr__(self, "community_baseline", CommunityDriftBaseline(frozen_stats, community.default_std))

    def to_dict(self) -> dict:
        payload = {
            "schema_version": 1,
            "analysis_version": self.analysis_version,
            "source_kind": self.source_kind,
            "score_definition": "auto_xai_layer.signed_drift_score",
            "scorer_sha256": self.scorer_sha256,
            "feature_schema_hash": schema_hash(list(self.features)),
            "features": list(self.features),
            "edges": sorted([min(u, v), max(u, v), data["weight"]]
                            for u, v, data in self.graph.edges(data=True)),
            "partition": [self.partition[i] for i in range(len(self.features))],
            "degree_centrality": [self.degree_centrality[i] for i in range(len(self.features))],
            "baseline": asdict(self.baseline),
            "weights": list(self.weights),
        }
        if self.provenance:
            payload["provenance"] = _plain_json(self.provenance)
        if self.community_baseline is not None:
            payload["community_baseline"] = {
                "default_std": self.community_baseline.default_std,
                "rows": [{"community_id": cid, **stats} for cid, stats in sorted(self.community_baseline.stats.items())],
            }
        return {**payload, "asset_hash": content_hash(payload)}

    @classmethod
    def from_dict(cls, document: dict) -> "FixedDriftAssets":
        payload = {key: value for key, value in document.items() if key != "asset_hash"}
        if document.get("asset_hash") != content_hash(payload):
            raise ValueError("Asset checksum mismatch")
        if payload.get("schema_version") != 1 or payload.get("score_definition") != "auto_xai_layer.signed_drift_score":
            raise ValueError("Unsupported drift asset format")
        features = payload["features"]
        if payload["feature_schema_hash"] != schema_hash(features):
            raise ValueError("Feature schema checksum mismatch")
        graph = nx.Graph()
        graph.add_nodes_from(range(len(features)))
        for edge in payload["edges"]:
            if len(edge) != 3:
                raise ValueError("Invalid stored edge")
            u, v, weight = edge
            if graph.has_edge(u, v):
                raise ValueError("Duplicate stored edge")
            graph.add_edge(u, v, weight=weight)
        community = None
        if "community_baseline" in payload:
            stored = payload["community_baseline"]
            stats = {}
            for row in stored["rows"]:
                cid = row["community_id"]
                if type(cid) is not int or cid in stats:
                    raise ValueError("Invalid or duplicate stored community label")
                stats[cid] = {key: value for key, value in row.items() if key != "community_id"}
            community = CommunityDriftBaseline(stats, stored["default_std"])
        assets = cls(payload["analysis_version"], tuple(features), graph,
                     dict(enumerate(payload["partition"])), DriftBaseline(**payload["baseline"]),
                     tuple(payload["weights"]), payload["source_kind"],
                     community_baseline=community, provenance=payload.get("provenance", {}))
        if payload.get("scorer_sha256") != assets.scorer_sha256:
            raise ValueError("Research scoring source differs from this asset version")
        if payload["degree_centrality"] != [assets.degree_centrality[i] for i in range(len(features))]:
            raise ValueError("Stored centrality differs from the full fixed graph")
        return assets


def save_assets(assets: FixedDriftAssets, path: Path) -> None:
    destination = path.resolve()
    if not destination.is_relative_to(ARTIFACTS_DIR.resolve()):
        raise ValueError("New assets must be saved inside graduation/artifacts")
    encoded = json.dumps(assets.to_dict(), indent=2, allow_nan=False) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(encoded)


def load_assets(path: Path) -> FixedDriftAssets:
    return FixedDriftAssets.from_dict(json.loads(path.read_text(encoding="utf-8")))
