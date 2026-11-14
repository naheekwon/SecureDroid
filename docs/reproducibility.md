# Reproducibility

## Versions

이 저장소는 검증된 `20261113-demo-r15-run-button` 배포본의 코드·정책·기준 자산에서 분리했습니다. 독립 실행 진입점과 상대 경로 설정을 추가했으며, 계산·추천 모듈은 그대로 보존했습니다.

- 서비스 점수: `structural-deviation-l1-v1`
- 추천 엔진: `official-evidence-retrieval-v2`
- 실제 경로·정책·인덱스 버전: [settings.json](../settings.json)
- 원본 배포 버전과 복사된 파일별 SHA-256: [source-manifest.json](source-manifest.json)

이전 연구 점수와 실험 모듈이 코드에 남아 있어도 일반 사용자 흐름은 S·ΔS입니다. 과거 결과를 새 점수 결과로 이름만 바꾸지 않습니다. GitHub 변경과 공개 웹사이트 배포는 별도이며, 저장소를 수정하거나 push해도 공개 사이트가 자동으로 변경되지는 않습니다.

## Structure

```text
app.py                    독립 Flask 실행 진입점
settings.json             경로·점수·추천 버전 설정
auto_xai_layer.py         재사용하는 구조 지표 계산 모듈
graduation/core/          S·ΔS, API 기능 해석, 공식 근거 검색
graduation/web/           Flask 라우트·템플릿·정적 파일
graduation/knowledge/     설명·정책 정의
graduation/artifacts/     고정 자산·공식 문서 인덱스
graduation/outputs/       로컬 결과·캐시 (Git 제외)
data/                     로컬 CSV (Git 제외)
tools/                    데이터 등록·설치·연결 확인
tests/                    패키지·샘플 선택 회귀 검사
```

`graduation` 패키지 이름은 import 호환성을 위해 유지했습니다. 상위 연구 폴더나 기존 Git 이력에 의존하지 않습니다. `auto_xai_layer.py`의 연구 CLI를 웹 서버가 실행하는 것은 아닙니다.

## Recorded verification

[verification.json](verification.json)은 저장소 분리 시 기록한 검증 결과입니다.

- 패키지 검사 7개 통과, 복사한 코드·자산 150개 해시 일치
- 실제 Sample 23 분석, 중복 요청 처리, 커뮤니티 전환, 직접 URL 조회, 잘못된 입력 처리 확인
- Sample 23: S = 1.1714790659997685, C2 제외 후 S = 0.763608093919631, ΔS = 0.40787097208013745
- C2 관측 API 55개, 공식 점검 문서 MASTG-TEST-0227·0232·0398 연결 확인
- Gunicorn HTTP 응답과 정상 종료 확인

이는 한 샘플을 포함한 설치·웹 연결 검증입니다. 전체 데이터의 추천 정확도나 취약점 탐지 성능을 검증한 수치가 아닙니다. README의 새 화면 촬영은 [별도 기록](screenshots.md)으로 구분하며 위 검증 파일을 덮어쓰지 않습니다.

## Commands

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
python tools/check_install.py --require-data
```

설치 검사에 사용하는 해시는 당시 기준 코드·자산에 대한 것입니다. 애플리케이션을 수정했다면 불일치를 무조건 무시하거나 해시만 갱신하지 말고 변경 범위와 검증을 별도 기록하세요.

`tools/verify_workflow.py`는 실제 Sample 23 분석과 저장을 수행하고 `docs/verification.json`을 갱신합니다. 단순 설치 확인용 명령은 아니므로, 재실행 시 기존 기록을 백업하고 별도 로컬 저장소를 사용하세요.
