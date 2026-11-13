"""Short display copy only. Stored scores, interpretations and rules are unchanged."""

import math
from collections import Counter

from graduation.core.api_signatures import parse_api_signature


# Same comparison tolerance as core/community_sensitivity.py. Display rounding
# never decides direction, ties, selection, or the length of a bar.
REL_TOL = 1e-10
ABS_TOL = 1e-12


def api_interaction_data(documents):
    """Only the fields consumed by security-meaning.js when a node is selected.

    Full source bodies and provenance stay in the stored record and in the
    server-side evidence renderer; they are not needed in the interaction JSON.
    """
    return {key: {field: document.get(field) for field in ("fact", "url", "security_mapping")}
            for key, document in documents.items()}


def impact_context(group, groups, delta_key="delta_signed"):
    """Explain signed input sensitivity within this sample, never security severity.

    Rank intervals use the same unrounded, tolerance-aware tiers as the list.
    A negative original D does not change the direction of its delta.
    """
    view = community_sections(groups, delta_key)
    for direction, tiers in view['direction_tiers'].items():
        rank = 1
        for tier in tiers:
            count = len(tier['groups'])
            if any(g['community_id'] == group['community_id'] for g in tier['groups']):
                end = rank + count - 1
                if direction == 'positive':
                    position = ('가장 큰' if rank == 1 else f'{rank}번째로 큰')
                    message = f'이 샘플에서 점수를 높이는 방향의 영향도가 {position} 커뮤니티입니다.'
                    if delta_key == 'delta_S':
                        message = f'이 커뮤니티를 제외하면 구조 편차 점수가 감소합니다. 감소 폭이 {position} 커뮤니티입니다.'
                    elif delta_key == 'delta_A':
                        message = f'이 커뮤니티를 제외하면 추정 기준밀도가 높아집니다. 원시 점수 감소 폭이 {position} 커뮤니티입니다.'
                elif direction == 'negative':
                    message = '이 커뮤니티의 특징을 제외하면 점수가 올라갑니다. 점수를 낮추는 방향의 영향입니다.'
                    if delta_key == 'delta_S':
                        message = '이 커뮤니티를 제외하면 구조 편차 점수가 증가합니다.'
                    elif delta_key == 'delta_A':
                        message = '이 커뮤니티를 제외하면 추정 기준밀도가 낮아져 더 드문 H/R/C 조합이 됩니다.'
                elif direction == 'zero':
                    message = '이 커뮤니티의 특징 제외에 따른 점수 차이는 수치 허용오차 범위입니다.'
                else:
                    message = '이 커뮤니티는 제외 후 점수가 계산되지 않아 영향도를 비교할 수 없습니다.'
                if count > 1 and direction in {'positive', 'negative'}:
                    message += f' 같은 방향의 {count}개 커뮤니티가 동률입니다.'
                return {'direction': direction, 'rank_start': rank, 'rank_end': end,
                        'tie_count': count, 'message': message}
            rank += count
    return None


def community_sections(groups, delta_key="delta_signed"):
    sections = {key: [] for key in ("positive", "negative", "zero", "uncomputed")}
    for group in groups:
        value = group["change"][delta_key] if group.get("change") else None
        key = ("uncomputed" if value is None else "zero" if math.isclose(value, 0, rel_tol=REL_TOL, abs_tol=ABS_TOL)
               else "positive" if value > 0 else "negative")
        sections[key].append(group)
    tiers = {}
    for key, members in sections.items():
        members.sort(key=lambda g: -abs(g["change"][delta_key]) if g.get("change") else 0)
        tiers[key] = []
        for group in members:
            value = abs(group["change"][delta_key]) if group.get("change") else None
            if tiers[key] and value is not None and math.isclose(
                    value, tiers[key][-1]["magnitude"], rel_tol=REL_TOL, abs_tol=ABS_TOL):
                tiers[key][-1]["groups"].append(group)
            else:
                tiers[key].append({"magnitude": value, "groups": [group]})
    order = sections["positive"] + sections["negative"] + sections["zero"] + sections["uncomputed"]
    return {"direction_groups": sections, "direction_tiers": tiers,
            "default_community": order[0] if order else None,
            "max_delta": max((abs(g["change"][delta_key]) for g in groups if g.get("change")), default=0)}


