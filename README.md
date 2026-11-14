[![SecureDroid 메인 화면](docs/images/home.webp)](docs/images/originals/home.png)

# SecureDroid

안드로이드 앱의 API 구조 편차와 커뮤니티 제외 민감도를 분석하는 웹 도구입니다.
관측된 API의 기능을 공식 문서에 근거한 조건부 보안 점검에 연결해, 먼저 살펴볼 대상과 확인할 내용을 함께 보여줍니다.

[웹사이트 열기](https://unfilled-dragonfly-establish.ngrok-free.dev/) · [로컬 실행](#quick-start)

## Preview

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/originals/overview.png"><img src="docs/images/overview.webp" width="100%" alt="Inside Android: Android와 API 사용 구조 소개"></a>
      <p>Overview — Android와 API 기능 소개</p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/originals/community-graph.png"><img src="docs/images/community-graph.webp" width="100%" alt="API Community Graph: 소개용 발췌 그래프, 248 APIs와 41 communities"></a>
      <p>Graph — 분석 기준과 별개인 소개용 발췌</p>
    </td>
  </tr>
</table>

[![샘플 검색·선택과 분석 기록 화면](docs/images/sample-analysis.webp)](docs/images/originals/sample-analysis.png)

Sample analysis — 번호로 샘플을 찾아 분석하거나 저장된 결과를 다시 엽니다.

[![Sample 23의 C2 선택, 관측 API 그래프와 S·ΔS 비교](docs/images/sample-23.webp)](docs/images/originals/sample-23.png)

Sample 23 — C2의 관측 API 55개를 제외하면 S가 1.1715에서 0.7636으로 감소합니다.

[![Sample 23 C2의 추천 점검: 지지 API·점검 조건·공식 근거](docs/images/security-checks.webp)](docs/images/originals/security-checks.png)

Security checks — 관측 API와 WebView·암호·URL 처리 점검의 공식 근거를 함께 확인합니다.

이미지를 클릭하면 고해상도 원본을 볼 수 있습니다. [촬영 정보와 두 그래프의 차이](docs/screenshots.md)

## How it works

**샘플 선택 → 구조 편차 확인 → 커뮤니티 탐색 → API 기능·점검·공식 근거 확인**

- **Structure** — 고정된 기준 통계와 세 구조 지표를 비교해 구조 편차 점수 S를 계산합니다.
- **Communities** — 관측 API를 커뮤니티별로 제외하고 ΔS를 비교합니다. 양의 ΔS를 우선 표시하며, 음수·동률 대상도 탐색할 수 있습니다.
- **Evidence** — 관측 API와 공식 기능 설명으로 저장된 문서 인덱스를 검색하고, 프로젝트의 적용 조건에 따라 점검을 선별합니다. 지지 API·출처 구절·미확인 조건을 함께 제공합니다.

<details>
<summary>S와 ΔS의 계산</summary>

```text
z_m = (m − 기준 평균_m) / 기준 표준편차_m
S   = 0.5|z_H| + 0.3|z_R| + 0.2|z_C|
ΔS  = 원본 S − 커뮤니티 제외 후 S
```

- **H**: 관측 API의 커뮤니티 분포 엔트로피
- **R**: 관측 API 사이의 간선 중 서로 다른 커뮤니티를 잇는 간선의 비율
- **C**: 관측 API의 평균 차수 중심성 — 고정 기준 그래프에서 계산된 중심성을 사용

특징 값이 양수인 API를 관측 API로 취급합니다. 제외 전후에도 기준 그래프·커뮤니티·통계는 고정합니다.
양의 ΔS는 제외 후 편차 감소, 음의 ΔS는 편차 증가를 뜻합니다.
ΔS는 제외 실험의 민감도이며 가산적인 기여율이나 실제 인과 효과가 아닙니다.

계산 구현: [구조 편차 점수](graduation/core/structure_deviation.py) · [구조 지표](auto_xai_layer.py)

</details>

## Quick start

**Python 3.10 · Linux/WSL** 기준입니다. Flask 하나로 화면과 분석을 제공하며 별도 프론트 빌드는 없습니다.

**1. 설치**

```bash
git clone https://github.com/naheekwon/SecureDroid.git
cd SecureDroid
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/check_install.py
```

`requirements.txt`는 버전을 고정한 `requirements.lock`을 불러옵니다.

**2. 로컬 데이터 등록**

**원본 CSV는 저장소에 포함되지 않습니다. 실제 분석에는 이 버전에 대응하는 `final_test_data.csv`가 필요합니다.**
아래 경로를 이미 보유한 CSV의 위치로 바꿔 실행하세요.

```bash
python tools/import_sample_data.py /path/to/final_test_data.csv
python tools/check_install.py --require-data
```

등록 도구는 해시를 확인하고 `data/final_test_data.csv`에 복사합니다. 다른 버전의 CSV는 등록하지 않으며, 샘플 데이터나 기존 분석 기록을 자동으로 내려받지 않습니다. [데이터 안내](docs/data.md)

**3. 실행**

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py
```

홈페이지: **http://127.0.0.1:5090/** · 샘플 분석: **http://127.0.0.1:5090/sensitivity**

기본 포트는 `5090`이며 `python app.py --port 5091`처럼 바꿀 수 있습니다.
Gunicorn 실행과 경로 설정은 [실행 문서](docs/setup.md)를 참고하세요.

## Scope

- 사전 추출된 API 특징을 분석합니다. 관측 여부를 호출 횟수나 실제 실행으로 해석하지 않습니다.
- S·ΔS는 세 구조 지표에 대한 비교이며 악성 확률이나 취약점 심각도가 아닙니다.
- 추천은 추가 확인을 위한 조건부 점검입니다. 실제 인자·설정·취약성을 확정하지 않으며, 근거가 부족해도 구조 분석과 API 탐색은 유지합니다.

## Documentation / Credits

- [설치·설정·Gunicorn 실행](docs/setup.md)
- [데이터 요구사항과 사용 범위](docs/data.md)
- [구조·검증·버전 기록](docs/reproducibility.md) · [실행 검증 기록](docs/verification.json)
- [코드·자산 출처와 해시](docs/source-manifest.json) · [스크린샷 원본·촬영 정보](docs/screenshots.md)
- [NOTICE](NOTICE.md) · [이미지·폰트·아이콘 출처](graduation/web/static/ASSETS.md)

공식 자료의 원문은 각 제공 기관의 저작물이며, 한국어 요약과 연결 판단은 프로젝트에서 작성했습니다.
샘플 데이터와 제3자 자료의 사용 조건은 [NOTICE](NOTICE.md)를 확인하세요.
