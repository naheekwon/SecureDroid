# SecureDroid

안드로이드 앱의 API 구조 편차와 커뮤니티 제외 민감도를 분석하고,
관측 API의 기능을 공식 문서에 근거한 조건부 보안 점검으로 연결하는 졸업작품입니다.

현재 웹앱은 **이미 추출된 API 특징 CSV**를 분석합니다. APK 업로드·특징 추출,
LLM 호출, 취약점 확정 기능은 제공하지 않습니다.

## 주요 흐름

샘플 선택 → 구조 편차 점수 확인 → 커뮤니티 선택 → 관측 API 기능과 관련 점검·공식 근거 확인

- `S = 0.5|z_H| + 0.3|z_R| + 0.2|z_C|`
- `ΔS = S_original − S_without_community`
- 고정 기준 그래프·커뮤니티·통계와 버전이 고정된 공식 문서 검색 인덱스를 사용합니다.
- 양의 ΔS를 우선 표시하며 음수·동률 커뮤니티도 탐색할 수 있습니다.
- S와 ΔS는 악성 확률·취약점 심각도·가산적인 기여율이 아닙니다.
- API 관측만으로 실행 여부·전달 인자·취약 조건을 확인한 것으로 해석하지 않습니다.

## 설치

Python 3.10, Linux/WSL 환경을 기준으로 구성했습니다. 별도 프론트 개발 서버는 필요하지 않습니다.

```bash
cd SecureDroid
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/check_install.py
```

현재 배포본 `20261113-demo-r15-run-button`의 코드·정책·기준 자산에서 분리했습니다.
분석 및 추천 모듈의 파일 내용은 그대로 유지하며, 독립 실행을 위한 진입점과 상대 경로 설정만 추가했습니다.
출처 버전과 파일 해시는 [docs/source-manifest.json](docs/source-manifest.json)에 기록되어 있습니다.

## 기존 샘플 데이터 준비

원본 특징 CSV는 Git에 포함하지 않습니다. 코드와 필수 기준 자산·검색 인덱스는 포함되어 있지만,
**GitHub에서 clone한 직후에는 로컬 특징 CSV를 준비해야 실제 샘플 분석이 가능합니다.**
저장된 과거 분석 결과·시연 기록·사용자 인증 정보는 포함하지 않습니다.

이미 보유한 해당 버전의 `final_test_data.csv`를 다음 명령으로 등록합니다.

```bash
python tools/import_sample_data.py /path/to/final_test_data.csv
python tools/check_install.py --require-data
```

도구는 파일 해시를 확인한 뒤 `data/final_test_data.csv`로 복사하며 기존의 다른 파일을 덮어쓰지 않습니다.
샘플 ID는 이 CSV의 0-based 행 번호입니다. 36,000행과 API 특징 1,848개를 사용하며,
기존 검증에서는 유효 입력 35,777행·빈 특징 입력 223행이 확인되었습니다.
빈 입력은 정상 분석 결과나 안전 판정으로 대체하지 않습니다.

원본 학습 CSV는 이미 만들어진 고정 자산으로 웹앱을 실행할 때 필요하지 않습니다.
기준 자산을 다시 학습·구축하는 연구 실험은 이 배포용 저장소의 실행 범위에 포함하지 않습니다.

## 실행

```bash
source .venv/bin/activate
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py --port 5090
```

접속 주소: **http://127.0.0.1:5090/sensitivity**

Gunicorn으로 실행할 경우:

```bash
source .venv/bin/activate
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  gunicorn --config gunicorn.conf.py 'app:create_app()'
```

두 명령은 대체 실행 방식이므로 같은 포트에서 동시에 실행하지 않습니다.
기본 실행은 로컬 전용이며 디버그·연구 관리 화면은 꺼져 있습니다.
기존 공개 서비스·터널·분석 기록과 연결하거나 교체하지 않습니다.

## 구조

```text
SecureDroid/
├── app.py                   # 독립 Flask 실행 진입점
├── settings.json            # 상대 경로·고정 버전 설정
├── requirements.lock        # 배포본 의존성 버전
├── auto_xai_layer.py        # 재사용하는 기존 구조 지표 계산 모듈
├── graduation/
│   ├── core/                # S·ΔS, API 해석, 공식 근거 검색
│   ├── web/                 # Flask 라우트, templates, static
│   ├── knowledge/           # 기존 설명·정책 정의
│   ├── artifacts/           # 실행용 고정 자산·문서 인덱스
│   └── outputs/             # 로컬에서 새로 생성한 결과 (Git 제외)
├── data/                    # 원본 샘플 CSV (Git 제외)
├── tools/                   # 입력 등록·패키지 무결성 확인
├── tests/                   # 패키지·샘플 선택 관련 검사
└── docs/                    # 버전·검증·출처 정보
```

기존 `graduation` Python 패키지 이름은 import 호환성을 위해 유지했습니다.
상위 연구 폴더나 기존 Git 이력에 대한 의존성은 없습니다.
`auto_xai_layer.py`는 계산 재현을 위한 공유 모듈이며, 그 파일의 연구 CLI를 웹 서버가 실행하지 않습니다.

## 확인

```bash
python -m unittest discover -s tests -v
python tools/check_install.py --require-data
```

이 검사는 설치·연결·입력 처리 확인이며 추천 정확도나 취약점 탐지 성능 평가가 아닙니다.
분리 작업에서 실제 확인한 항목은 [docs/verification.json](docs/verification.json)에 기록합니다.

## 데이터와 출처

- 검색은 저장된 공식 자료 인덱스를 대상으로 하며 요청마다 인터넷을 검색하지 않습니다.
- 실행용 문서 본문·출처·해시를 보존했습니다. 대용량 원문 수집 아카이브와 전수 평가 기록은 기존 연구 작업 공간에 보존합니다.
- 제3자 문서·라이브러리·폰트·아이콘의 출처는 [NOTICE.md](NOTICE.md)를 확인하세요.
- 이 저장소 공개가 샘플 데이터나 제3자 자료의 별도 사용 권한을 부여하지는 않습니다.

## GitHub 갱신

```bash
git status
git add app.py settings.json graduation/web README.md docs
git diff --cached --stat
git commit -m "Update SecureDroid"
git push
```

GitHub 업로드와 공개 웹사이트 배포는 별도입니다. 이 저장소를 수정하거나 push해도 기존 공개 사이트는 바뀌지 않습니다.