def display_score(value):
    if value is None:
        return "미계산"
    # Keep very small nonzero values distinguishable from an exact zero.
    if value and format(abs(value), ".4f") == "0.0000":
        return format(value, "+.2e")
    return format(value, "+.4f")


SOCKET_FUNCTIONS = {"UDP 소켓 처리", "서버 소켓 처리", "소켓 주소·대기 설정", "소켓 연결·설정"}
# Wording only: function membership, order and original summaries stay intact.
FUNCTION_TITLES = {
    "Intent 전달·화면 실행": "Intent 전달",
    "화면 표시·입력": "화면 표시",
    "웹 터치 대상 조회": "웹 터치 정보 조회",
    "웹 HTTP 인증": "웹 HTTP 인증 요청",
}
FUNCTION_DESCRIPTIONS = {
    "웹 터치 대상 조회": "웹 터치 대상의 유형·추가 정보 조회",
    "웹 HTTP 인증": "웹 HTTP 인증 요청 대응",
    "캐시된 위치 조회": "새 위치 갱신을 시작하지 않는 캐시 위치 조회",
    "UDP 소켓 처리": "데이터그램 소켓 처리",
}


def _join_functions(names):
    if len(names) < 2:
        return names[0]
    last = ord(names[0][-1])
    connector = ("과 " if (last - 0xAC00) % 28 else "와 ") if 0xAC00 <= last <= 0xD7A3 else " 및 "
    return names[0] + connector + names[1]


def _function_copy(group, meaning, *, title=False):
    label = group["label"]
    # A display-state query alone must not be described as input handling.
    documents = meaning.get("documents", {})
    members = [documents.get(str(i), {}) for i in group.get("api_indices", [])]
    if label == "화면 표시·입력" and members and all(
            doc.get("display_name", "").rsplit(".", 1)[-1] in {"isShown", "getVisibility", "willNotDraw"}
            for doc in members):
        return "화면 표시 상태 조회"
    return (FUNCTION_TITLES if title else FUNCTION_DESCRIPTIONS).get(label, label)


def community_title(card):
    groups = card.get("meaning", {}).get("function_groups", [])
    if groups:
        if {g["label"] for g in groups} <= SOCKET_FUNCTIONS and not card["meaning"].get("unmapped_count"):
            return "소켓 기반 네트워크 통신"
        return _join_functions([_function_copy(g, card["meaning"], title=True) for g in groups[:2]])
    return card["label"].split(" · ")[0]


def community_summary(card):
    groups = card.get("meaning", {}).get("function_groups", [])
    if groups and all(g.get("summary") for g in groups):
        # The first two observed functions describe the focus; the complete
        # composition is still available in the existing disclosure.
        if len(groups) == 1:
            description = _function_copy(groups[0], card["meaning"])
            summary = (description + "에 쓰이는 API가 포함됩니다."
                       if description != groups[0]["label"] else groups[0]["summary"])
        else:
            names = _join_functions([_function_copy(g, card["meaning"]) for g in groups[:2]])
            summary = names + (" 등 여러 기능" if len(groups) > 2 else "") + "에 쓰이는 API가 포함됩니다."
        if card["meaning"].get("unmapped_count"):
            summary = summary.rstrip(".") + "; 일부 API의 기능은 추가 문서 대조가 필요합니다."
        return summary
    summary = card["summary"]
    # Join the generated observation lead-in to its explanation; keep the
    # important final limitation (e.g. cached location is not a new update).
    if summary.count(". ") >= 2:
        return summary.replace("관측됐습니다. ", "관측됐으며, ", 1)
    return summary


