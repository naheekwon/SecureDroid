"""Optional local retrieval presentation. Saved calculations and reviews stay intact."""
from pathlib import Path
import hashlib
import json
from time import perf_counter

from flask import current_app

from graduation.core.official_security import load_snapshot, object_hash
from graduation.core.security_retrieval import SecurityRetriever
from graduation.core.recommendation_trace import explain_selected
from graduation.web.selection_summary import file_revision


# Display translations of verified purpose sentences, not API selectors or
# recommendation rules. Keep the collected body and recorded summary unchanged.
PURPOSE_SUMMARIES = {
    'Query the given URI, returning a Cursor over the result set.':
        '지정한 URI를 조회하고 결과 집합의 Cursor를 반환합니다. 조회 대상과 데이터 종류는 URI에 따라 달라집니다.',
    'Query the given URI, returning a Cursor over the result set with optional support for cancellation.':
        '지정한 URI의 조회 결과를 Cursor로 반환하며 취소 신호를 지원합니다. 실제 조회 데이터는 미확인입니다.',
    'Open a stream on to the content associated with a content URI.':
        '콘텐츠 URI에 연결된 데이터를 읽는 스트림을 엽니다. 데이터의 출처와 내용은 URI에 따라 달라집니다.',
    'Encrypts or decrypts data in a single-part operation, or finishes a multiple-part operation.':
        '초기화된 방식에 따라 데이터를 암호화·복호화하거나 여러 부분으로 진행한 연산을 마무리합니다.',
    'Enables debugging of web contents (HTML / CSS / JavaScript) loaded into any WebViews of this application.':
        '앱의 WebView에 로드된 웹 콘텐츠의 디버깅을 설정합니다.',
    'Returns a Cipher object that implements the specified transformation.':
        '지정한 알고리즘·모드·패딩 조합을 구현하는 Cipher 객체를 반환합니다.',
    'Prints this throwable and its backtrace to the standard error stream.':
        '예외와 스택 추적을 표준 오류 스트림에 출력합니다.',
}


def context_quote(body, quote):
    """Expand an existing exact excerpt to its paragraph; never synthesize text."""
    if not quote or not quote.get('text'):
        return None
    start, end = quote['start'], quote['end']
    if not (0 <= start < end <= len(body)) or body[start:end] != quote['text']:
        raise ValueError('Displayed excerpt does not match the pinned original')
    left = body.rfind('\n\n', 0, start) + 2
    if left == 1:
        left = 0
    right = body.find('\n\n', end)
    if right < 0:
        right = len(body)
    # Avoid turning one short citation into an entire long section.
    if right - left <= 1100:
        start, end = left, right
    return {'text': body[start:end], 'start': start, 'end': end,
            'truncated': bool(quote.get('truncated')) if end == quote['end'] else False}


