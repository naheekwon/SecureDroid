# SecureDroid

안드로이드 앱의 API 사용 구조를 분석하고, OWASP 및 CWE 등 공식 보안 문서를 기반으로 점검 항목을 추천하는 웹 애플리케이션입니다.

[웹 데모](https://unfilled-dragonfly-establish.ngrok-free.dev/) · [로컬 실행](#로컬-실행) · [분석 데이터](docs/data.md)

## 분석 방법

안드로이드 앱에서 추출한 API 특징을 바탕으로 API 공출현 그래프와 커뮤니티 구조를 분석합니다.

- **구조 편차 분석** — API의 커뮤니티 분포, 커뮤니티 간 연결 비율, 평균 차수 중심성을 기준 데이터와 비교해 구조 편차 점수(S)를 계산합니다.
- **커뮤니티별 민감도 분석** — 각 커뮤니티에 속한 API를 하나씩 그룹 단위로 제외하고 점수 변화량(ΔS)을 비교합니다.
- **보안 점검 항목 추천** — 관측된 API의 기능과 관련된 보안 문서를 검색하고, 적용 조건에 따라 점검 항목과 근거를 제공합니다.

## 분석 예시

샘플 23에서 관측된 API 351개 중 커뮤니티 `C2`에 속한 55개를 제외하면 구조 편차 점수가 1.1715에서 0.7636으로 감소합니다.

| 분석 항목 | 결과 |
| --- | ---: |
| 전체 관측 API | 351개 |
| C2 관측 API | 55개 |
| 기존 구조 편차 점수(S) | 1.1715 |
| C2 제외 후 구조 편차 점수 | 0.7636 |
| 점수 변화량(ΔS) | +0.4079 |

[![샘플 23의 API 그래프와 C2 제외 전후 점수](docs/images/sample-23.webp)](docs/images/originals/sample-23.png)

### 보안 점검 항목

`C2`에서 관측된 API를 바탕으로 WebView 디버깅 설정, 암호화 방식, URL 처리 범위에 관한 점검 항목을 확인할 수 있습니다.

| 관측 API | 점검 항목 | 관련 보안 기준 |
| --- | --- | --- |
| `WebView.setWebContentsDebuggingEnabled` | 출시 빌드의 WebView 디버깅 활성화 여부 | OWASP MASTG-TEST-0227 |
| `Cipher.getInstance` | 대칭키 암호화 모드 및 패딩 설정 | OWASP MASTG-TEST-0232 |
| `WebViewClient.shouldInterceptRequest` | URL 처리 방식 및 리소스 접근 허용 범위 | OWASP MASTG-TEST-0398 |

[![샘플 23의 보안 점검 항목과 공식 문서 근거](docs/images/security-checks.webp)](docs/images/originals/security-checks.png)

각 점검 항목에는 관련 API의 기능, 공식 문서의 근거와 실제 코드에서 확인해야 할 조건이 표시됩니다.

구조 편차 점수는 API 사용 구조의 차이를 나타냅니다. 악성 여부나 취약점의 존재를 판단하려면 실제 코드의 인자와 설정을 추가로 확인해야 합니다.

## 주요 화면

<details>
<summary>메인 화면</summary>

[![SecureDroid 메인 화면](docs/images/home.webp)](docs/images/originals/home.png)

[Android와 API 소개](docs/images/originals/overview.png) · [API 커뮤니티 그래프](docs/images/originals/community-graph.png)

</details>

<details>
<summary>샘플 선택 및 분석 기록</summary>

[![샘플 검색 및 이전 분석 기록 조회](docs/images/sample-analysis.webp)](docs/images/originals/sample-analysis.png)

</details>

## 점수 계산

<details>
<summary>구조 편차 점수(S)와 커뮤니티 제외 민감도(ΔS)</summary>

API 공출현 관계를 PPMI로 계산하고 Louvain 알고리즘으로 커뮤니티를 구성합니다. 분석에는 사전에 구축한 기준 그래프와 통계를 사용합니다.

| 지표 | 정의 |
| --- | --- |
| H | 관측 API의 커뮤니티 분포 엔트로피 |
| R | 관측 API 사이의 간선 중 서로 다른 커뮤니티를 잇는 간선의 비율 |
| C | 기준 그래프에서 계산한 관측 API의 평균 차수 중심성 |

각 지표를 기준 데이터의 평균과 표준편차로 표준화한 뒤 가중합을 계산합니다.

```text
z_m = (m − 기준 평균_m) / 기준 표준편차_m

S  = 0.5|z_H| + 0.3|z_R| + 0.2|z_C|

ΔS = 원본 S − 커뮤니티 제외 후 S
```

커뮤니티를 제외할 때도 기준 그래프와 커뮤니티 구분, 기준 통계는 고정합니다.

- ΔS > 0 : 커뮤니티 제외 후 구조 편차 감소
- ΔS < 0 : 커뮤니티 제외 후 구조 편차 증가

각 커뮤니티를 독립적으로 제외해 계산하므로 ΔS를 전체 점수에 대한 기여율로 해석할 수 없습니다.

[구조 지표 계산](auto_xai_layer.py) · [구조 편차 점수 계산](graduation/core/structure_deviation.py) · [커뮤니티별 분석](graduation/core/community_sensitivity.py)

</details>

## 기술 스택

| 구분 | 사용 기술 |
| --- | --- |
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Data Analysis | NumPy, pandas, NetworkX |
| Visualization | D3.js, Canvas |
| Deployment | Gunicorn |

## 로컬 실행

Python 3.10 및 Linux/WSL 환경을 기준으로 합니다.

```bash
git clone https://github.com/naheekwon/SecureDroid.git
cd SecureDroid

python3.10 -m venv .venv
source .venv/bin/activate

python -m pip install -r requirements.txt
python tools/check_install.py

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py
```

기본 실행 주소는 [http://127.0.0.1:5090](http://127.0.0.1:5090)입니다.

샘플 분석에는 사전에 추출한 API 특징 데이터(`final_test_data.csv`)가 필요합니다. 원본 데이터는 저장소에 포함되어 있지 않습니다.

[설치 및 실행 방법](docs/setup.md) · [데이터 안내](docs/data.md) · [자료 출처 및 라이선스](NOTICE.md)