# These are previews of existing rules, never selectors or new recommendations.
# The complete why/question/condition and source explanations remain in details.
CHECK_PREVIEWS = {
    "socket_transport": "소켓으로 민감 데이터를 보낸다면 목적지와 전송 내용을 추적하고, 도청 가능한 평문 채널인지 암호화·상대 인증이 적용되는지 확인합니다.",
    "socket_exposure": "바인딩·연결 수락 경로의 주소·포트와 외부 접근 범위를 확인합니다. 외부에 중요한 기능이 노출된다면 요청자 인증과 접근 제한을 점검합니다.",
    "socket_input": "수신·버퍼·대기·종료 경로에서 입력 길이·형식 검증, 자원 상한과 예외 시 해제를 확인합니다.",
    "socket_behavior": "공격자 제어 서버와 명령 실행·결과 응답 정황이 별도로 발견된 경우, 통신 목적과 응용 계층 프로토콜을 공격 기법의 적용 조건과 대조합니다.",
    "webview_hit_uri": "웹 터치 조회 결과의 유형·null 처리를 확인합니다. 결과가 URL 로딩이나 리소스 접근에 실제 사용된다면 scheme·host 검증과 허용 범위를 추적합니다.",
    "component_exposure": "컴포넌트 설정 API의 대상·newState·flags를 Manifest의 exported·permission과 대조합니다. 실제 활성화되고 외부 접근이 가능한 컴포넌트의 민감 기능·접근 제어를 점검합니다.",
    "webview_http_auth": "인증 콜백을 재정의해 응답을 보낸다면 host·realm, cancel/proceed 분기와 자격 증명 재사용 범위를 확인합니다. 해당 정보의 전송·저장·로그 보호도 점검합니다.",
    "location_permissions": "위치 API와 관련해 Manifest 선언·런타임 승인·정밀도를 OS·targetSdk·실제 호출 시점과 대조합니다. 배경 사용이라면 해당 버전의 BACKGROUND_LOCATION 조건도 확인합니다.",
    "location_purpose": "위치 조회·수신 기능의 정밀도·빈도·기간이 사용자 기능과 고지·동의 범위에 맞는지 확인합니다. 실제 수집 내용과 제3자 SDK 전달을 추적합니다.",
    "location_storage": "반환된 위치의 저장 경로가 있을 때 좌표·시점·식별자가 남는 파일·DB·캐시를 추적합니다. 실제 저장 위치와 다른 앱·사용자의 접근 범위, 보호 방식을 확인합니다.",
    "location_network": "위치 값이 실제 네트워크 요청에 포함되는 경우 수신자·제3자 SDK·동의 범위를 확인합니다. 전송 경로의 TLS·인증서 검증과 평문 설정을 점검합니다.",
    "location_logging": "위치 데이터와 로깅 경로가 연결될 때 출시 빌드의 반환값·예외·객체 문자열에 좌표·식별자가 남는지 확인합니다. 실제 로그 기록·정제와 열람 범위를 코드 또는 허가된 실행 자료로 대조합니다.",
    "location_adversary_context": "무단 위치 수집 정황이 별도로 발견될 때 실제 수집 주기·목적·수신자·동의를 ATT&CK 맥락과 대조합니다. 단일 캐시 조회는 지속 추적의 증거가 아닙니다.",
    "intent_delivery": "Intent 전송·화면 실행 API와 관련해 수신 대상, 민감 extras와 수신 권한을 확인합니다. 다른 앱도 받을 수 있는 암시적 전달이나 내부용 수신자 제한이 없는 경로를 우선 점검합니다.",
    "sticky_delivery": "캐시가 남는 sticky 전송이 실제 실행된다면 민감 데이터 포함 여부와 다른 앱의 수신·덮어쓰기 가능성을 확인합니다. 캐시 제거 API는 이 전송 점검의 대상이 아닙니다.",
    "webview_navigation": "WebView가 외부 입력 URL·콘텐츠를 처리할 때 scheme·host, 리디렉션과 허용 범위를 확인합니다. 추가 헤더를 전달하는 호출에서는 인증 정보 포함 여부도 점검합니다.",
    "audio_capture": "오디오 입력·녹음 API와 관련해 소스 인자, 마이크 사용 경로의 권한·동의와 실제 시작·중지 시점을 확인합니다. 무단 녹음 정황이 별도로 확인될 때 ATT&CK 맥락과 파일·전송 경로를 조사합니다.",
}

