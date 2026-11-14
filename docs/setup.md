# Run locally

README의 [Quick start](../README.md#quick-start)가 기본 실행 방법입니다. Python 3.10과 Linux/WSL 환경에서 확인했으며 프론트 빌드는 필요하지 않습니다.

## Dependencies

`requirements.txt`는 `-r requirements.lock`으로 고정 의존성 목록을 읽습니다. 둘을 따로 설치할 필요는 없습니다. 프로젝트 전용 가상환경을 사용하세요.

`tools/check_install.py`는 기준 코드·자산의 해시를 검사합니다. CSV가 없으면 그 사실을 알리고, `--require-data`를 지정하면 CSV가 없을 때 실패합니다. CSV가 있으면 해시·행 수·특징 순서도 확인합니다. 분석이나 학습을 실행하는 명령은 아닙니다.

## Flask

저장소 루트에서 실행합니다.

```bash
source .venv/bin/activate
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py
```

`app.py`의 기본 주소는 `http://127.0.0.1:5090/`입니다. 다른 로컬 포트는 `--port 5091`로 지정합니다. 디버그와 자동 재로딩은 꺼져 있으며 템플릿을 수정한 뒤에는 직접 재시작해야 합니다.

## Gunicorn

Flask 개발 서버 대신 기존 Gunicorn 설정으로 실행할 수도 있습니다.

```bash
source .venv/bin/activate
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  gunicorn --config gunicorn.conf.py 'app:create_app()'
```

`gunicorn.conf.py`는 기본 `127.0.0.1:5090`, worker 1개, thread 2개를 사용합니다. Gunicorn의 포트는 `PORT` 환경변수로 변경합니다. Flask 명령과 Gunicorn 명령은 대체 실행 방식이므로 같은 포트에서 동시에 실행하지 않습니다.

이 명령은 로컬 실행용이며 공개 터널이나 외부 서비스를 생성·교체하지 않습니다. 현재 배포 사이트의 실행 환경과 이 저장소는 분리되어 있습니다.

## Paths and local records

`settings.json`의 상대 경로는 `app.py`가 있는 저장소 루트를 기준으로 해석합니다.

- 샘플 CSV: `data/final_test_data.csv`
- 새 분석 결과·캐시·표시 기록: `graduation/outputs/local/`
- 로컬 세션 키: `.local/session.key` — 최초 실행 시 생성, 파일 권한 `0600`

CSV 경로와 결과 저장 위치는 `SECUREDROID_SENSITIVITY_CSV`, `SECUREDROID_SENSITIVITY_STORE`로 덮어쓸 수 있습니다. **결과 저장소는 이 저장소의 `graduation/outputs/` 안에 있어야 합니다.** 서로 다른 실행에서 기록을 격리할 때 별도 하위 폴더를 사용하세요.

```bash
SECUREDROID_SENSITIVITY_STORE=graduation/outputs/local-preview \
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python app.py --port 5091
```

CSV·결과·캐시·세션 키는 Git 제외 대상입니다. 기존 결과 파일은 URL 조회에 사용되므로 표시 목록을 정리한다는 이유로 삭제하지 마세요. [데이터 안내](data.md)
