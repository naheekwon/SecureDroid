"""Offline passage retrieval over pinned official sources; no score/finding generation.

The vocabulary/condition policy is project-authored. No API->document/check table,
manual rule file, community number, sample number or drift value is used here.
"""
from collections import Counter, OrderedDict, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from threading import RLock
from urllib.parse import unquote

from graduation.core.api_signatures import parse_api_signature
from graduation.core.official_security import load_snapshot, match_api, object_hash
from graduation.core.security_meaning import FAMILIES, load_bundle

ENGINE = 'official-passage-retrieval-v1'
EXACT_BINDINGS = {'owner_parameters_return_verified', 'documented_inherited_method'}
EXCLUDED = {'deprecated', 'revoked', 'placeholder'}
RELATIONS = {'tests_weakness', 'tests_control', 'maps_to_control', 'maps_to_weakness'}
STOP = set('the a an to of in is are on and or for with this that by be as from it can may will should app application android method returns return parameter value public void java lang string null true false int boolean object data api using used use has have not all if when'.split())


def normalize(text):
    return ' '.join(str(text).split())


def tokens(text):
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    words = re.findall(r'[a-zA-Z][a-zA-Z0-9_]{2,}', text.lower())
    return [w for w in words if w not in STOP]


def matches(text, patterns):
    return [m.group(0) for pattern in patterns for m in re.finditer(pattern, normalize(text), re.I)]


def operation_text(body):
    # Restrict capability inference to the method's own description. Exception,
    # parameter and See-also boilerplate must not confer unrelated capabilities.
    return normalize(re.split(r'\n(?:Parameters|Returns|Throws|See also:)\n?', body, maxsplit=1)[0])


def passages(body):
    """Exact offsets into stored body; no fabricated section URL/anchor."""
    headings = list(re.finditer(r'^#{1,4}\s+(.+)$', body, re.M))
    boundaries = [(0, 'Description')] + [(h.start(), h.group(1)) for h in headings]
    for n, (start, heading) in enumerate(boundaries):
        end = boundaries[n + 1][0] if n + 1 < len(boundaries) else len(body)
        if end <= start or not body[start:end].strip():
            continue
        # Paragraph boundaries avoid breaking the conditions from their sentences.
        for m in re.finditer(r'\S[\s\S]*?(?=\n\s*\n|\Z)', body[start:end]):
            a, z = start + m.start(), start + m.end()
            if not body[a:z].lstrip().startswith('#'):
                yield heading, a, z


def published_url(record):
    # Reuse the established website URL conversion, retain immutable source URL.
    from graduation.web.sensitivity_presentation import official_document_url
    url = record['provenance']['url']
    if record['kind'] == 'cwe' and re.fullmatch(r'CWE-\d+', record['id']):
        return 'https://cwe.mitre.org/data/definitions/' + record['id'][4:] + '.html'
    return official_document_url(url)