def prepare_check_display(check, bundle, engine):
    """Organize existing supporting evidence without selecting new checks/sources."""
    documents = (bundle or {}).get('api_documents', {})
    labels = (bundle or {}).get('reference_labels', {})
    root_id = check['target'].removeprefix('retrieval:')
    root = next((s for s in check['references'] if s['id'] == root_id), None)
    if root is None and engine.index.get('engine') == 'official-passage-retrieval-v1':
        # v1 targets are topics (retrieval:transport), not document IDs. Its
        # single directly selected source is explicitly distinguished from
        # publisher-relation expansion. Do not guess from reference order.
        roots = [s for s in check['references']
                 if s['relation_origin'] in {'official_api_mention', 'project_semantic_inference'}]
        if len(roots) == 1:
            root = roots[0]
            root_id = root['id']
    if root is None:
        raise ValueError('Recommendation has no unambiguous supporting root document')
    if root_id == 'MASWE-0007':
        # This document concerns encryption parameters/key usage, not evidence
        # of key generation, storage, rotation or access-control operations.
        check['preview'] = '관측된 암호화·복호화 작업의 실제 알고리즘·모드·패딩과 초기화 인자를 확인하세요. 데이터를 보호하는 용도로 사용한다면 문서의 취약한 설정에 해당하는지 점검합니다.'
        check['condition'] = '초기화 모드·알고리즘·파라미터·키 사용 목적과 실제 보호 데이터는 미확인입니다. API 관측만으로 취약한 암호 설정이나 키 관리 문제를 확정하지 않습니다.'
    functions, seen = [], set()
    for match in check['matches']:
        if match['signature'] in seen:
            continue
        seen.add(match['signature'])
        doc = documents.get(match['signature'], {})
        quote = match['api_quote']
        # Validate the purpose used by the small display-translation table too.
        context_quote(engine.index['apis'][match['signature']]['body'], quote)
        fact = PURPOSE_SUMMARIES.get(' '.join(quote['text'].split()), doc.get('fact'))
        functions.append({
            'name': match['display_name'], 'signature': match['signature'],
            'feature_index': match['feature_index'], 'fact': fact,
            'recorded_fact': doc.get('fact'), 'url': match['api_document_url'], 'quote': quote,
            'connection': ('공식 API 메타데이터 연결 · 선언 클래스와 오버로드 대조 필요'
                           if (match.get('direct_mention') or {}).get('pointer') == 'frontmatter.apis'
                           else '보안 문서의 메서드 직접 언급' if match.get('direct_mention')
                           else '공식 기능 설명을 바탕으로 한 프로젝트 추론'),
        })
    check['observed_functions'] = functions
    # Group identical descriptions while retaining every supporting observed API.
    grouped = {}
    for function in functions:
        key = function['fact'] or function['signature']
        group = grouped.setdefault(key, {'fact': function['fact'], 'apis': [], 'api_indices': []})
        group['apis'].append(function)
        group['api_indices'].append(function['feature_index'])
    check['function_evidence'] = list(grouped.values())
    direct = any(m.get('direct_mention') for m in check['matches'])
    inferred = any(not m.get('direct_mention') for m in check['matches'])
    topic = labels.get(root_id, root['title'])
    reasons = []
    if direct:
        reasons.append(f'「{topic}」의 본문·API 메타데이터가 관련 메서드를 점검 대상으로 언급합니다.')
    if inferred:
        reasons.append(f'관측된 기능과 「{topic}」의 점검 주제를 연결한 프로젝트 추론입니다.')
    functional = [m['functional_link'] for m in check['matches'] if m.get('functional_link')]
    if functional and len(functional) == len(check['matches']):
        reasons = list(dict.fromkeys(p['reason'] for p in functional))
        reasons.append('공식 설명과 보안 문서를 대조한 프로젝트의 조건부 연결이며, 공식 기관의 직접 API 매핑은 아닙니다.')
    check['connection_reason'] = ' '.join(reasons)
    for source in check['references']:
        source['short_title'] = labels.get(source['id'], source['title'])
        candidates = []
        if source['id'] == root_id:
            for match in check['matches']:
                mention = match.get('direct_mention')
                if mention:
                    if mention.get('quote'):
                        candidates.append(('메서드와 점검의 연결', mention['quote']))
                    else:
                        # A metadata mention need not have a body excerpt. Only
                        # show its context if that exact token also occurs there.
                        for token in mention.get('tokens', []):
                            start = source['body'].find(token)
                            if start >= 0:
                                candidates.append(('메서드와 점검의 연결', {
                                    'text': token, 'start': start, 'end': start + len(token)}))
        candidates.extend([('점검 근거', source.get('quote')),
                           ('문서의 적용 조건', source.get('condition_quote'))])
        excerpts = []
        for label, quote in candidates:
            contextual = context_quote(source['body'], quote)
            if contextual and not any(q['start'] <= contextual['start'] and contextual['end'] <= q['end'] for q in excerpts):
                excerpts.append({**contextual, 'label': label})
        source['display_excerpts'] = excerpts
    # Add traceability only; selected APIs, IDs, conditions and source data stay
    # unchanged. This is not a second recommendation or a minimal-support claim.
    if hasattr(engine, '_retrieve_api'):
        check['explanation_trace'] = explain_selected(check, engine)


def configured_retriever(bundle):
    app = current_app
    path = app.config.get('SENSITIVITY_RETRIEVAL_INDEX')
    if path is None:
        return None
    root = app.config['SENSITIVITY_SECURITY_SNAPSHOT']
    if root is None:
        raise ValueError('Official snapshot unavailable')
    root = Path(root)
    stamp = tuple(file_revision(p) for p in [path, root / 'manifest.json', root / 'catalog.json', root / 'feature_matches.json'])
    supplement_path = app.config.get('SENSITIVITY_SECURITY_SUPPLEMENT')
    if supplement_path:
        stamp += (file_revision(supplement_path), app.config.get('SENSITIVITY_SECURITY_SUPPLEMENT_HASH'))
    expected = app.config.get('SENSITIVITY_RETRIEVAL_VERSION')
    stamp += (bundle.get('snapshot_hash') if bundle else None, object_hash(expected))
    with app.extensions['sensitivity_lock']:
        cached = app.extensions.get('security_retrieval')
        if cached is None or cached[0] != stamp:
            engine = SecurityRetriever.load(path)
            if expected and any(engine.index.get(k) != v for k, v in expected.items()):
                raise ValueError('Search index differs from the pinned service release')
            snapshot = load_snapshot(root)
            supplement = {}
            if supplement_path:
                supplement = json.loads(Path(supplement_path).read_text())
                if (object_hash(supplement) != app.config.get('SENSITIVITY_SECURITY_SUPPLEMENT_HASH')
                        or supplement['index_hash'] != engine.index['index_hash']
                        or supplement['parent_manifest_hash'] != snapshot['manifest']['manifest_hash']):
                    raise ValueError('Official supplement version differs from pinned candidate')
                for record in supplement['records'].values():
                    text_path = Path(supplement_path).parent / record['source_text_file']
                    data = text_path.read_bytes()
                    if (hashlib.sha256(data).hexdigest() != record['source_text_sha256']
                            or record['record']['body'] not in data.decode('utf-8')):
                        raise ValueError('Official supplement excerpt differs from preserved source')
            if not bundle or engine.index['android_bundle_hash'] != bundle['snapshot_hash']:
                raise ValueError('Search index and Android method bundle differ; rebuild the index')
            if engine.index['snapshot_hash'] != snapshot['manifest']['manifest_hash']:
                raise ValueError('Search index and official snapshot differ; rebuild the index')
            # Ensure indexed originals/relationships really came from this snapshot.
            for id, record in engine.records.items():
                original = snapshot['catalog']['records'].get(id)
                if original is None:
                    original = supplement.get('records', {}).get(id, {}).get('record')
                if original is None or record['body'] != original['body'] or record['provenance'] != original['provenance']:
                    raise ValueError('Indexed evidence differs from official snapshot')
            if object_hash(engine.index['relations']) != object_hash(snapshot['catalog']['relations']):
                raise ValueError('Indexed publisher relations differ')
            app.extensions['security_retrieval'] = (stamp, engine)
        return app.extensions['security_retrieval'][1]


