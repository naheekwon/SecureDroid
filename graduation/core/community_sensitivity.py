"""Removal of active members of the stored partition, separate from function rules."""

from collections import Counter, defaultdict
import math

from graduation.core.api_signatures import parse_api_signature
from graduation.core.sensitivity import FeatureGroup, analyze_groups


VERSION = "fixed-community-removal-v1"


def graph_summary(assets):
    sizes = Counter(assets.partition.values())
    return {"node_count": len(assets.features), "edge_count": assets.graph.number_of_edges(),
            "community_count": len(sizes), "isolated_node_count": sum(assets.graph.degree[i] == 0 for i in assets.graph),
            "singleton_community_count": sum(size == 1 for size in sizes.values()),
            "multi_node_community_count": sum(size > 1 for size in sizes.values()),
            "community_sizes": [{"community_id": cid, "size": size} for cid, size in sorted(sizes.items())]}


def analyze_communities(values, features, assets):
    analyze_groups(values, features, assets, [], repetitions=0)
    members = defaultdict(list)
    for index, cid in assets.partition.items():
        members[cid].append(index)
    # Every observed community is scored; this is not a selection of semantic groups.
    active_ids = {assets.partition[i] for i, value in enumerate(values) if value > 0}
    groups = [FeatureGroup(f"community-{cid}", tuple(sorted(members[cid]))) for cid in sorted(active_ids)]
    result = analyze_groups(values, features, assets, groups, repetitions=0)
    result.update(version=VERSION, mode="fixed_partition_community_removal", graph=graph_summary(assets),
                  ranking_basis="absolute_delta_signed_not_additive_contribution_or_risk",
                  comparison_policy="not_run_for_community_removal", inactive_community_count=len(members) - len(active_ids))
    active = {i for i, value in enumerate(values) if value > 0}
    subgraph = assets.graph.subgraph(active)
    for row in result["groups"]:
        cid = assets.partition[row["defined_feature_indices"][0]]
        row.update(community_id=cid, member_count=len(members[cid]),
                   active_count=len(row["removed_feature_indices"]),
                   kind="isolated_singleton" if len(members[cid]) == 1 and assets.graph.degree[members[cid][0]] == 0
                   else "singleton" if len(members[cid]) == 1 else "multi_node",
                   active_internal_edges=subgraph.subgraph(row["removed_feature_indices"]).number_of_edges(),
                   rank=None, tie_count=0)
        for api in row["removed_apis"]:
            parsed = parse_api_signature(api["signature"])
            index = api["feature_index"]
            api.update(display_name=parsed.owner.rsplit(".", 1)[-1] + "." + parsed.method,
                       fixed_degree=assets.graph.degree[index], active_degree=subgraph.degree[index])
        row["representative_apis"] = sorted(row["removed_apis"], key=lambda api: (-api["active_degree"], -api["fixed_degree"], api["feature_index"]))[:3]
    scored = [row for row in result["groups"] if row["change"] is not None]
    for row in scored:
        magnitude = abs(row["change"]["delta_signed"])
        peers = [abs(other["change"]["delta_signed"]) for other in scored]
        equal = lambda value: math.isclose(value, magnitude, rel_tol=1e-10, abs_tol=1e-12)
        row["rank"] = 1 + sum(value > magnitude and not equal(value) for value in peers)
        row["tie_count"] = sum(equal(value) for value in peers)
    result["groups"].sort(key=lambda row: (row["rank"] is None, row["rank"] or 0, row["community_id"]))
    result["active_community_count"] = len(result["groups"])
    result["active_isolated_community_count"] = sum(row["kind"] == "isolated_singleton" for row in result["groups"])
    return result


def attach_community_analysis(result, values, features, assets):
    """Store evidence references scoped to observed members, never infer a community's function."""
    communities = analyze_communities(values, features, assets)
    if communities["before"] != result["before"] or communities["input_hash"] != result["input_hash"]:
        raise ValueError("Community calculation differs from original input or fixed assets")
    from graduation.core.official_security import LABELS, LEVELS
    official = result.get("official_security", {})
    functions = [(group, "location") for group in result["groups"]]
    functions += [(group, "documented") for group in result.get("documented_functions", {}).get("groups", [])]
    for community in communities["groups"]:
        observed = set(community["removed_feature_indices"])
        community["function_evidence"] = []
        for group, kind in functions:
            intersection = observed.intersection(group["removed_feature_indices"])
            if intersection:
                community["function_evidence"].append({"group_id": group["group_id"], "kind": kind,
                    "label": group["label"], "feature_indices": sorted(intersection),
                    "review_status": group.get("effective_review_status", group.get("review_status")),
                    "scope": "observed_members_only_not_whole_community_label"})
        known = {i for entry in community["function_evidence"] for i in entry["feature_indices"]}
        community["documented_active_count"] = len(known)
        community["undocumented_active_count"] = len(observed - known)
        community["check_candidates"] = []
        for check in official.get("recommendations", []):
            matches = [match for match in check["matches"] if match["feature_index"] in observed]
            if not matches:
                continue
            best = min((match["level"] for match in matches), key=LEVELS.index)
            community["check_candidates"].append({"test_id": check["test_id"], "title": check["title"],
                "matches": matches, "best_match": best, "match_label": LABELS[best],
                "required_app_evidence": check["required_app_evidence"],
                "official_source": check["official_test"]["provenance"],
                "tier": "method_candidate" if LEVELS.index(best) <= 2 else "broad_candidate",
                "test_status": "not_run", "application_conditions": "not_verified"})
        community["project_contexts"] = [{"context_index": index,
            "feature_indices": sorted(observed.intersection(context["observed_feature_indices"]))}
            for index, context in enumerate(official.get("project_contexts", []))
            if observed.intersection(context["observed_feature_indices"])]
    result["community_analysis"] = communities

