"""Functional grouping from verified declarations; never a security rule by itself."""

from graduation.core.api_signatures import parse_api_signature


def classify(signature, binding, policy):
    api = parse_api_signature(signature)
    owner = binding['declared_owner'] if binding else api.owner.replace('$', '.')
    chosen = None
    if binding:
        chosen = next((s for s in policy['selectors'] if owner in s['owners'] and api.method in s['methods']), None)
    family_id = chosen['function_id'] if chosen else policy['owners'].get(owner)
    family = policy['families'].get(family_id)
    if not family:
        return None
    fact = chosen.get('facts', {}).get(api.method) if chosen else None
    return {'function_id': family_id, 'function': family['label'],
            'function_summary': family['summary'], 'security_mapping': family['security_mapping'],
            'fact': fact or family['summary'],
            'function_scope': 'verified_method_family' if binding else 'qualified_class_context',
            'fact_origin': 'project_summary_of_official_document'}


def matches_selector(signature, binding, selector):
    if not binding:
        return False
    api = parse_api_signature(signature)
    return binding['declared_owner'] in selector['owners'] and api.method in selector['methods']