def required_retrieval_version():
    """Opt-in local release pin; never reinterpret an older stored result."""
    if not current_app.config.get('SENSITIVITY_REQUIRE_RETRIEVAL_VERSION', False):
        return None
    expected = current_app.config.get('SENSITIVITY_RETRIEVAL_VERSION')
    if expected:
        # A broken/missing search index must leave stored S/API results readable.
        # Actual index identity is independently enforced by configured_retriever.
        return dict(expected)
    from graduation.web.sensitivity import meaning_snapshot
    engine = configured_retriever(meaning_snapshot())
    return {k: engine.index[k] for k in
            ('engine', 'index_hash', 'policy_hash', 'snapshot_hash', 'android_bundle_hash')}


def apply_retrieval(card, group, bundle):
    """Replace the selected card's recommendations only; no silent manual fallback."""
    if current_app.config.get('SENSITIVITY_RETRIEVAL_INDEX') is None or not card:
        return
    started = perf_counter()
    try:
        engine = configured_retriever(bundle)
        result = engine.recommend(group['removed_apis'])
        observed = {m['signature']: m['feature_index'] for m in group['removed_apis']}
        for check in result['checks']:
            if any(observed.get(m['signature']) != m['feature_index'] for m in check['matches']):
                raise ValueError('Recommendation contains an unobserved API')
            prepare_check_display(check, bundle, engine)
        message = {
            'method_binding_unconfirmed': '관측 API와 공식 메서드 설명의 연결이 확정되지 않아 추천을 보류했습니다.',
            'no_document_candidates': '현재 수집 문서에서 관련 후보를 찾지 못했습니다.',
            'conditions_or_evidence_insufficient': '문서 후보는 있지만 관측 API만으로 적용 맥락을 충분히 뒷받침하지 못해 추천을 보류했습니다.',
            'no_supported_api_relation': '현재 관측 API와 공식 자료에서 연결할 점검 근거가 부족합니다.',
            'no_observed_apis': '이 커뮤니티에서 관측된 API가 없습니다.',
        }.get(result['status'], '관측 API의 공식 설명과 충분히 연결되는 보안 점검 근거를 찾지 못했습니다.')
        current_app.logger.info('Security retrieval community=%s observed=%s checks=%s status=%s elapsed=%.3fs index=%s',
                                group['community_id'], len(group['removed_apis']), len(result['checks']), result['status'],
                                perf_counter() - started, result['index_hash'][:12])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        current_app.logger.warning('Security retrieval unavailable: %s', exc, exc_info=True)
        result = {'checks': [], 'status': 'search_unavailable', 'test_status': 'not_run'}
        message = '현재 공식 근거 검색을 사용할 수 없습니다. API 기능과 공식 문서는 API 상세에서 확인할 수 있습니다.'
    meaning = card.get('meaning')
    if meaning is None:
        from graduation.core.security_meaning import community_meaning
        meaning = community_meaning({}, group, bundle)
        card['meaning'] = meaning
    # Baseline kept for development comparison, never relabelled as a search result.
    meaning['manual_baseline'] = {'origin': 'manual_predefined_mapping', 'checks': meaning['checks']}
    for check in result['checks']:
        # The API-selection pane and API detail use the same display summary.
        # community_meaning builds detached document dicts; saved facts are kept.
        for function in check['observed_functions']:
            doc = meaning['documents'].get(str(function['feature_index']))
            if doc and function['fact']:
                doc['fact'] = function['fact']
    meaning['checks'] = result['checks']
    meaning['retrieval'] = {k: v for k, v in result.items() if k != 'trace'}
    meaning['empty_message'] = message
    meaning['sources'] = list({ref['id']: ref for check in result['checks'] for ref in check['references']}.values())
    meaning['families'] = list(dict.fromkeys(ref['family'] for ref in meaning['sources']))
    linked = {i for check in result['checks'] for i in check['api_indices']}
    for function in meaning['function_groups']:
        function['security_state'] = 'recommended' if linked.intersection(function['api_indices']) else 'not_mapped'