def build_index(snapshot_path, meaning_path, policy_path, output):
    """Explicit offline build. Never called from a Flask request."""
    snapshot, bundle = load_snapshot(snapshot_path), load_bundle(meaning_path)
    if bundle is None:
        raise ValueError('Android method bundle is required')
    policy = json.loads(Path(policy_path).read_text())
    records, units, postings, topic_documents = {}, [], defaultdict(list), defaultdict(list)
    for id, original in sorted(snapshot['catalog']['records'].items()):
        body = original.get('body', '')
        title = original.get('sections', {}).get('Control', original['title']) if original['kind'] == 'masvs' else original['title']
        focus = title + ' ' + (original.get('sections', {}).get('Overview') or original.get('sections', {}).get('Description') or body)[:1600]
        facets = {key: matches(focus, spec['document_patterns']) for key, spec in policy['topics'].items()}
        facets = {key: value for key, value in facets.items() if value}
        metadata = original.get('metadata', {})
        record = {'id': id, 'kind': original['kind'], 'title': title, 'body': body,
                  'url': published_url(original), 'source_url': original['provenance']['url'],
                  'provenance': original['provenance'], 'status': original.get('status'),
                  'eligible': bool(body.strip()) and str(original.get('status', '')).lower() not in EXCLUDED,
                  'api_tokens': metadata.get('apis', []), 'facets': facets,
                  'title_facets': [key for key, spec in policy['topics'].items() if matches(title, spec['document_patterns'])],
                  'created_at': snapshot['manifest'].get('fetched_on'),
                  'platform': metadata.get('platform'), 'sections': original.get('sections', {}),
                  'android_links': sorted(set(re.findall(r'https://developer\.android\.com/reference/[^\s<>\]]+', body)))}
        records[id] = record
        for topic in facets:
            topic_documents[topic].append(id)
        for section, start, end in passages(body):
            term_counts = Counter(tokens(title + ' ' + body[start:end]))
            uid = len(units)
            units.append({'id': uid, 'document': id, 'section': section, 'start': start, 'end': end,
                          'terms': dict(term_counts), 'length': sum(term_counts.values())})
            for term in term_counts:
                postings[term].append(uid)
    apis = {}
    for signature, doc in sorted(bundle['api_documents'].items()):
        body = bundle.get('method_bodies', {}).get(doc.get('body_id'), doc.get('body', ''))
        operation = operation_text(body)
        # Existing Korean function summaries are presentation only, never retrieval evidence.
        apis[signature] = {'binding': doc['document_binding'], 'body': body, 'operation': operation,
                           'url': doc['url'], 'documented_signature': doc.get('documented_signature', signature),
                           'provenance': bundle['sources'][doc['source_id']].get('provenance', {}),
                           'facets': {key: matches(operation, spec['api_patterns']) for key, spec in policy['topics'].items()
                                      if doc['document_binding'] in EXACT_BINDINGS and matches(operation, spec['api_patterns'])
                                      and not matches(operation, spec.get('exclude_api_patterns', []))}}
    payload = {'engine': ENGINE, 'built_at': datetime.now(timezone.utc).isoformat(),
               'snapshot_hash': snapshot['manifest']['manifest_hash'], 'android_bundle_hash': bundle['snapshot_hash'],
               'snapshot_name': snapshot['manifest']['snapshot_name'], 'policy': policy,
               'policy_hash': object_hash(policy), 'records': records, 'passages': units, 'postings': dict(postings),
               'topic_documents': dict(topic_documents), 'apis': apis, 'relations': snapshot['catalog']['relations'],
               'source_status': snapshot['catalog'].get('source_status', {})}
    payload['index_hash'] = object_hash(payload)
    output = Path(output)
    if output.exists():
        raise ValueError('Use a new index filename; pinned indexes are not overwritten')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(payload, stream, ensure_ascii=False, separators=(',', ':'))
    return payload


def quote_from(body, terms=()):
    # A short, exact substring with offsets, never reconstructed/generated quotation.
    # A dot inside a URL or API name is not a sentence boundary. Avoid displaying
    # Markdown links / tool placeholders as a supposed prose quotation.
    spans = list(re.finditer(r'[^\n]+?(?:[.!?](?=\s|$)|(?=\n|$))', body))
    candidates = [m for m in spans if len(m.group().strip()) > 35
                  and not m.group().lstrip().startswith(('#', '!!!', '- **'))
                  and not re.search(r'https?://|@MASTG-|\]\(', m.group())]
    if not candidates:
        candidates = spans
    if not candidates:
        return {'text': '', 'start': 0, 'end': 0}
    m = max(candidates, key=lambda m: (bool(re.search(r'sensitive|untrusted|security|encrypt|protect|leak', m.group(), re.I)),
                                      bool(any(t.lower() in m.group().lower() for t in terms)),
                                      -m.start()))
    start = m.start() + len(m.group()) - len(m.group().lstrip())
    fragment = body[start:m.end()].rstrip()
    words = list(re.finditer(r'\S+', fragment))
    end = start + (words[23].end() if len(words) > 24 else len(fragment))
    return {'text': body[start:end], 'start': start, 'end': end, 'truncated': end < m.end()}


