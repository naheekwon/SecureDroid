"""Additional input sets backed by exact Android sections, not official MASTG mappings."""

from graduation.core.analysis_explanation import explain_analysis
from graduation.core.api_knowledge import schema_hash
from graduation.core.api_signatures import parse_api_signature
from graduation.core.official_security import object_hash
from graduation.core.sensitivity import FeatureGroup, analyze_groups


def analyze_documented_functions(values, features, assets, snapshot, *, repetitions=100, seed=42):
    catalog = snapshot["catalog"]
    rules, methods = catalog["function_rules"], catalog["android_methods"]
    if (rules.get("schema_version") != 1 or rules.get("origin") != "project_rule"
            or rules.get("review_status") != "pending_human_review"
            or snapshot["audit"]["feature_schema_hash"] != schema_hash(features)):
        raise ValueError("Unsupported function rule review state or feature schema")
    indices = {signature: index for index, signature in enumerate(features)}
    groups = []
    for rule in rules["groups"]:
        members = []
        for signature in rule["signatures"]:
            binding = methods.get(signature)
            if (signature not in indices or not binding or binding.get("signature") != signature
                    or binding.get("binding_status") != "owner_parameters_return_verified_against_reference"):
                raise ValueError("Function requires an exact Android method contract")
            members.append(indices[signature])
        groups.append(FeatureGroup(rule["id"], tuple(members)))
    result = analyze_groups(values, features, assets, groups, repetitions=repetitions, seed=seed)
    by_id = {rule["id"]: rule for rule in rules["groups"]}
    all_indices = {index for group in groups for index in group.feature_indices}
    for group in result["groups"]:
        rule = by_id[group["group_id"]]
        all_indices.update(group["defined_feature_indices"])
        group.update(label=rule["label"], inclusion_basis=rule["inclusion_basis"], exclusion_basis=rule["exclusion_basis"],
                     checks=rule["checks"], security_interpretation=rule["interpretation"],
                     review_status=rules["review_status"], origin="project_rule")
        group["method_contracts"] = [methods[s] for s in rule["signatures"]]
        group["observed_methods"] = sorted({parse_api_signature(a["signature"]).owner.rsplit(".", 1)[-1] + "." +
                                            parse_api_signature(a["signature"]).method for a in group["removed_apis"]})
        group["check_candidates"] = sorted({match["test_id"] for index in group["removed_feature_indices"]
            for match in snapshot["audit"]["features"][index]["matches"]
            if match["level"] in {"exact_signature", "qualified_method_candidate", "class_and_method_candidate"}
            and match["test_status"] not in {"deprecated", "retired", "replaced"}})
    active = {i for i, value in enumerate(values) if value > 0}
    result["knowledge"] = {"schema_feature_count": len(features), "source_matched_schema_count": len(all_indices),
                           "active_feature_count": len(active), "explained_active_feature_count": len(active & all_indices),
                           "unreviewed_active_feature_count": len(active & all_indices)}
    result["analysis_explanation"] = explain_analysis(result, assets)
    result.update(rule_version=rules["version"], rule_hash=object_hash(rules), review_status=rules["review_status"],
                  snapshot_id=snapshot["manifest"]["manifest_hash"],
                  connection_scope="Android_contracts_exact_MASTG_links_remain_candidates")
    return result
