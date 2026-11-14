# Screenshots

README의 이미지는 2026-11-14에 이 저장소의 Flask 앱을 로컬에서 실행해 촬영했습니다. 첨부 이미지의 화면을 참고했으며, 캡처 도구 알림이 없는 실제 브라우저 화면을 새로 저장했습니다. 추천 점검 화면은 다른 사진의 비율에 맞추지 않고 세로 비율 그대로 추가했습니다.

## Capture

- Chromium, 기본 1,800 × 1,000 CSS px 뷰포트, device scale factor 2
- 추천 점검은 1,440 × 1,100 뷰포트에서 C2의 추천 영역만 촬영한 1,836 × 2,064 PNG이며, 자르거나 여백을 추가하지 않고 원래 비율로 단독 배치
- 원본 PNG: [images/originals/](images/originals/)
- README 사본: `images/*.webp` — 무손실 WebP, PNG와 동일한 픽셀 내용
- Overview와 API Community Graph는 검정 여백만 추가하여 동일한 3,600 × 1,800 캔버스에 배치
- 샘플 선택·결과는 필요한 화면 영역만 촬영하고, 글자가 작아지는 것을 피하려고 각각 전체 너비로 표시
- 폰트·이미지 로딩과 그래프 노드 렌더링을 기다린 뒤 촬영; 글자·점수·그래프·스타일을 변경하거나 생성형 이미지로 다시 만들지 않음

촬영 대상은 코드 커밋 `5d1af664a1d04bf205993614fdc1af0514507248`의 앱입니다. 캡처를 위한 DOM·CSS 덮어쓰기를 사용하지 않았습니다. 브라우저 이미지와 촬영 메타데이터의 해시는 [images/manifest.json](images/manifest.json)에 기록했습니다.

## Saved result

기존 [실행 검증 기록](verification.json)의 실제 Sample 23 결과를 독립 로컬 저장소에 복사하여 조회했습니다. 결과를 다시 계산하거나 점수·분석 시각을 편집하지 않았으며, 공개 서비스·기존 분석 기록은 변경하지 않았습니다.

- 선택 커뮤니티 C2: 관측 API 55개
- 원본 S: 1.1714790659997685
- 제외 후 S: 0.763608093919631
- ΔS: 0.40787097208013745
- 추가 추천 화면: WebView 디버깅 설정·대칭 암호 모드/패딩·WebView URL 처리 점검과 지지 API 및 MASTG-TEST-0227·0232·0398 공식 근거

샘플 선택 화면에는 캡처 저장소에 있는 **실제 Sample 23 기록 한 건**이 표시됩니다. 공개 사이트의 다섯 시연 기록을 복제하거나 가짜 목록을 만들지 않았습니다. 스크린샷과 같은 기록은 clone 직후 제공되지 않습니다.

## Two graphs

홈페이지의 [api-community-preview.json](../graduation/web/static/api-community-preview.json)은 `mode: archived_graph_excerpt`, `recomputed: false`인 저장 그래프 발췌본입니다. 잘린 API 목록과 저장된 그래프 발췌를 합친 소개용 자료이며, **248 APIs · 893 links · 41 communities**를 표시합니다. 소스 파일과 한계는 JSON의 `sources`, `limitations`에 보존되어 있습니다.

분석은 별도의 [고정 기준 자산](../graduation/artifacts/reference_2014_2016_dev2017_v1/assets.json)에 있는 **1,848 APIs · 1,025 communities**를 사용합니다. 두 그래프를 동일한 그래프로 간주하거나 홈페이지의 노드 위치·밝기를 분석 영향도로 해석하지 않습니다. Sample 23의 결과 그래프는 이 샘플에서 관측된 선택 커뮤니티 API 55개를 보여줍니다.

## Display check

문서 상대 경로와 이미지 파일을 검사하고, GitHub Markdown API의 렌더링 결과를 로컬 브라우저에서 넓은 화면과 좁은 화면으로 확인했습니다. 이 검사는 실제 GitHub 저장소 페이지의 UI 전체를 직접 확인한 것과 구분합니다. 검증 세부 결과는 [readme-check.json](readme-check.json)에 기록했습니다. 로컬 미리보기에는 서버에 없는 한글 폰트를 보완했으며, README에 별도 폰트나 스타일을 추가하지 않았습니다.

README의 공개 사이트 링크는 촬영 당일 SecureDroid HTML의 HTTP 200 응답을 확인했습니다. 서비스 가용성은 실행 서버와 터널 상태에 따라 달라질 수 있습니다.