class SecurityRetriever:
    engine_version = ENGINE

    def __init__(self, index):
        if index.get('engine') != self.engine_version or index.get('index_hash') != object_hash({k: v for k, v in index.items() if k != 'index_hash'}):
            raise ValueError('Security search index checksum/version mismatch')
        self.index = index
        self.records = index['records']
        self.policy = index['policy']
        self.units = index['passages']
        self.average_length = sum(p['length'] for p in self.units) / max(1, len(self.units))
        self.by_document = defaultdict(list)
        for unit in self.units:
            record = self.records[unit['document']]
            if not (0 <= unit['start'] < unit['end'] <= len(record['body'])):
                raise ValueError('Invalid passage offsets')
            self.by_document[unit['document']].append(unit)
        self.edges = defaultdict(list)
        for edge in index['relations']:
            if edge['origin'] == 'official_published' and edge['relation'] in RELATIONS and edge['target'] in self.records:
                self.edges[edge['source']].append(edge)
        self.cache = OrderedDict()
        self.lock = RLock()

    @classmethod
    def load(cls, path):
        index = json.loads(Path(path).read_text(encoding='utf-8'))
        if index.get('engine') == 'official-evidence-retrieval-v2':
            from graduation.core.security_retrieval_v2 import EvidenceRetriever
            return EvidenceRetriever(index)
        return cls(index)

    def search(self, query, limit=None):
        """Identifier lookup + passage BM25. Scores are retrieval order, not confidence."""
        limit = limit or self.policy['retrieval_limit']
        scores = defaultdict(float)
        for term in sorted(set(tokens(query))):
            posting = self.index['postings'].get(term, [])
            idf = math.log(1 + (len(self.units) - len(posting) + .5) / (len(posting) + .5))
            for uid in posting:
                unit = self.units[uid]
                tf = unit['terms'][term]
                scores[uid] += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * unit['length'] / max(1, self.average_length)))
        exact_ids = set(re.findall(r'(?:CWE-\d+|MASWE-\d+|MASVS-[A-Z]+-\d+|MASTG-TEST-\d+|T\d{4}(?:\.\d{3})?)', query))
        for id in exact_ids:
            for unit in self.by_document.get(id, []):
                scores[unit['id']] += 1000
        return [{**self.units[uid], 'score': score} for uid, score in sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]]

    def direct_match(self, signature, record):
        api = parse_api_signature(signature)
        doc = self.index['apis'].get(signature, {})
        documented = parse_api_signature(doc.get('documented_signature', signature))
        metadata = record['api_tokens']
        if isinstance(metadata, str):
            metadata = [metadata]
        hit = match_api(api, metadata) or match_api(documented, metadata)
        if hit:
            return {'type': 'official_api_mention', 'level': hit['level'], 'tokens': hit['tokens'],
                    'overload_confirmed': hit['overload_confirmed'], 'pointer': 'frontmatter.apis'}
        # Links with an exact known method anchor can establish the documented overload.
        expected = unquote(doc.get('url', '')).replace(' ', '')
        for url in record.get('android_links', []):
            clean = unquote(url).replace(' ', '')
            # Markdown closing ')' is not part of an unanchored class URL; method URLs
            # are accepted only if they contain our entire confirmed anchor.
            if '#' in expected and (clean == expected or clean == expected + ')'):
                return {'type': 'official_api_mention', 'level': 'documented_method_anchor',
                        'tokens': [url], 'overload_confirmed': True, 'pointer': 'body.android_reference_link'}
            if clean.rstrip(').') == expected.split('#')[0]:
                return {'type': 'official_api_mention', 'level': 'qualified_class_candidate',
                        'tokens': [url], 'overload_confirmed': False, 'pointer': 'body.android_reference_link'}
        return None

    def _reference(self, id, topic, relation, score=0, edge=None):
        record = self.records[id]
        spec = self.policy['topics'][topic]
        hits = matches(record['body'], spec['document_patterns'])
        quote = quote_from(record['body'], hits)
        unit = next((p for p in self.by_document[id] if p['start'] <= quote['start'] < p['end']), None)
        reason = (
            '수집 문서에 명시된 관계를 따라 연결한 근거입니다.' if edge else
            '공식 문서의 API 언급과 관측 기능을 대조한 연결입니다.' if relation == 'official_api_mention' else
            '공식 메서드 설명과 이 문서의 기능·적용 조건을 대조한 프로젝트 추론입니다.')
        return {'id': id, 'family': FAMILIES[record['kind']], 'kind': record['kind'], 'title': record['title'],
                'url': record['url'], 'source_url': record['source_url'], 'available': True,
                'short_title': spec['label'] + ' 관련 근거', 'body': record['body'],
                'provenance': record['provenance'], 'reason': reason, 'relation_origin': relation,
                'official_relation': edge, 'quote': quote, 'section': unit['section'] if unit else 'Description',
                'retrieval_score': score, 'status': record['status']}

    def recommend(self, members):
        # Canonical signature set prevents cross-sample/index/feature-number cache bleed.
        observed = sorted({(a['signature'], int(a['feature_index']), a['display_name']) for a in members})
        key = object_hash({'observed': observed, 'index': self.index['index_hash'], 'policy': self.index['policy_hash'], 'engine': self.engine_version})
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return deepcopy(self.cache[key])
        result = self._recommend(observed)
        result.update(cache_key=key, index_hash=self.index['index_hash'], policy_hash=self.index['policy_hash'],
                      engine=self.engine_version, snapshot_name=self.index['snapshot_name'], test_status='not_run')
        with self.lock:
            self.cache[key] = deepcopy(result)
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
        return result

    def _recommend(self, observed):
        supported = defaultdict(dict)
        trace, unresolved = [], []
        for signature, feature_index, name in observed:
            doc = self.index['apis'].get(signature)
            if not doc or doc['binding'] not in EXACT_BINDINGS:
                unresolved.append({'signature': signature, 'feature_index': feature_index, 'reason': 'method_binding_unconfirmed'})
                continue
            query = signature + ' ' + doc['documented_signature'] + ' ' + doc['operation']
            hits = self.search(query)
            ranks = {}
            for hit in hits:
                ranks[hit['document']] = max(ranks.get(hit['document'], 0), hit['score'])
            # Faceted retrieval searches specific concepts in official method prose,
            # not common words such as 'permission' or 'network' in isolation.
            ids = set(ranks)
            for topic in doc['facets']:
                ids.update(self.index['topic_documents'].get(topic, []))
            # Published API metadata is exact lookup independent of BM25 cutoffs.
            direct = {id: self.direct_match(signature, record) for id, record in self.records.items()}
            ids.update(id for id, mention in direct.items() if mention)
            for id in sorted(ids):
                record = self.records[id]
                shared = sorted(set(doc['facets']) & set(record['facets']))
                mention = direct.get(id)
                reason = ('inactive_or_empty_document' if not record['eligible'] else
                          'attack_context_needs_behavior_evidence' if record['kind'] == 'attack_mobile' else
                          'no_specific_function_overlap' if not shared else None)
                missing = [c['title'] for c in self.policy.get('required_contexts', [])
                           if re.search(c['title'], record['title'], re.I) and not re.search(c['api'], doc['operation'], re.I)]
                if reason is None and missing:
                    reason = 'specific_document_context_not_supported'
                if reason:
                    trace.append({'signature': signature, 'document': id, 'decision': 'withheld', 'reason': reason,
                                  'direct_mention': mention, 'score': ranks.get(id, 0), 'missing_context': missing})
                    continue
                for topic in shared:
                    method_mention = mention and mention['level'] in {'exact_signature', 'qualified_method_candidate', 'documented_method_anchor', 'class_and_method_candidate'}
                    if topic not in record['title_facets'] and not method_mention:
                        trace.append({'signature': signature, 'document': id, 'topic': topic, 'decision': 'withheld',
                                      'reason': 'topic_is_background_not_document_subject', 'direct_mention': mention})
                        continue
                    if record['kind'] == 'mastg' and record['api_tokens'] and not method_mention:
                        trace.append({'signature': signature, 'document': id, 'topic': topic, 'decision': 'withheld',
                                      'reason': 'test_api_or_overload_requires_further_resolution', 'direct_mention': mention})
                        continue
                    relation = 'official_api_mention' if mention and mention['level'] in {'exact_signature', 'qualified_method_candidate', 'documented_method_anchor', 'class_and_method_candidate'} else 'project_semantic_inference'
                    score = ranks.get(id, 0) + (30 if relation == 'official_api_mention' else 0)
                    match = {'signature': signature, 'feature_index': feature_index, 'display_name': name,
                             'api_document_url': doc['url'], 'api_binding': doc['binding'],
                             'api_quote': quote_from(doc['body'], doc['facets'][topic]),
                             'matched_concepts': doc['facets'][topic], 'direct_mention': mention,
                             'relation_origin': relation, 'score': score}
                    row = supported[topic].setdefault(id, {'matches': [], 'score': score, 'relation': relation})
                    row['matches'].append(match)
                    row['score'] = max(row['score'], score)
                    if relation == 'official_api_mention':
                        row['relation'] = relation
                    trace.append({'signature': signature, 'document': id, 'topic': topic, 'decision': 'conditional_candidate',
                                  'reason': relation, 'direct_mention': mention, 'score': score})
        checks = []
        for topic in sorted(supported):
            spec, rows = self.policy['topics'][topic], supported[topic]
            # Prefer an inspectable OWASP procedure/weakness; related references stay
            # within the same specific topic, with at most two published relation hops.
            ranking = sorted(rows, key=lambda id: (rows[id]['relation'] != 'official_api_mention',
                             {'maswe': 0, 'mastg': 1, 'masvs': 2, 'cwe': 3}.get(self.records[id]['kind'], 4),
                             -rows[id]['score'], id))
            picked = ranking[:1]
            reference_edges = {}
            for id in list(picked):
                frontier = [id]
                for _ in range(2):
                    next_frontier = []
                    for source in frontier:
                        for edge in self.edges[source]:
                            target = edge['target']
                            r = self.records[target]
                            common_apis = ({m['signature'] for m in rows.get(source, {}).get('matches', [])}
                                           & {m['signature'] for m in rows.get(target, {}).get('matches', [])})
                            if common_apis and r['eligible'] and r['kind'] != 'attack_mobile' and topic in r['facets'] and target not in picked:
                                picked.append(target); reference_edges[target] = edge; next_frontier.append(target)
                                if len(picked) >= self.policy['max_documents_per_check']:
                                    break
                        if len(picked) >= self.policy['max_documents_per_check']:
                            break
                    frontier = next_frontier
                    if not frontier or len(picked) >= self.policy['max_documents_per_check']:
                        break
                if len(picked) >= self.policy['max_documents_per_check']:
                    break
            # Do not pad references with weakly related top hits just to fill slots.
            all_matches = {}
            for id in picked:
                for match in rows.get(id, {}).get('matches', []):
                    all_matches[match['signature']] = match
            if not all_matches:
                continue
            ms = sorted(all_matches.values(), key=lambda m: m['signature'])
            refs = [self._reference(id, topic, 'official_published_relation' if id in reference_edges else rows[id]['relation'],
                                    rows.get(id, {}).get('score', 0), reference_edges.get(id)) for id in picked]
            for ref in refs:
                source = reference_edges.get(ref['id'], {}).get('source', ref['id'])
                while source not in rows and source in reference_edges:
                    source = reference_edges[source]['source']
                source_apis = {m['signature'] for m in rows.get(source, {}).get('matches', [])}
                target_apis = {m['signature'] for m in rows[ref['id']]['matches']}
                ref['supporting_signatures'] = sorted(source_apis & target_apis)
                ref['api_indices'] = sorted(m['feature_index'] for m in ms if m['signature'] in ref['supporting_signatures'])
            cited = {sig for ref in refs for sig in ref['supporting_signatures']}
            ms = [m for m in ms if m['signature'] in cited]
            why = '관측된 ' + ' · '.join(m['display_name'] for m in ms[:2]) + (' 등의' if len(ms) > 2 else '의') + ' 공식 설명과 검색된 보안 문서가 ' + spec['label'] + ' 기능을 함께 다룹니다.'
            checks.append({'id': 'retrieved_' + topic, 'title': spec['title'], 'why': why,
                           'preview': spec['label'] + '에 관한 API 공식 설명을 근거로 추천합니다. ' + spec['question'],
                           'question': spec['question'], 'condition': spec['condition'],
                           'required_artifacts': spec['artifacts'], 'matches': ms,
                           'api_indices': sorted({m['feature_index'] for m in ms}), 'observed_names': [m['display_name'] for m in ms],
                           'references': refs, 'official_relations': list(reference_edges.values()),
                           'origin': 'automatic_official_retrieval', 'match_type': 'document_retrieval_with_conditions',
                           'match_label': '공식 문서 검색 · 조건부 점검', 'test_status': 'not_run',
                           'application_status': 'not_verified', 'connection_status': 'retrieved_conditional',
                           'condition_label': '적용 조건은 앱 자료에서 확인', 'evidence_count': 0, 'evidence_records': [],
                           'review_status': 'not_an_approval_workflow', 'target': 'retrieval:' + topic})
        return {'checks': checks, 'trace': trace, 'unresolved_apis': unresolved,
                'status': 'ok' if checks else 'no_supported_recommendation',
                'observed_signatures': [row[0] for row in observed],
                'limits': ['API presence only; execution, arguments, permissions and data flow unobserved',
                           'Search/condition policy is project-authored; no semantic accuracy claim']}
