"""Join exact API evidence to fixed-asset sensitivity, keeping review and facts separate."""

from graduation.core.api_knowledge import build_inventory, explain_sample
from graduation.core.analysis_explanation import explain_analysis
from graduation.core.drift_assets import FixedDriftAssets, content_hash
from graduation.core.group_review import approved_group_ids
from graduation.core.sensitivity import FeatureGroup, analyze_groups


def analyze_catalog_sample(values: list[float], features: list[str], assets: FixedDriftAssets,
                           catalog: dict, *, review: dict | None = None, preview_unreviewed: bool = False,
                           include_pending: bool = False,
                           repetitions: int = 100, seed: int = 42) -> dict:
    if type(preview_unreviewed) is not bool or type(include_pending) is not bool:
        raise ValueError("Preview and include_pending must be explicit booleans")
    if preview_unreviewed and include_pending:
        raise ValueError("Choose either development preview or pending-inclusive analysis")
    if preview_unreviewed and review is not None:
        raise ValueError("A review record cannot be combined with unreviewed preview mode")
    if tuple(features) != assets.features:
        raise ValueError("Input feature schema differs from fixed assets")
    inventory = build_inventory(features, catalog)
    approved = []
    excluded = {}
    if include_pending:
        if review is not None:
            approved = approved_group_ids(review, features, catalog, require_approved=False)
            for group in catalog["analysis_groups"]:
                if review["group_decisions"][group["id"]]["decision"] == "rejected":
                    excluded[group["id"]] = "group_rejected_in_local_record"
                elif any(review["evidence_decisions"][key]["decision"] == "rejected" for key in group["evidence_ids"]):
                    excluded[group["id"]] = "API_evidence_rejected_in_local_record"
        allowed = [group["id"] for group in catalog["analysis_groups"] if group["id"] not in excluded]
    elif preview_unreviewed:
        allowed = [group["id"] for group in catalog["analysis_groups"]]
    else:
        if review is None:
            raise ValueError("A human review record is required; unreviewed preview must be explicitly requested")
        allowed = approved_group_ids(review, features, catalog)
        approved = allowed
        excluded = {group["id"]: review["group_decisions"][group["id"]]["decision"]
                    for group in catalog["analysis_groups"] if group["id"] not in allowed}
    definitions = {group["id"]: group for group in catalog["analysis_groups"]}
    bindings = {row["evidence_id"]: row["feature_index"] for row in inventory["features"] if row["evidence_id"]}
    groups = []
    for group_id in allowed:
        members = definitions[group_id]["evidence_ids"]
        if any(member not in bindings for member in members):
            raise ValueError(f"Incomplete feature schema for group {group_id}; missing APIs must not be assumed absent")
        groups.append(FeatureGroup(group_id, tuple(bindings[member] for member in members)))

    result = analyze_groups(values, features, assets, groups, repetitions=repetitions, seed=seed)
    evidence = explain_sample(values, inventory, catalog)
    result.update(
        mode="catalog_group_sensitivity" if include_pending else "unreviewed_group_sensitivity_preview" if preview_unreviewed else "reviewed_group_sensitivity",
        security_rule_approval=("mixed_review_states" if approved and set(allowed) - set(approved)
                                else "local_review_record" if review is not None and not set(allowed) - set(approved)
                                else "pending_human_review"),
        catalog_version=catalog["catalog_version"], catalog_hash=inventory["catalog_hash"],
        review_hash=content_hash(review) if review is not None else None,
        review_record=review, review_identity_verified=False,
        web_publication_ready=False, knowledge=evidence,
        omitted_groups=[{"group_id": group_id, "reason": reason} for group_id, reason in excluded.items()],
    )
    if preview_unreviewed:
        result["warnings"].append("unreviewed_groups_development_preview_only")
    elif review is not None:
        result["warnings"].append("local_review_record_is_not_authenticated_identity")
    if include_pending and set(allowed) - set(approved):
        result["warnings"].append("pending_evidence_calculated_without_human_approval")
    active = {i for i, value in enumerate(values) if value > 0}
    active_graph = assets.graph.subgraph(active)
    isolated = [i for i in sorted(active) if assets.graph.degree[i] == 0]
    result["graph_context"] = {"active_isolated_feature_count": len(isolated),
                               "active_isolated_feature_indices": isolated,
                               "isolation_definition": "degree_zero_in_fixed_filtered_graph_not_API_absence"}
    for row in result["groups"]:
        definition = definitions[row["group_id"]]
        row.update(label=definition["label"], inclusion_basis=definition["inclusion_basis"],
                   exclusion_basis=definition["exclusion_basis"],
                   effective_review_status="approved_in_local_record" if row["group_id"] in approved else "pending_human_review",
                   evidence_ids=definition["evidence_ids"],
                   active_evidence_ids=[item["evidence_id"] for item in evidence["explanations"]
                                        if item["evidence_id"] in definition["evidence_ids"]])
        for item in row["removed_apis"]:
            index = item["feature_index"]
            item.update(fixed_graph_degree=assets.graph.degree[index], active_graph_degree=active_graph.degree[index],
                        isolated_in_fixed_graph=assets.graph.degree[index] == 0,
                        evidence_id=inventory["features"][index]["evidence_id"])
        removed_isolated = [item["feature_index"] for item in row["removed_apis"] if item["isolated_in_fixed_graph"]]
        row["graph_context"] = {
            "defined_isolated_feature_indices": [i for i in row["defined_feature_indices"] if assets.graph.degree[i] == 0],
            "removed_isolated_feature_indices": removed_isolated,
            "removed_isolated_feature_count": len(removed_isolated),
            "active_edges_removed": result["before"]["active_edge_count"] - row["after"]["active_edge_count"] if row["after"] else None,
        }
        row["warnings"] = ["removed_APIs_include_fixed_graph_isolates"] if removed_isolated else []
    result["analysis_explanation"] = explain_analysis(result, assets)
    return result
