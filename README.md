# SecureDroid

안드로이드 앱에서 추출한 API를 분석해 보안 점검 항목을 추천하는 웹 도구입니다.

[웹 데모](https://unfilled-dragonfly-establish.ngrok-free.dev/) · [로컬 실행](#로컬-실행)

## 분석 예시

앱의 API 사용 패턴이 기준에서 벗어난 정도를 **구조 편차 점수**(S)로 나타냅니다. API 그룹(커뮤니티)을 하나씩 제외하고 S를 다시 계산해 점수가 낮아진 그룹을 먼저 보여줍니다.

샘플 23에서 `C2`에 속한 API 55개를 제외하면 S가 **1.1715에서 0.7636으로** 낮아집니다(ΔS = 0.4079).

[![샘플 23의 API 그래프와 C2 제외 전후의 점수 비교](docs/images/sample-23.webp)](docs/images/originals/sample-23.png)

`C2`를 선택하면 WebView, 암호화, URL 처리에 관한 점검 항목을 볼 수 있습니다. 각 항목에는 근거가 된 API와 공식 문서의 관련 구절, 코드에서 확인할 조건이 함께 표시됩니다.

[![샘플 23의 보안 점검 항목과 근거 문서](docs/images/security-checks.webp)](docs/images/originals/security-checks.png)

S와 ΔS만으로 앱의 악성 여부를 판단할 수 없습니다. 실제 취약점이 있는지는 코드에서 API에 전달한 값과 설정을 확인해야 합니다.

<details>
<summary>분석 방법과 계산식</summary>

CSV에서 특징값이 양수인 API를 분석 대상으로 삼습니다. 이 정보만으로는 앱 실행 중 실제 호출 여부나 횟수를 알 수 없습니다.

| 지표 | 계산 방법 |
| --- | --- |
| H | 커뮤니티별 API 분포의 엔트로피 |
| R | 분석 대상 API 사이의 간선 중 서로 다른 커뮤니티를 잇는 간선의 비율 |
| C | 기준 그래프에서 계산한 각 API의 차수 중심성 평균 |

각 지표를 기준 데이터의 평균과 표준편차로 표준화한 뒤 절댓값에 가중치를 곱해 더합니다.

```text
z_m = (m − 기준 평균_m) / 기준 표준편차_m
S   = 0.5|z_H| + 0.3|z_R| + 0.2|z_C|
ΔS  = 원본 S − 그룹 제외 후 S
```

그룹을 제외할 때도 기준 그래프와 커뮤니티 구분, 기준 통계는 고정합니다. ΔS가 양수면 제외 후 편차가 줄고, 음수면 늘어납니다. ΔS는 각 그룹을 따로 제외한 결과이므로 그룹별 기여율로 해석할 수 없습니다.

점검 항목은 앱에서 추출한 API와 해당 API의 기능 설명으로 문서 색인을 검색한 뒤, 각 항목의 적용 조건에 따라 선별합니다.

[점수 계산 코드](graduation/core/structure_deviation.py) · [지표 계산 코드](auto_xai_layer.py)

</details>

<details>
<summary>다른 화면 보기</summary>

[![SecureDroid 메인 화면](docs/images/home.webp)](docs/images/originals/home.png)

[![샘플 번호 검색과 이전 분석 기록 조회](docs/images/sample-analysis.webp)](docs/images/originals/sample-analysis.png)

[Android와 API 소개](docs/images/originals/overview.png) · [소개용 API 그래프](docs/images/originals/community-graph.png) · [화면 설명](docs/screenshots.md)

</details>

## 로컬 실행

Linux 또는 WSL에서 Python 3.10을 사용합니다. Flask로 실행하며 별도 프론트엔드 빌드는 필요하지 않습니다.

**샘플 분석에는 `final_test_data.csv`가 필요합니다.** 이 파일은 저장소에 포함되어 있지 않습니다. [데이터 안내](docs/data.md)

### 1. 설치

```bash
git clone https://github.com/naheekwon/SecureDroid.git
cd SecureDroid
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/check_install.py
```

### 2. 데이터 등록

`/path/to/final_test_data.csv`를 실제 파일 경로로 바꿔 실행합니다. 등록 도구는 해시가 일치하는 파일만 `data/final_test_data.csv`로 복사합니다.

```bash
python tools/import_sample_data.py /path/to/final_test_data.csv
python tools/check_install.py --require-data
```

### 3. 서버 실행

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py
```

[홈](http://127.0.0.1:5090/) · [샘플 분석](http://127.0.0.1:5090/sensitivity) · [포트 변경 및 Gunicorn 설정](docs/setup.md)
