"""Read-only explanation of evidence already selected by the v2 retriever.

Not another selector, confidence estimate, or minimal-support search. Candidate
logs are development data; the existing UI uses the same matches and excerpts.
"""
from copy import deepcopy

VERSION = 'recommendation-trace-v1'


def explain_selected(check, engine):
    root = check['target'].removeprefix('retrieval:')
    supports = []
    for match in check['matches']:
        signature = match['signature']
        retrieved = engine._retrieve_api(signature)
        selected = retrieved['selected']
        if not selected or selected['document'] != root:
            raise ValueError('Explanation differs from selected evidence')
        supports.append({
            'feature_index': match['feature_index'], 'signature': signature,
            'android_purpose': deepcopy(match['api_quote']),
            'android_url': match['api_document_url'],
            'query': retrieved['query'],
            'search_hit_documents': retrieved['hit_documents'],
            'selected_evidence': deepcopy(selected),
            'derived_facets': deepcopy(engine.index['apis'][signature]['primary_facets']),
        })
    return {
        'version': VERSION, 'check_id': check['id'], 'root_document': root,
        'support_definition': 'All observed APIs whose final per-API candidate selected this root; not a minimal set.',
        'supports': supports,
        'sources': [{'id': r['id'], 'url': r['url'], 'quote': deepcopy(r['quote']),
                     'condition_quote': deepcopy(r.get('condition_quote')),
                     'relation_origin': r['relation_origin'],
                     'official_relation': deepcopy(r.get('official_relation'))}
                    for r in check['references']],
        'fixed_dependencies': {
            'engine': engine.engine_version, 'index_hash': engine.index['index_hash'],
            'policy_hash': engine.index['policy_hash'],
            'api_binding_and_purpose': 'Pinned Android method binding and primary purpose; facets derived per remaining API.',
            'candidate_selection': 'Per-API mention/context gates and candidate priority; one root per API, merged by root ID.',
            'related_documents': 'Published edges plus scope gates; maximum document count in pinned policy.',
            'other_observed_api_context_required': False,
            'context_scope': 'v2 implementation selects each API independently; related source scope uses the root supporters.',
        },
        'unconfirmed_conditions': check['condition'],
        'application_status': check['application_status'],
    }
