# MODULE_OVERVIEW

## 1. 문서 목적

이 문서는 `deploy_single_min` 디렉토리 내부 모듈을 실제 코드 기준으로 분해하고, 각 파일과 디렉터리가 시스템 내에서 어떤 역할을 갖는지 설명한다.

## 2. 최상위 디렉터리 구조

```text
deploy_single_min/
  .env
  run.py
  requirements.txt
  PROJECT_OVERVIEW.md
  AGENT_HANDOFF.md
  DETAIL_AI_TRYON_INTEGRATION_PLAN.md
  mvp_api/
  runtime/
  web/
```

## 3. 상위 레벨 모듈 맵

| 경로 | 유형 | 역할 | 비고 |
| --- | --- | --- | --- |
| `run.py` | entrypoint | Flask app export, 배포 환경 import path 보정 | Azure zip deploy 흔적 존재 |
| `.env` | config | 실행 환경변수 | 루트 단일 env source |
| `requirements.txt` | dependency | 서버 및 AI 추론 의존성 정의 | Flask, MediaPipe, Azure Blob, Ultralytics 포함 |
| `mvp_api/` | backend | API, orchestration, settings, storage | 프로젝트 핵심 |
| `web/` | frontend | 카탈로그/상세/스튜디오 UI | 정적 파일 |
| `runtime/` | runtime data | 카탈로그, 모델, 로그, 실시간 기록 | local/blob 혼합 사용 |

## 4. Backend 모듈 상세

### 4.1 `mvp_api/app.py`

가장 중요한 백엔드 파일이다. 현재 사실상 다음 책임을 모두 가진다.

- Flask route registration
- 공통 validation
- 에러 핸들링
- 상품 카탈로그 조회
- photo try-on API orchestration
- capture 업로드/조회
- realtime session 생성/관리
- in-memory analyze job 상태 관리
- UI 정적 파일 전달

### 현실적인 판단

현재 구조에서는 `app.py`가 controller layer를 넘어서 **controller + service coordinator + session manager** 역할을 한다.

### 4.2 `mvp_api/settings.py`

환경변수를 읽어 immutable `Settings` dataclass를 만든다.

주요 설정 범주:

- 공통 앱 설정
- artifact storage 설정
- Azure Blob 설정
- Decart 설정
- photo pipeline 설정
- CORS 설정

### 통합 관점 포인트

- 새로운 LLM 프로젝트를 붙일 때 가장 먼저 확장될 파일이다
- env alias fallback이 이미 구현되어 있어 레거시 변수와 신규 변수를 함께 수용하기 쉽다

### 4.3 `mvp_api/storage.py`

`ArtifactStore`를 통해 runtime artifact를 다룬다.

주요 기능:

- JSON 로그 저장
- overlay 저장
- job metadata 저장
- local file read
- blob upload/download/list
- artifact URL 생성

### 구조적 의미

- 이 모듈이 사실상 runtime storage adapter다
- 다만 photo try-on 쪽은 별도 Blob container 로직을 `PhotoTryOnService` 안에 직접 가지고 있어 완전한 단일 storage abstraction은 아니다

### 4.4 `mvp_api/pipeline.py`

실시간/단건 이미지 분석의 핵심 도메인 로직이다.

역할:

- 이미지 디코드
- MediaPipe landmark 추출
- body shape 분류
- face shape 분류
- emotion 분류
- debug overlay 생성
- quality flags 및 metric 계산

특징:

- heuristic classification 위주
- 별도 학습 모델 서버 없이 프로세스 내에서 실행
- 분석 결과를 JSON 및 이미지 overlay 형태로 남길 수 있음

### 4.5 `mvp_api/photo_tryon_service.py`

사진 기반 virtual try-on pipeline 서비스다.

역할:

- 배경 이미지 목록 조회
- 업로드 사진 segmentation
- YOLO model lazy load
- garment image 다운로드 후 input container 업로드
- CatVTON API 호출
- background composite 생성
- Qwen Gradio Space 호출
- 결과 이미지 Blob 저장

특징:

- 외부 AI 서비스 의존성이 가장 높은 모듈
- storage, image processing, third-party API 호출이 한 클래스에 집중되어 있음

### 4.6 `mvp_api/decart_service.py`

Decart 연동 최소 어댑터다.

역할:

- realtime session 정보 생성
- client token 발급
- mock mode / enabled flag / api key 존재 여부 판정

현재 제한:

- 서버가 직접 실시간 세션을 완성하지는 않음
- 브라우저가 Decart SDK로 최종 연결을 수행함

### 4.7 `mvp_api/schemas.py`

Pydantic schema 집합이다.

역할:

- analyze response model
- decart token/session model
- realtime session state model
- job response model
- classification result model

현실적 의미:

- 이 프로젝트의 사실상 typed API contract source
- 향후 OpenAPI 문서 자동화의 시작점이 될 수 있음

### 4.8 `mvp_api/job_manager.py`

비동기 분석 job manager 구현이다.

기능:

- queue 기반 submit
- worker loop
- disk bootstrap
- result persistence

현재 상태:

- 실제 `app.py`에서 연결되지 않음
- 설계 실험 또는 차기 구조의 흔적으로 보는 것이 맞음

### 4.9 `mvp_api/realtime_manager.py`

실시간 세션 manager 구현이다.

기능:

- async lock 기반 세션 관리
- frame submit
- session start/stop
- realtime log append

현재 상태:

- `app.py`는 이를 사용하지 않고 유사 로직을 직접 구현함
- refactor 대상 또는 향후 manager 분리의 기반 코드로 해석 가능