# Presentation labels for existing rules only; no selectors or evidence change.
CHECK_TITLES = {
    "socket_transport": "전송 데이터 암호화 확인",
    "socket_exposure": "외부 접근 범위와 인증 확인",
    "socket_input": "수신 데이터 검증과 자원 해제 확인",
    "socket_behavior": "명령·응답 통신 정황이 있을 때 추가 확인",
    "webview_hit_uri": "웹 터치 결과의 후속 URL 사용 확인",
    "component_exposure": "활성화된 컴포넌트의 외부 접근 확인",
    "webview_http_auth": "HTTP 인증 대상과 자격 증명 보호 확인",
    "location_permissions": "위치 권한과 실제 사용 시점 확인",
    "location_purpose": "위치 수집 범위와 사용자 동의 확인",
    "location_storage": "저장된 위치 정보의 접근 보호 확인",
    "location_network": "위치 전송 대상과 연결 보호 확인",
    "location_logging": "위치 정보의 로그 노출 확인",
    "location_adversary_context": "무단 위치 수집 정황이 있을 때 추가 확인",
    "intent_delivery": "Intent 수신 대상과 전달 데이터 확인",
    "sticky_delivery": "sticky 전송의 캐시 노출·변조 확인",
    "webview_navigation": "WebView URL과 추가 헤더의 신뢰 범위 확인",
    "audio_capture": "녹음 소스·동의와 실제 녹음 시점 확인",
}

CHECK_CONDITIONS = {
    "socket_transport": "실제 송수신 경로에서 민감 데이터가 도청 가능한 평문 채널로 전송되는 경우입니다.",
    "socket_exposure": "외부에서 접근할 수 있는 리스너가 있고, 그 뒤의 중요한 기능에 인증 없이 접근할 수 있는 경우입니다.",
    "socket_input": "신뢰할 수 없는 입력이나 자원을 다루는 실행 경로에서 검증 누락·통제되지 않는 자원 소비가 확인되는 경우입니다.",
    "socket_behavior": "공격자가 통제하는 서버, 명령 수신·실행과 결과 응답, 이를 싣는 프로토콜과 공격 맥락의 독립적인 증거가 필요합니다.",
    "webview_hit_uri": "조회 결과가 URL 로딩이나 리소스 접근의 입력으로 쓰이는 경우입니다. 조회만 하는 경로와 구분합니다.",
    "component_exposure": "실제로 활성화되고 외부에서 접근 가능한 컴포넌트에 적용합니다. enabled와 exported는 서로 다른 설정입니다.",
    "webview_http_auth": "콜백을 재정의하여 인증 응답을 보내는 경로에 적용합니다. 기본 취소 동작은 대상이 아닙니다.",
    "location_permissions": "실제 위치 사용 시점의 OS·targetSdk, 전경·배경 상태와 승인된 권한을 확보해야 합니다.",
    "location_purpose": "위치를 읽거나 수신하는 경로에서 실제 수집 내용과 앱 기능·고지·동의를 비교합니다.",
    "location_storage": "위치가 파일·DB·캐시에 기록되는 실제 저장 경로가 있는 경우입니다.",
    "location_network": "위치가 실제 네트워크 요청에 포함되는 경우에 수신자·동의 범위·목적과 TLS 검증 설정을 대조합니다.",
    "location_logging": "민감한 위치 정보가 로그로 흐르는 경로를 코드나 허가된 실행 자료로 확인하고, 빌드 종류와 로그 열람 범위를 대조합니다.",
    "location_adversary_context": "별도 조사에서 실제 위치 수집과 공격 목적·무단 사용 맥락을 확인한 경우입니다. 단일 캐시 조회는 지속 추적과 구분합니다.",
    "audio_capture": "마이크 입력을 사용하는 실제 녹음 경로에서 권한·동의를 확인합니다. 소스 설정과 녹음 실행을 구분합니다.",
}


def check_title(item):
    return CHECK_TITLES.get(item["id"], item["title"])


