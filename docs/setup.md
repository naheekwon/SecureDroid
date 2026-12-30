# 로컬 실행과 테스트

## 설치

Linux 또는 WSL에서 Python 3.10을 사용합니다. 저장소 루트에서 가상환경을 만들고 의존성을 설치합니다.

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/check_install.py
```

[requirements.txt](../requirements.txt)는 [requirements.lock](../requirements.lock)에 고정된 버전을 설치합니다. 프런트엔드 빌드는 필요 없습니다.

설치 검사는 [파일별 SHA-256](source-manifest.json)을 대조합니다. CSV가 없으면 안내 문구를 출력하고, 있으면 파일 해시와 행 수, API 열 순서까지 확인합니다.

## 데이터 등록

샘플 분석에는 [원본 특징 데이터](data.md)가 필요합니다. 아래 경로를 보유한 CSV 경로로 바꿉니다.

```bash
python tools/import_sample_data.py /path/to/final_test_data.csv
python tools/check_install.py --require-data
```

등록 도구는 해시가 일치하는 파일을 `data/final_test_data.csv`로 복사합니다. 대상 위치에 다른 파일이 있으면 중단합니다. `--require-data`를 지정하면 CSV가 없어도 검사가 실패합니다.

## Flask

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py
```

기본 주소는 [http://127.0.0.1:5090/](http://127.0.0.1:5090/)입니다. 포트는 `python app.py --port 5091`처럼 지정합니다. 자동 재시작이 꺼져 있어 템플릿을 수정한 뒤에는 서버를 재시작해야 합니다.

## Gunicorn

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 gunicorn --config gunicorn.conf.py 'app:create_app()'
```

[기본 설정](../gunicorn.conf.py)은 워커 1개, 스레드 2개입니다. Flask와 같은 주소를 사용하므로 동시에 실행하려면 `PORT` 환경 변수로 Gunicorn 포트를 변경합니다.

## 로컬 파일

[settings.json](../settings.json)의 상대 경로는 저장소 루트를 기준으로 합니다. 첫 실행 시 세션 키를 `.local/session.key`에 생성합니다. 분석 결과와 캐시, 조회 기록은 `graduation/outputs/local/`에 저장합니다.

서버의 CSV 경로는 `SECUREDROID_SENSITIVITY_CSV`로 지정할 수 있습니다. 결과 경로는 `SECUREDROID_SENSITIVITY_STORE`로 지정하며 `graduation/outputs/` 아래에 두어야 합니다.

## 테스트

CSV 없이 기본 테스트를 실행할 수 있습니다. 경로와 버전 설정, 홈페이지와 정적 파일 응답, 샘플 번호 검색과 페이지 처리를 확인합니다.

```bash
python -m unittest discover -s tests -v
```

원본 CSV를 등록한 뒤에는 별도 결과 폴더에서 [통합 검사](../tools/verify_workflow.py)를 실행합니다. 새로 연 터미널에서는 먼저 `source .venv/bin/activate`로 가상환경을 활성화합니다.

```bash
python tools/check_install.py --require-data
SECUREDROID_SENSITIVITY_STORE=graduation/outputs/workflow python tools/verify_workflow.py
```

통합 검사는 샘플 23의 S와 C2 제외 후 S, ΔS, 관측 API 수를 기준값과 비교합니다. 중복 요청 처리, 결과 저장과 재조회, 커뮤니티 전환, MASTG 문서 연결도 확인합니다. 실행 결과는 Git에서 제외한 `docs/verification.json`에 덮어씁니다. 이 검사는 한 샘플의 분석 흐름을 확인하며 추천 정확도를 평가하지 않습니다.
