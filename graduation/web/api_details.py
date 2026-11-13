"""Useful API details projected from existing evidence; no inference or retrieval."""


def confirmed_level(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.isdecimal() and int(value) > 0:
        return int(value)
    return None


def api_detail_fields(signature, doc=None, contract=None):
    # Class-level context has no confirmed method version. Do not use its level
    # for an unresolved overload, even in older/malformed stored interpretations.
    bound = doc if doc and doc.get("document_binding") in {
        "owner_parameters_return_verified", "documented_inherited_method",
    } else None
    explicit = contract if contract and contract.get("binding_status") == "owner_parameters_return_verified_against_reference" else None
    version = bound or explicit or {}
    added = confirmed_level(version.get("added_api"))
    deprecated = confirmed_level(version.get("deprecated_api"))
    requirement = (explicit or {}).get("permission_requirement", {})
    permission = requirement if requirement.get("status") == "explicit_statement" and requirement.get("permissions") else None
    return {"signature": signature, "added": added if added and added > 1 else None,
            "deprecated": deprecated, "permission": permission,
            "has_details": bool(signature or permission or deprecated or (added and added > 1))}
