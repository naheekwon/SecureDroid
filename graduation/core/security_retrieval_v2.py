"""Evidence-first retrieval, independent of the nine optional ranking facets.

Candidate v16 adds explicitly source-verified functional links as a fallback.
These are project-authored conditions, not publisher-provided API mappings.
No LLM, app-behaviour assertion, or sample/CID rules.
Body/metadata mentions are candidates, not exact overload/application findings.
The v1 engine/index remains executable for reproducible comparisons.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from graduation.core.api_signatures import parse_api_signature
from graduation.core.android_purpose import (
    extract as extract_purpose, method_structure, POLICY as PURPOSE_POLICY,
)
from graduation.core.official_security import object_hash
from graduation.core.security_meaning import FAMILIES
from graduation.core.security_retrieval import (
    SecurityRetriever, EXACT_BINDINGS, matches, normalize, quote_from, tokens,
)

ENGINE = 'official-evidence-retrieval-v2'
POLICY = {
    'version': 'evidence-gates-2026-11-04-v2.5',
    'description': 'Project evidence/condition gates. Facets rank/expand; direct contextual evidence does not require a facet.',
    'minimum_unqualified_method_length': 8,
    'common_methods': ['get', 'set', 'read', 'write', 'send', 'close', 'open', 'start', 'stop', 'run', 'load', 'getName', 'getType', 'getValue', 'toString'],
    'generic_types': ['String', 'Object', 'Class', 'List', 'Map', 'Set', 'Bundle', 'Context', 'Activity', 'View', 'Throwable', 'Exception'],
    'support_sections': ['Overview', 'Description', 'Observation', 'Modes of Introduction', 'Evaluation', 'Steps', 'Control'],
    'transport_actions': r'^(?:Sends?\b|Receives?\b|Connects?\b|Accepts?\b|Listens? for a connection)',
    'additional_contexts': [
        {'title': r'native code.{0,30}webviews|native bridge|javascript bridge', 'api': r'^(?:Injects?|Adds?|Registers?).{0,80}(?:Java object|JavaScript interface|bridge)'},
        {'title': r'WebViews?.{0,55}(?:local resources|file|content provider)', 'api': r'file|content provider|local resource'},
        {'title': r'undeclared|privacy declaration|privacy policy', 'api': r'privacy declaration|privacy policy|personal information'},
        {'title': r'hook detection|anti.hook|runtime integrity|root detection|tamper', 'api': r'hook detection|instrumentation detection|runtime integrity|root detection|tamper'},
    ],
    'semantic_test_requires_direct_mention': True,
    'bare_method_requires_code_context': True,
    'quote_policy': 'exact_original_offsets_with_separate_readable_condition_excerpt',
    'relation_stop_words': ['network', 'permission', 'security', 'sensitive', 'information', 'data', 'control', 'access', 'improper', 'use', 'code', 'application', 'communication', 'channel', 'resource', 'content', 'web', 'view', 'java', 'object', 'method', 'used', 'using'],
}

# Keep the audited v2.5 policy executable for archived indexes. The final
# maintenance policy tightens transport inference; it does not add a selector.
FINAL_POLICY = {
    **deepcopy(POLICY),
    'version': 'evidence-gates-2026-11-08-v2.6',
    'transport_actions': r'^(?:Sends?\b|Receives?\b)',
    'maintenance': 'Connection setup/acceptance alone does not support a cleartext-transfer check.',
    'additional_contexts': [*deepcopy(POLICY['additional_contexts']),
        {'title': r'key access|key.{0,25}restrict', 'api': r'authoriz|authenticat|restrict|access|unlock|validity'},
        {'title': r'key rotation', 'api': r'rotat|renew|expir|validity'},
        {'title': r'keys? stored|key storage', 'api': r'stor|keystore|keychain|persist'},
        {'title': r'key generation', 'api': r'generat.{0,40}key|key.{0,40}generat'},
        {'title': r'cryptographic signature', 'api': r'\bsign(?:s|ing|ature)?\b|verif'},
        {'title': r'payload encryption', 'api': r'payload|network|transmi'},
    ],
}

# Candidate-only maintenance. Archived policies never consult successor evidence.
SUCCESSOR_POLICY = {
    **deepcopy(FINAL_POLICY),
    'version': 'evidence-gates-2026-11-08-v2.7-candidate',
    'successor_evidence': 'Exact bound method anchor in a deprecated official test, publisher covered_by relation, and explicit code mention in its active successor; project inference, not overload confirmation.',
}

CONDITIONAL_POLICY = {
    **deepcopy(SUCCESSOR_POLICY),
    'version': 'evidence-gates-2026-11-08-v2.8-candidate',
    'functional_evidence': 'Exact signatures and verified source spans; project-authored conditional questions; existing admissible roots first.',
}


def exact_quote(body, start, end, limit=38):
    while start < end and body[start].isspace():
        start += 1
    words = list(re.finditer(r'\S+', body[start:end]))
    stop = start + words[limit-1].end() if len(words) > limit else end
    return {'text': body[start:stop], 'start': start, 'end': stop, 'truncated': stop < end}


def purpose_quote(body):
    return extract_purpose(body)['quote']


def upgrade_index(source, output, android_source_root=None):
    old = SecurityRetriever.load(source)
    if old.index['engine'] not in {'official-passage-retrieval-v1', ENGINE}:
        raise ValueError('Upgrade requires a preserved local retrieval index')
    index = deepcopy(old.index)
    index.update(engine=ENGINE, built_at=datetime.now(timezone.utc).isoformat(),
                 parent_index_hash=old.index['index_hash'])
    index.setdefault('baseline_index_hash', old.index['index_hash'])
    index['policy']['evidence'] = POLICY
    index['policy']['purpose_extraction'] = PURPOSE_POLICY
    index['policy_hash'] = object_hash(index['policy'])
    structures = method_structure(index['apis'], android_source_root)
    for signature, doc in index['apis'].items():
        extraction = extract_purpose(doc['body'], structures.get(signature)) if doc['binding'] in EXACT_BINDINGS else {
            'quote': {'text': '', 'start': 0, 'end': 0, 'truncated': False},
            'status': 'method_binding_unconfirmed', 'version': PURPOSE_POLICY['version'], 'usage_notices': [],
        }
        doc['primary_extraction'] = {k: v for k, v in extraction.items() if k != 'quote'}
        doc['primary_quote'] = extraction['quote']
        doc['primary_operation'] = normalize(doc['primary_quote']['text'])
        # Old facets are retained for comparison. These assist ranking only.
        doc['primary_facets'] = {key: matches(doc['primary_operation'], spec['api_patterns'])
                                 for key, spec in index['policy']['topics'].items()
                                 if matches(doc['primary_operation'], spec['api_patterns'])
                                 and not matches(doc['primary_operation'], spec.get('exclude_api_patterns', []))}
    index.pop('index_hash')
    index['index_hash'] = object_hash(index)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(index, stream, ensure_ascii=False, separators=(',', ':'))
    return index


class EvidenceRetriever(SecurityRetriever):
    engine_version = ENGINE

    def __init__(self, index):
        super().__init__(index)
        self.evidence_policy = index['policy'].get('evidence')
        if self.evidence_policy not in (POLICY, FINAL_POLICY, SUCCESSOR_POLICY, CONDITIONAL_POLICY):
            raise ValueError('Evidence policy differs from engine; build a new pinned index')
        self._api_candidates = {}

    def _body_mention(self, signature, record):
        """Resolve body mentions using bound owner/parameters and source context.

        Short method names alone, simple class tokens, or other packages never
        establish a qualified match. Body names do NOT resolve overloads.
        """
        doc = self.index['apis'].get(signature, {})
        api = parse_api_signature(signature)
        bound = parse_api_signature(doc.get('documented_signature', signature))
        if api.method.startswith('<'):
            return None
        base = super().direct_match(signature, record)
        # Class-only match must not mask a stronger body mention.
        if base and base['level'] in {'exact_signature', 'qualified_method_candidate', 'documented_method_anchor'}:
            return base
        if api.method not in record['body']:
            return None
        owners = {api.owner, bound.owner}
        # Android official class links resolve short names even where no method
        # anchor exists. Do not resolve names using a different package's URL.
        paths = {unquote(urlsplit(u).path).removeprefix('/reference/').removeprefix('kotlin/').rstrip('/') for u in record['android_links']}
        linked_owners = {o for o in owners if o.replace('.', '/') in paths}
        for unit in self.by_document[record['id']]:
            if unit['section'] not in POLICY['support_sections']:
                continue
            text = record['body'][unit['start']:unit['end']]
            # URL path segments such as /views/layout/ are not API mentions.
            # Mask, don't remove, to retain exact original evidence offsets.
            text = re.sub(r'https?://[^\s<>\]]+', lambda m: ' ' * len(m.group()), text)
            for owner in sorted(owners):
                simple = owner.rsplit('.', 1)[-1].replace('$', '.')
                qualified = re.search(r'(?<![\w.])' + re.escape(owner + '.' + api.method) + r'\b', text)
                short = re.search(r'(?<![\w.])' + re.escape(simple + '.' + api.method) + r'\b', text)
                method = re.search(r'(?<!\w)' + re.escape(api.method) + r'\b', text)
                code_context = bool(method and re.search(r'`[^`\n]*\b' + re.escape(api.method) + r'\b[^`\n]*`|\b' + re.escape(api.method) + r'\s*\(', text))
                android_context = record.get('platform') == 'android' or '/android/' in record['source_url'] or bool(re.search(r'\bAndroid\b', record['body']))
                owner_context = owner in linked_owners or (owner.startswith('android.') and android_context and short)
                if qualified or short and owner_context:
                    m = qualified or short
                    return {'type': 'official_api_mention', 'level': 'qualified_body_method_candidate',
                            'tokens': [m.group()], 'overload_confirmed': False,
                            'pointer': 'body.' + unit['section'],
                            'quote': exact_quote(record['body'], unit['start']+m.start(), unit['start']+m.end()),
                            'support_passage': unit['id']}
                # Distinctive unqualified method plus a non-generic declared
                # parameter type in the SAME paragraph (e.g. Intent dispatch).
                types = [t.rsplit('.', 1)[-1].replace('[]', '') for t in api.parameter_types if '.' in t]
                contextual = [t for t in types if t not in POLICY['generic_types'] and re.search(r'\b' + re.escape(t) + r'\b', text)]
                if method and code_context and len(api.method) >= POLICY['minimum_unqualified_method_length'] and api.method not in POLICY['common_methods'] and contextual and android_context and owner.startswith('android.'):
                    return {'type': 'official_api_mention', 'level': 'contextual_method_candidate',
                            'tokens': [method.group(), *contextual], 'overload_confirmed': False,
                            'pointer': 'body.' + unit['section'], 'support_passage': unit['id'],
                            'quote': exact_quote(record['body'], unit['start']+method.start(), unit['start']+method.end())}
                # A link to the fully qualified owner + a distinctive method in
                # prose supports a method candidate, never its overload.
                if method and code_context and owner in linked_owners and api.method not in POLICY['common_methods']:
                    return {'type': 'official_api_mention', 'level': 'owner_link_method_candidate',
                            'tokens': [owner, method.group()], 'overload_confirmed': False,
                            'pointer': 'body.' + unit['section'], 'support_passage': unit['id'],
                            'quote': exact_quote(record['body'], unit['start']+method.start(), unit['start']+method.end())}
        if self.evidence_policy in (SUCCESSOR_POLICY, CONDITIONAL_POLICY):
            # This derived mapping was built from pinned official originals,
            # not from sample IDs, community IDs or bare method-name matching.
            evidence = self.index.get('successor_method_evidence', {}).get(signature, {}).get(record['id'])
            if evidence and doc.get('binding') in EXACT_BINDINGS and record['eligible']:
                q = evidence['quote']
                if q['text'] == record['body'][q['start']:q['end']]:
                    return deepcopy(evidence)
        return None

    def _condition_quote(self, record):
        for title in ['Evaluation', 'Overview', 'Description']:
            section = record.get('sections', {}).get(title)
            if section:
                start = record['body'].find(section)
                if start >= 0:
                    if title == 'Evaluation':
                        end = re.search(r'\n\*\*|\n!!!|\nNote that', section)
                        return exact_quote(record['body'], start, start + (end.start() if end else len(section)), 96)
                    q = quote_from(section)
                    q.update(start=q['start']+start, end=q['end']+start)
                    return q
        return quote_from(record['body'])

    def _candidate(self, signature, record, score):
        doc = self.index['apis'].get(signature)
        mention = self._body_mention(signature, record)
        shared = set(doc.get('primary_facets', {})) & set(record['title_facets']) if doc else set()
        reason = None
        if not doc or doc['binding'] not in EXACT_BINDINGS:
            reason = 'method_binding_unconfirmed'
        elif not record['eligible']:
            reason = 'inactive_or_empty_document'
        elif not mention and not shared:
            reason = 'no_supported_api_relation'
        elif record['kind'] == 'attack_mobile':
            reason = 'attack_context_needs_behavior_evidence'
        elif str(record.get('platform', '')).lower() == 'ios':
            reason = 'other_platform'
        else:
            missing = [c['title'] for c in [*self.policy.get('required_contexts', []), *self.evidence_policy['additional_contexts']]
                       if re.search(c['title'], record['title'], re.I) and not re.search(c['api'], doc['primary_operation'], re.I)]
            if missing:
                reason = 'specific_document_context_not_supported'
            elif 'transport' in record['title_facets'] and not re.search(self.evidence_policy['transport_actions'], doc['primary_operation'], re.I):
                reason = 'auxiliary_operation_not_transport'
            elif not mention and record['kind'] == 'mastg':
                reason = 'test_method_context_unconfirmed'
        condition = self._condition_quote(record)
        if reason is None and (not condition['text'] or record['kind'] not in {'mastg', 'maswe', 'masvs', 'cwe'}):
            reason = 'check_conditions_unavailable'
        functional = None
        if reason and self.evidence_policy == CONDITIONAL_POLICY:
            proof = self.index.get('conditional_function_evidence', {}).get(signature, {}).get(record['id'])
            if proof and doc and doc['binding'] in EXACT_BINDINGS and record['eligible'] and record['kind'] in {'mastg', 'maswe', 'masvs', 'cwe'}:
                # Never accept a proof against a different overload or a revised
                # source. Fail closed rather than widening a lexical filter.
                aq, sq = proof['api_quote'], proof['security_quote']
                if (proof['signature'] == signature and proof['binding'] == doc['binding']
                        and aq['text'] and doc['body'][aq['start']:aq['end']] == aq['text']
                        and sq['text'] and record['body'][sq['start']:sq['end']] == sq['text']
                        and proof['api_body_hash'] == object_hash(doc['body'])
                        and proof['security_body_hash'] == object_hash(record['body'])):
                    functional = deepcopy(proof)
                    reason, mention, condition = None, None, sq
        return {'signature': signature, 'document': record['id'], 'score': score,
                'decision': 'withheld' if reason else 'conditional_candidate',
                'reason': reason or (mention.get('type', 'official_api_mention') if mention else 'project_semantic_inference'),
                'direct_mention': mention, 'shared_facets': sorted(shared),
                'condition_quote': condition, **({'functional_link': functional} if functional else {})}

    def _retrieve_api(self, signature):
        with self.lock:
            cached = self._api_candidates.get(signature)
        if cached is not None:
            return deepcopy(cached)
        doc = self.index['apis'].get(signature)
        query = signature + (' ' + doc['documented_signature'] + ' ' + doc['primary_operation'] if doc else '')
        hits = self.search(query)
        ranks = {}
        for hit in hits:
            ranks[hit['document']] = max(ranks.get(hit['document'], 0), hit['score'])
        ids = set(ranks)
        if doc:
            for facet in doc['primary_facets']:
                ids.update(self.index['topic_documents'].get(facet, []))
        # Strong API mention lookup is independent of facets and BM25 truncation.
        ids.update(id for id, r in self.records.items() if self._body_mention(signature, r))
        if self.evidence_policy == CONDITIONAL_POLICY:
            ids.update(self.index.get('conditional_function_evidence', {}).get(signature, {}))
        trace = [self._candidate(signature, self.records[id], ranks.get(id, 0)) for id in sorted(ids)]
        candidates = [t for t in trace if t['decision'] == 'conditional_candidate']
        candidates.sort(key=lambda t: (bool(t.get('functional_link')), t['direct_mention'] is None,
                        {'mastg': 0, 'maswe': 1, 'masvs': 2, 'cwe': 3}.get(self.records[t['document']]['kind'], 4),
                        -t['score'], t['document']))
        if candidates:
            stage = 'recommended'
        elif not doc or doc['binding'] not in EXACT_BINDINGS:
            stage = 'method_binding_unconfirmed'
        elif not hits and not ids:
            stage = 'no_document_candidates'
        elif any(t['direct_mention'] or t['shared_facets'] for t in trace):
            stage = 'conditions_or_evidence_insufficient'
        else:
            stage = 'no_supported_api_relation'
        value = {'query': query, 'searched': True, 'hit_documents': sorted(ranks), 'trace': trace,
                 'stage': stage, 'selected': candidates[0] if candidates else None,
                 'facet_identified': bool(doc and doc['primary_facets'])}
        with self.lock:
            if len(self._api_candidates) >= 2048:
                self._api_candidates.pop(next(iter(self._api_candidates)))
            self._api_candidates[signature] = deepcopy(value)
        return value

    def _ref(self, id, relation, edge=None, evidence=None):
        record = self.records[id]
        q = self._condition_quote(record)
        if evidence and (evidence.get('direct_mention') or {}).get('support_passage') is not None:
            unit = self.units[evidence['direct_mention']['support_passage']]
            # Preserve a separate exact mention even if the short explanatory
            # quote ends before a long list of APIs.
            q = exact_quote(record['body'], unit['start'], unit['end'])
        if re.search(r'https?://|\]\(', q['text']):
            # The exact mention remains in matches.direct_mention. Show a
            # readable, separately verified condition excerpt, not a Markdown
            # URL as prose; never reconstruct or fabricate a quotation.
            condition = self._condition_quote(record)
            q = exact_quote(record['body'], condition['start'], condition['end'])
        unit = next((u for u in self.by_document[id] if u['start'] <= q['start'] < u['end']), None)
        reason = ('공식 문서가 명시한 관련 문서입니다. 이 관계는 앱의 약점 확인을 뜻하지 않습니다.' if edge else
                  '문서에 관측 API의 메서드 언급이 있고 클래스·문맥을 대조했습니다. 사용 조건은 추가 확인 대상입니다.' if relation == 'official_api_mention' else
                  '관측 API의 핵심 기능 설명과 보안 문서 주제를 연결한 프로젝트 추론입니다.')
        if evidence and (evidence.get('direct_mention') or {}).get('level') == 'publisher_successor_method_candidate':
            reason = '이전 공식 테스트의 정확한 API 링크와 공식 대체 관계를 새 테스트의 메서드 언급에 대조한 프로젝트 연결입니다. 새 문서만으로 오버로드나 앱의 보호 동작을 확인한 것은 아닙니다.'
        if evidence and evidence.get('functional_link'):
            q = deepcopy(evidence['functional_link']['security_quote'])
            reason = evidence['functional_link']['reason'] + ' 공식 API 설명과 보안 문서를 대조한 프로젝트의 조건부 연결입니다.'
        return {'id': id, 'family': FAMILIES[record['kind']], 'kind': record['kind'], 'title': record['title'],
                'url': record['url'], 'source_url': record['source_url'], 'available': True,
                'short_title': record['title'], 'body': record['body'], 'provenance': record['provenance'],
                'reason': reason, 'relation_origin': relation, 'official_relation': edge,
                'quote': q, 'condition_quote': (deepcopy(evidence['functional_link']['security_quote']) if evidence and evidence.get('functional_link') else self._condition_quote(record)),
                'section': unit['section'] if unit else 'Description', 'status': record['status']}

    def _relation_supported(self, record, root, support):
        # A publisher edge is real, but its entire target's scope need not apply
        # to the selected API. Keep broad controls as context, require a scoped
        # API/facet/technical-concept link for additional weakness definitions.
        if record['kind'] == 'masvs':
            return True
        for signature, *_ in support:
            operation = self.index['apis'][signature]['primary_operation']
            if any(re.search(c['title'], record['title'], re.I) and not re.search(c['api'], operation, re.I)
                   for c in [*self.policy.get('required_contexts', []), *self.evidence_policy['additional_contexts']]):
                continue
            candidate = self._candidate(signature, record, 0)
            if candidate['decision'] == 'conditional_candidate':
                return True
            if candidate['reason'] != 'no_supported_api_relation':
                continue
            def stems(text):
                return {t[:-1] if len(t)>4 and t.endswith('s') else t for t in tokens(text)}
            specific = (stems(operation) & stems(root['title']) & stems(record['title'])) - set(POLICY['relation_stop_words'])
            if specific:
                return True
        return False

    def _copy_for(self, record, evidence):
        """Presentation only. These templates do not admit/reject a candidate."""
        if evidence.get('functional_link'):
            p = evidence['functional_link']
            return p['title'], p['question'], p['condition'], p['artifacts']
        title = record['title'].lower()
        if self.evidence_policy in (SUCCESSOR_POLICY, CONDITIONAL_POLICY) and 'overlay attack protections' in title:
            return ('민감 화면의 터치 필터 적용 확인',
                    '관측된 터치 필터가 민감한 화면에 적용된다면, 다른 창에 가려진 터치를 처리하는 정책과 실제 반환 동작을 확인하세요. API 존재만으로 보호 적용 여부를 판단하지 않습니다.',
                    '민감 화면 여부·필터 재정의·반환값·가림 상태별 처리·대상 Android 버전은 미확인입니다. 문서의 메서드 언급은 오버로드 확인이 아닙니다.',
                    ['터치 필터 구현과 반환 분기', '민감한 View와 화면 설정', 'OS·target SDK와 허가된 오버레이 테스트'])
        if 'intent' in title and 'returned' in title:
            return ('외부 앱에서 돌려받는 데이터 검증 확인',
                    '관측 API가 외부 Intent 결과를 요청하거나 읽는 경로에 쓰인다면, 반환 URI·파일명·extras의 출처와 검증을 확인하세요. 반환값이 중요한 처리에 전달되는 경우에 적용합니다.',
                    '실제 결과 콜백, 외부 앱이 통제하는 반환값, 검증·사용 경로는 미확인입니다. ContentResolver 사용만으로 외부 Intent 결과라고 단정하지 않습니다.',
                    ['Intent 요청·결과 콜백 코드', 'URI·provider·파일명·extras 처리 코드', '허가된 반환값 테스트'])
        if 'intent' in title and 'internal' in title:
            return ('앱 내부 Intent의 수신 대상 제한 확인',
                    '관측된 Intent 전달이 앱 내부나 신뢰하는 컴포넌트를 위한 것이라면, 명시적인 수신 대상과 전달 제한을 확인하세요. 사용자가 선택하는 외부 공유 흐름과 구별합니다.',
                    '내부 전달 목적·component/package·필터·수신 권한과 실제 수신자는 미확인입니다.',
                    ['Intent 생성·전달 인자', 'Manifest·수신 필터·권한', '내부 전달과 외부 공유 경로'])
        if 'intent' in title:
            return ('Intent 수신 대상과 전달 정보 확인',
                    '관측된 Intent 전달 경로에서 수신 대상과 extras를 확인하세요. 암시적 Intent에 민감 정보가 있다면 다른 앱의 수신 가능성과 전달 제한을 점검합니다.',
                    'Intent의 실제 component/package·extras·receiverPermission, 사용자 선택에 따른 공유 여부는 미확인입니다.',
                    ['Intent 생성·전달 코드와 인자', 'Manifest·수신 앱 조건', '허가된 수신 테스트'])
        if 'url' in title and ('webview' in title or 'loading' in title):
            return ('WebView URL 처리와 허용 범위 확인',
                    '관측된 URL 처리 콜백의 반환값과 구현을 확인하세요. 외부 주소가 전달된다면 허용한 origin과 리소스 범위를 벗어나지 않는지 점검합니다.',
                    '콜백 구현·URL 출처·검증 조건은 미확인입니다. 보안 문서의 메서드 언급만으로 오버로드까지 확정하지 않습니다.',
                    ['WebViewClient 콜백 코드', 'URL·콘텐츠 공급 경로', 'OS·target SDK 정보'])
        if 'symmetric encryption' in title:
            modes = 'mode' in title
            return ('대칭 암호의 ' + ('모드·패딩' if modes else '알고리즘') + ' 확인',
                    '관측된 암호 API에 전달하는 transformation과 보호 데이터를 확인하세요. 대칭 암호를 민감 데이터 보호에 사용한다면 문서의 취약한 설정에 해당하는지 대조합니다.',
                    '알고리즘·모드·패딩 인자와 실제 암호 처리 목적은 미확인입니다. RSA 표기의 ECB를 대칭 블록 암호 ECB 사용으로 해석하지 않습니다.' if modes else '알고리즘 인자와 민감 데이터 보호 목적의 실제 사용은 미확인입니다.',
                    ['Cipher 생성·초기화·처리 코드와 인자', '키·알고리즘·모드 설정', '보호 데이터와 사용 목적'])
        if 'cleaning up' in title and 'webview' in title:
            return ('WebView 데이터 정리 범위와 시점 확인',
                    '정리 API가 관측됐지만 삭제 완료를 뜻하지는 않습니다. WebView에 민감 데이터가 남는다면 활성 저장 영역과 정리 인자·시점을 확인하세요.',
                    '민감 데이터·저장 설정·includeDiskFiles 값·종료 후 잔존 파일은 미확인입니다.',
                    ['WebView 저장·정리 코드와 인자', '앱 종료 전후 저장 영역', '허가된 데이터 잔존 테스트'])
        if 'ssl error' in title:
            return ('WebView 인증서 오류 처리 확인',
                    '인증서 오류 콜백의 구현을 확인하세요. 오류를 무시하고 연결을 계속하는 경로가 있다면 신뢰 검증이 우회되는지 점검합니다.',
                    '콜백 재정의·오류 종류·취소 또는 계속 진행 경로는 미확인입니다. 기본 처리와 실제 구현을 구별해야 합니다.',
                    ['인증서 오류 콜백 구현', '오류 처리 분기와 호출 인자', '허가된 인증서 오류 테스트'])
        if 'debugging' in title and 'webview' in title:
            return ('출시 앱의 WebView 디버깅 설정 확인',
                    '관측된 디버깅 설정 API의 인자와 빌드 조건을 확인하세요. 출시 빌드에서 디버깅이 활성화된다면 콘텐츠 접근 범위를 점검합니다.',
                    '설정값·실제 빌드 종류·OS 및 WebView 버전과 접근 가능성은 미확인입니다.',
                    ['설정 호출과 빌드 분기', '출시 빌드 설정', '허가된 디버깅 접근 테스트'])
        if 'logging' in title:
            spec = self.policy['topics']['logging']
            return spec['title'], spec['question'], spec['condition'], spec['artifacts']
        facets = evidence['shared_facets']
        if facets:
            spec = self.policy['topics'][facets[0]]
            return spec['title'], spec['question'], spec['condition'], spec['artifacts']
        return (record['title'] + ' — 적용 조건 확인',
                '이 문서가 직접 언급하는 관측 API의 사용 경로를 확인하세요. 아래 공식 근거의 적용 조건과 실제 호출 인자·처리 데이터를 대조합니다.',
                'API의 존재 외 실행·인자·권한 승인·데이터 흐름과 문서의 점검 조건은 미확인입니다.',
                ['관련 호출·구현 코드', 'Manifest·설정·버전', '허가된 실행 기록'])

    def _recommend(self, observed):
        trace, diagnostics, selected, unresolved = [], [], defaultdict(list), []
        for signature, fi, name in observed:
            r = self._retrieve_api(signature)
            trace.extend(r['trace'])
            diagnostics.append({k: deepcopy(r[k]) for k in ['query', 'searched', 'stage', 'facet_identified', 'hit_documents']} | {'signature': signature})
            if r['stage'] == 'method_binding_unconfirmed':
                unresolved.append({'signature': signature, 'feature_index': fi, 'reason': r['stage']})
            if r['selected']:
                selected[r['selected']['document']].append((signature, fi, name, r['selected']))
        checks = []
        for id, support in sorted(selected.items()):
            record = self.records[id]
            ms = []
            for sig, fi, name, evidence in support:
                doc = self.index['apis'][sig]
                ms.append({'signature': sig, 'feature_index': fi, 'display_name': name,
                           'api_document_url': doc['url'], 'api_binding': doc['binding'],
                           'api_quote': doc['primary_quote'], 'matched_concepts': evidence['shared_facets'],
                           'direct_mention': evidence['direct_mention'], 'relation_origin': evidence['reason'],
                           **({'functional_link': deepcopy(evidence['functional_link'])} if evidence.get('functional_link') else {})})
            main_evidence = min((s[3] for s in support), key=lambda e: e['direct_mention'] is None)
            refs = [self._ref(id, main_evidence['reason'], evidence=main_evidence)]
            edges, frontier, picked = [], [id], {id}
            for _ in range(2):
                next_frontier = []
                for source in frontier:
                    for edge in sorted(self.edges[source], key=lambda e: (self.records[e['target']]['kind'] != 'cwe', e['target'])):
                        target = edge['target']
                        r = self.records[target]
                        if target in picked or not r['eligible'] or r['kind'] == 'attack_mobile':
                            continue
                        if not self._relation_supported(r, record, support):
                            trace.append({'document': target, 'decision': 'withheld', 'reason': 'related_document_scope_unconfirmed', 'official_relation': edge})
                            continue
                        if len(refs) >= self.policy['max_documents_per_check']:
                            break
                        # No arbitrary related attack techniques or other API
                        # matches; publisher relation only, scoped to root APIs.
                        refs.append(self._ref(target, 'official_published_relation', edge))
                        edges.append(edge); picked.add(target); next_frontier.append(target)
                frontier = next_frontier
            for ref in refs:
                ref.update(supporting_signatures=[m['signature'] for m in ms], api_indices=[m['feature_index'] for m in ms])
            title, question, condition, artifacts = self._copy_for(record, main_evidence)
            functional = [s[3]['functional_link'] for s in support if s[3].get('functional_link')]
            # Each API keeps its own precise function/reason in matches. Shared
            # controls have one question covering all actual supporters.
            if functional and all(s[3].get('functional_link') for s in support):
                reasons = list(dict.fromkeys(p['reason'] for p in functional))
                functions = list(dict.fromkeys(p['function_ko'] for p in functional))
                question = ' · '.join(functions) + ' 기능이 관측됐습니다. ' + functional[0]['question']
            key = 'retrieved_document_' + re.sub(r'[^a-z0-9]+', '_', id.lower())
            link = '문서의 API 언급과 사용 조건을 대조했습니다.' if main_evidence['direct_mention'] else '공식 기능 설명과 문서의 점검 주제를 연결한 프로젝트 추론입니다.'
            if (main_evidence.get('direct_mention') or {}).get('level') == 'publisher_successor_method_candidate':
                link = '이전 테스트의 정확한 API 링크와 공식 대체 관계를 새 테스트의 조건에 대조한 프로젝트 연결입니다.'
            why = ' · '.join(m['display_name'] for m in ms[:2]) + '을 근거로 ' + link
            if functional and all(s[3].get('functional_link') for s in support):
                why = ' '.join(reasons) + ' 공식 문서 간 직접 API 매핑이 아닌 프로젝트의 기능적 추론입니다.'
            checks.append({'id': key, 'title': title, 'why': why, 'preview': question, 'question': question,
                           'condition': condition, 'required_artifacts': artifacts, 'matches': ms,
                           'api_indices': sorted({m['feature_index'] for m in ms}),
                           'observed_names': [m['display_name'] for m in ms], 'references': refs, 'official_relations': edges,
                           'origin': 'automatic_official_retrieval', 'match_type': 'document_retrieval_with_conditions',
                           'match_label': '공식 근거 대조 · 조건부 점검', 'test_status': 'not_run', 'application_status': 'not_verified',
                           'connection_status': 'retrieved_conditional', 'condition_label': '적용 조건은 앱 자료에서 확인',
                           'evidence_count': 0, 'evidence_records': [], 'review_status': 'not_an_approval_workflow', 'target': 'retrieval:' + id})
        stages = Counter(d['stage'] for d in diagnostics)
        status = 'ok' if checks else ('no_observed_apis' if not observed else
                 'method_binding_unconfirmed' if len(unresolved) == len(observed) else
                 'conditions_or_evidence_insufficient' if stages['conditions_or_evidence_insufficient'] else
                 'no_document_candidates' if stages['no_document_candidates'] == len(observed) else 'no_supported_api_relation')
        return {'checks': checks, 'trace': trace, 'api_diagnostics': diagnostics, 'stage_counts': dict(stages),
                'unresolved_apis': unresolved, 'status': status, 'observed_signatures': [o[0] for o in observed],
                'limits': ['Observed API features only; app behavior and conditions unverified.',
                           'Publisher mentions/relations and project inference are distinct; no accuracy claim.']}