def check_condition(item):
    return CHECK_CONDITIONS.get(item["id"], item.get("condition", ""))


def check_question(item):
    if item.get('origin') == 'automatic_official_retrieval' and item.get('target') == 'retrieval:MASTG-TEST-0398':
        # setWebViewClient is also a documented supporter: observing its setter
        # does not establish that a URL callback implementation was observed.
        return 'WebViewClient 설정과 URL 처리 콜백의 구현·반환값을 확인하세요. 외부 주소가 전달된다면 허용한 origin과 리소스 범위를 벗어나지 않는지 점검합니다.'
    questions = {
        "socket_transport": "목적지·프로토콜과 송수신 데이터를 앱에 귀속시켜 추적하고, 암호화·상대 인증을 대조하세요. HTTP 프록시가 포착하지 못하는 UDP/TCP 경로도 확인하세요.",
        "socket_exposure": "루프백·와일드카드 주소, 포트와 INTERNET 선언을 확인하고, 실제 리스너에 접근할 수 있는 대상과 요청자 인증을 대조하세요.",
        "socket_behavior": "프로토콜 메시지의 명령·응답 의미를 처리 코드와 대조하고, 수신자·서버 통제 주체를 확인하세요.",
        "location_adversary_context": "실제 위치 수집 주기·목적·수신자와 사용자 동의를 공격 관련 맥락과 대조하세요.",
    }
    return questions.get(item["id"], item.get("question", ""))


def check_preview(item):
    if item.get('origin') == 'automatic_official_retrieval':
        if item.get('target') == 'retrieval:MASTG-TEST-0398':
            return check_question(item)
        return item['preview']
    return CHECK_PREVIEWS.get(item["id"], " ".join(filter(None, (
        item.get("why"), item.get("question"), item.get("condition")))))


def api_rows(group, card, workspace, result):
    """Compact rows over existing matches; no new documentation or check links."""
    from graduation.web.api_details import api_detail_fields
    members = group["removed_apis"]
    parsed = {a["feature_index"]: parse_api_signature(a["signature"]) for a in members}
    overloads = Counter((p.owner, p.method) for p in parsed.values())
    rows = []
    for api in members:
        p = parsed[api["feature_index"]]
        doc = card.get("meaning", {}).get("documents", {}).get(str(api["feature_index"]))
        note = next((n for n in card.get("notes", []) if n["signature"] == api["signature"]), None)
        contract = result.get("official_security", {}).get("android_methods", {}).get(api["signature"])
        # The optional newer meaning bundle may be absent. Preserve an existing
        # exact catalog fact/link rather than labeling that API as undocumented.
        catalog_fact = next((f for function in card.get('functions', [])
                             for f in function.get('facts', [])
                             if f.get('signature') == api['signature']), None)
        fact = doc["fact"] if doc else note["fact"] if note else catalog_fact['operation'] if catalog_fact else "기능 설명 미연결"
        checks = {c["id"]: c for c in card.get("meaning", {}).get("checks", []) if api["feature_index"] in c["api_indices"]}
        source = workspace["notes"]["sources"][note["source"]] if note else None
        url = doc["url"] if doc else source["url"] + "#" + note["anchor"] if note else contract["provenance"]["url"] if contract else None
        if url is None and catalog_fact:
            url = catalog_fact['source']['url']
        # Short parameter types disambiguate observed overloads; the descriptor
        # and fully qualified types remain in the row's expanded information.
        parameters = ", ".join(t.rsplit(".", 1)[-1] for t in p.parameter_types)
        rows.append({"api": api, "doc": doc, "note": note, "contract": contract,
                     "detail": api_detail_fields(api.get("signature"), doc, contract),
                     "name": p.owner.rsplit(".", 1)[-1] + "." + p.method,
                     "parameters": "(" + parameters + ")" if overloads[p.owner, p.method] > 1 else "",
                     "fact": fact, "brief": fact.split(". ", 1)[0], "function_detail": fact.partition(". ")[2],
                     "url": url, "checks": list(checks.values())})
    return rows
