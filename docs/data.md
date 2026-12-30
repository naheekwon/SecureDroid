# 분석 데이터

## 입력 형식

[등록 도구](../tools/import_sample_data.py)는 [기록된 SHA-256](source-manifest.json)과 일치하는 `final_test_data.csv`만 받습니다. 원본 CSV와 APK, 특징 추출 도구는 저장소에 포함되지 않습니다. [데이터 등록 방법](setup.md#데이터-등록)

- CSV에는 헤더를 제외한 36,000개 행과 순서가 고정된 API 특징 열 1,848개가 있습니다.
- 샘플 번호는 0부터 시작하는 데이터 행 번호입니다. 샘플 23은 24번째 행입니다.
- 특징값이 양수인 API를 관측 API로 봅니다. 이 값만으로 실행 시점의 호출 횟수, 인자, 데이터 흐름은 알 수 없습니다.

## 기준 그래프와 통계

| 용도 | API | 간선 | 커뮤니티 |
| --- | ---: | ---: | ---: |
| [분석용 기준 그래프](../graduation/artifacts/reference_2014_2016_dev2017_v1/assets.json) | 1,848 | 30,000 | 1,025 |
| [홈페이지 소개용 그래프](../graduation/web/static/api-community-preview.json) | 248 | 893 | 41 |

분석에는 기준 그래프의 간선, API별 커뮤니티와 차수 중심성을 사용합니다. H, R, C를 표준화할 때는 같은 파일의 `baseline`에 저장된 지표별 평균과 표준편차를 사용합니다. 커뮤니티를 제외한 뒤에도 이 기준은 유지됩니다.

홈페이지 그래프는 연구용 샘플 그래프 30개와 API 목록에서 발췌한 시각화 자료입니다. 점수 계산에는 사용하지 않습니다.

## 보안 점검 자료

관측 API와 기능 설명으로 [공식 문서 색인](../graduation/artifacts/security-search-2026-11-08-night-rc1/index.json)을 검색하고 [추천 정책](../graduation/knowledge/retrieval_policy.json)에 따라 점검 항목을 선별합니다. 추천 항목의 적용 여부는 실제 코드에서 확인해야 합니다. [자료 출처](../NOTICE.md)