## 5. Frontend 모듈 상세

### 5.1 `web/index.html`

카탈로그 진입 페이지다.

구성:

- 상단 네비게이션
- 카테고리 사이드바
- 상품 그리드
- 검색
- 챗봇 UI 쉘

특징:

- 실제 챗봇 기능은 연결되지 않았고, UI shell만 존재한다
- LLM 통합 시 첫 번째 진입점이 될 가능성이 높다

### 5.2 `web/detail.html`

상품 상세 페이지이자 사진 기반 try-on UI다.

구성:

- 상품 이미지/메타 정보
- 업로드 버튼
- 배경 선택 그리드
- 결과 영역
- Qwen 카메라 각도 캔버스
- azimuth/elevation slider
- generate/save/share 버튼

### 5.3 `web/studio.html`

실시간 FitStream 스튜디오 페이지다.

구성:

- 입력 카메라
- Decart 출력 비디오
- 분석 요약 카드
- 프로필 입력
- 수동 prompt 입력
- target product code 입력
- capture gallery

### 5.4 `web/script.js`

프런트엔드 로직 대부분이 집중된 핵심 파일이다.

주요 책임:

- API base 설정
- 카탈로그 로드/필터링/검색
- 상세 페이지 렌더링
- try-on 단계 실행
- Qwen camera canvas 렌더링
- realtime camera 제어
- frame capture 및 upload
- Decart 연결 및 prompt/image 적용
- capture gallery 렌더링

### 구조적 해석

파일 분량과 책임 면에서 `script.js`는 사실상 다음을 모두 포함한다.

- page controller
- state store
- view renderer
- API client
- integration adapter

즉, 팀 프로젝트 기준으로는 이후 `catalog`, `detailTryOn`, `studio`, `shared/api`, `shared/state` 등으로 나누는 것이 바람직하다.

### 5.5 `web/style.css`

전 페이지 스타일을 한 파일에서 관리한다.

의미:

- 빠른 시제품에는 유리
- 장기 유지보수에는 페이지 경계가 흐려질 가능성 있음

### 5.6 `web/app-config.js`

프런트엔드 runtime preset/config 파일이다.

현재 역할:

- Decart base/model/frame 설정
- 제품 preset fallback
- `llmApiBase` 자리 제공

주목 포인트:

- `API_BASE.llm`가 설정 구조에 포함되어 있지만 실제 LLM 호출 로직은 거의 없다
- 즉, LLM 프로젝트 통합을 고려했던 흔적이 이미 존재한다

## 6. Runtime 데이터 상세

### 6.1 `runtime/catalog/products.json`

카탈로그 source of truth다.

포함 정보:

- 상품 코드
- 상품명
- 카테고리
- 성별
- 스타일 태그
- thumbnail URL
- reference image URL
- look/product 이미지 목록
- prompt
- alias

### 6.2 `runtime/models/`

세그멘테이션 관련 모델 저장 위치다.

현재 확인된 파일:

- `yolo26n-seg.pt`

`PhotoTryOnService`는 설정된 모델 파일이 없으면 이 경로 또는 Blob/model fallback을 사용한다.

### 6.3 `runtime/realtime/`

실시간 세션 JSONL 로그 저장 위치다.

용도:

- session_started
- tick
- session_stopped

### 6.4 `runtime/logs`, `runtime/overlays`, `runtime/jobs`

`ArtifactStore`가 사용하는 기본 artifact 디렉터리다.

- logs: 분석 JSON 결과
- overlays: 디버그 이미지
- jobs: job meta

## 7. 모듈 간 의존 관계

```text
run.py
  -> mvp_api.app
     -> settings.py
     -> storage.py
     -> pipeline.py
     -> decart_service.py
     -> photo_tryon_service.py
     -> schemas.py

web/*.html
  -> app-config.js
  -> script.js
     -> /v1/* API
```

## 8. 유지보수 관점의 모듈 리스크

### 높은 결합도

- `app.py`
- `script.js`
- `photo_tryon_service.py`

### 운영 민감도 높음

- `settings.py`
- `storage.py`
- `photo_tryon_service.py`
- `decart_service.py`

### 리팩터링 우선순위가 높은 영역

1. `web/script.js`
2. `mvp_api/app.py`
3. `mvp_api/photo_tryon_service.py`

## 9. 통합 프로젝트를 위한 모듈 소유권 제안

현실적인 팀 분업 기준으로는 아래처럼 나누는 것이 적절하다.

| 영역 | 추천 오너 |
| --- | --- |
| `web/index.html`, `web/detail.html`, `web/studio.html`, `web/style.css` | Frontend |
| `web/script.js` 분리 이후 page controller | Frontend + Integration |
| `mvp_api/app.py` | Backend/BFF |
| `mvp_api/pipeline.py` | Vision/ML |
| `mvp_api/photo_tryon_service.py` | AI Integration |
| `mvp_api/storage.py`, `settings.py` | Platform/Backend |
| `runtime/catalog/products.json` | Product Ops / Content |

## 10. 결론

`deploy_single_min`의 모듈 구조는 파일 수 자체는 많지 않지만, 실제 기능 밀도는 높다. 특히 아래 세 파일이 프로젝트의 대부분을 설명한다.

- `mvp_api/app.py`
- `mvp_api/photo_tryon_service.py`
- `web/script.js`

통합 프로젝트 문서를 설계할 때는 "파일 수가 적다"는 사실보다 "각 파일의 책임이 넓다"는 사실을 더 중요하게 봐야 한다.
