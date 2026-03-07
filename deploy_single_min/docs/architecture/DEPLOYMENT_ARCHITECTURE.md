# DEPLOYMENT_ARCHITECTURE

## 1. 문서 목적

이 문서는 `deploy_single_min`의 현재 배포 구조를 코드 기준으로 추론하고, 통합 프로젝트 운영을 위한 현실적인 배포 아키텍처 방향을 제시한다.

## 2. 현재 배포 형태 추론

코드에서 읽히는 현재 배포 단서는 다음과 같다.

### 2.1 로컬 Windows 실행 지원

기존 문서와 경로가 Windows 기준이다.

- `python -m flask --app run:app run --host=127.0.0.1 --port=8000`
- `.venv\Scripts\activate.bat`

### 2.2 Azure App Service / Zip Deploy 흔적

`run.py`는 import 후보에 아래 경로를 추가한다.

- `/home/site/wwwroot`
- `/tmp/zipdeploy/extracted`

이 경로는 Azure Linux Web App 또는 zip deploy 환경과 잘 맞는다.

### 2.3 정적 웹 + API 동시 배포

`/ui/*` 정적 파일도 Flask가 직접 제공하므로 현재 배포 단위는 하나다.

## 3. 현재 추정 배포 토폴로지

```mermaid
flowchart LR
    User["User Browser"] --> App["Flask Web App\nrun.py -> mvp_api.app"]
    App --> LocalFS["Local runtime/ directory"]
    App --> BlobRuntime["Azure Blob runtime container"]
    App --> BlobPhoto["Azure Blob photo containers"]
    App --> Decart["Decart API"]
    App --> CatVTON["CatVTON API"]
    App --> Qwen["Qwen Space / HF"]
    User --> DecartCDN["@decartai/sdk CDN"]
```

## 4. 현재 배포 단위

### 단일 애플리케이션 배포

포함 요소:

- Flask backend
- 정적 web assets
- 분석 로직
- photo orchestration 로직

### 외부 의존 서비스

- Azure Blob Storage
- Decart API
- CatVTON API
- Hugging Face/Qwen Gradio Space

즉, 코드 저장소는 하나지만 런타임 시스템은 이미 멀티 서비스형이다.

## 5. 환경별 구성 제안

## 5.1 Local

목적:

- 개발
- UI 확인
- API contract 확인
- 일부 외부 서비스 연동 테스트

필수:

- Python 3.11 수준 환경
- `.env`
- `requirements.txt` 설치
- 카탈로그 파일

선택:

- Azure Blob 연결
- Decart API key
- CatVTON/Qwen 설정

## 5.2 Staging

목적:

- 외부 서비스 연동 검증
- 실제 Blob 컨테이너 기반 통합 테스트
- UI/UX QA

권장:

- production과 동일한 storage backend
- 외부 서비스의 staging 또는 quota-safe key 사용
- observability 강화

## 5.3 Production

목적:

- 실제 사용자 운영

권장:

- blob backend 필수
- CDN/Reverse proxy 고려
- app instance scale-out 시 session persistence 재설계 필요

## 6. 환경변수 계층

현재 프로젝트는 root `.env` 하나에 의존한다. 주요 그룹은 아래와 같다.

### App / Storage

- `APP_ENV`
- `STORAGE_ROOT`
- `STORAGE_BACKEND`
- `ARTIFACT_URL_PREFIX`
- `MAX_UPLOAD_MB`
- `QUEUE_MAX_SIZE`

### Azure Blob Runtime

- `AZURE_BLOB_CONNECTION_STRING`
- `AZURE_BLOB_CONTAINER`
- `AZURE_BLOB_PREFIX`
- `AZURE_BLOB_PUBLIC_BASE_URL`

### Decart

- `DECART_API_KEY`
- `DECART_ENABLED`
- `DECART_MOCK_MODE`
- `DECART_BASE_URL`

### Photo Try-On

- `PHOTO_STORAGE_CONNECTION_STRING` 또는 대체 alias
- `PHOTO_INPUT_CONTAINER`
- `PHOTO_MODEL_CONTAINER`
- `PHOTO_MODEL_FILE_NAME`
- `PHOTO_SEGMENTATION_CONTAINER`
- `PHOTO_QWEN_OUTPUT_CONTAINER`
- `PHOTO_CATVTON_OUTPUT_CONTAINER`
- `PHOTO_BACKGROUND_CONTAINER`
- `PHOTO_CATVTON_API_URL`
- `PHOTO_CATVTON_API_KEY`
- `PHOTO_QWEN_SPACE_ID`
- `PHOTO_HF_TOKEN`
- `PHOTO_QWEN_HTTP_TIMEOUT_SEC`
- `PHOTO_QWEN_INIT_RETRIES`

## 7. 스토리지 배포 구조

현재 프로젝트는 사실상 두 개의 스토리지 경로 체계를 운영한다.

### 7.1 Runtime Artifact Storage

담당:

- `ArtifactStore`

대상:

- 로그
- 오버레이
- job meta
- realtime JSONL
- capture
- catalog JSON

모드:

- local
- blob

### 7.2 Photo Pipeline Storage

담당:

- `PhotoTryOnService`

대상:

- input
- model
- segmentation
- catvton output
- qwen output
- background

모드:

- Blob only

### 운영상 의미

runtime storage와 photo storage가 논리적으로 분리되어 있으므로, 운영팀은 컨테이너 정책과 권한을 별도로 관리해야 한다.

## 8. 확장성 관점 평가

## 8.1 현재 구조의 강점

- 단일 앱 배포라서 배포 프로세스가 단순
- 프런트/백엔드 동일 origin
- 외부 AI 서비스는 독립적으로 scale

## 8.2 현재 구조의 한계

- Flask 프로세스 메모리에 realtime session 저장
- 멀티 인스턴스 배포 시 session routing 필요
- CPU/GPU heavy 작업이 같은 앱 프로세스에 섞여 있음
- photo pipeline 호출 지연이 request lifecycle에 직접 반영됨

## 9. 운영 리스크

### 9.1 세션 지속성 없음

- 앱 재시작 시 realtime session 사라짐
- analyze jobs도 메모리 기반 상태가 우선

### 9.2 외부 서비스 장애 전파

- CatVTON/Qwen/Decart 중 하나만 느려도 사용자 체감이 큼

### 9.3 Cold Start

- YOLO 모델 로딩
- Gradio client init

### 9.4 Blob 의존성

- capture gallery는 blob backend 없으면 사실상 비활성

## 10. 통합 프로젝트용 권장 배포 구조

현재 구조를 완전히 갈아엎기보다, 아래 3개 배포 단위로 나누는 것이 현실적이다.

### 권장 배포 단위 A. Web/BFF

역할:

- 정적 UI 제공
- 상품 API
- session orchestration
- capture orchestration
- LLM/Decart/Vision API 조합

기술 후보:

- 기존 Flask 유지 또는 FastAPI/BFF 전환

### 권장 배포 단위 B. Vision Worker / Try-On Service

역할:

- segmentation
- fitting
- image composition
- long-running inference orchestration

이유:

- request timeout과 heavy processing 분리
- 추후 queue 기반 처리 전환 쉬움

### 권장 배포 단위 C. LLM Service

역할:

- 챗봇
- 상품 추천
- prompt generation
- 결과 설명

이유:

- 모델/API 키 분리
- prompt/logging policy 분리
- 장애 격리

## 11. 권장 Production 토폴로지

```mermaid
flowchart LR
    User["Browser"] --> Gateway["Reverse Proxy / App Gateway"]
    Gateway --> WebBFF["Web + BFF Service"]
    WebBFF --> Blob["Azure Blob Storage"]
    WebBFF --> Vision["Vision/Try-On Service"]
    WebBFF --> LLM["LLM Service"]
    WebBFF --> Decart["Decart API"]
    Vision --> CatVTON["CatVTON API"]
    Vision --> Qwen["Qwen API/Space"]
    User --> DecartCDN["@decartai/sdk CDN"]
```

## 12. 운영 관측성 권장사항

현재 코드상 정형화된 observability는 약하다. 통합 프로젝트에서는 최소 아래가 필요하다.

### 로그

- request id
- session id
- product code
- external service latency
- error code

### 메트릭

- `/v1/realtime/frame` latency
- photo step1/2/3 success rate
- capture upload success rate
- external dependency failure ratio

### 알림

- Blob auth 실패
- CatVTON 5xx 비율 급증
- Qwen timeout 증가
- Decart token 발급 실패 증가

## 13. 보안 및 비밀키 관리

현재 `.env` 기반 구조는 개발에는 편하지만 production에는 직접 배포 위험이 있다.

권장:

- secret manager 사용
- env injection at deploy time
- 브라우저에 server secret 노출 금지
- public config와 server secret 분리

## 14. 배포 체크리스트

### 사전 점검

- env completeness 확인
- Blob container 접근 권한 확인
- model file 경로 확인
- CORS 허용 origin 확인

### 배포 후 점검

- `/health`
- `/v1/config`
- `/v1/products`
- `/v1/photo/backgrounds`
- `/v1/decart/client-token`
- `/ui/`

### 실제 UX 점검

- catalog 렌더링
- detail try-on step 1/2
- studio camera on/off
- capture gallery

## 15. 결론

`deploy_single_min`은 "하나의 앱"처럼 보이지만 운영 관점에서는 이미 다음을 관리해야 하는 플랫폼이다.

- 웹 호스팅
- API orchestration
- 비전 분석
- 외부 생성형 AI 연동
- Blob 미디어 저장

통합 프로젝트에서 배포를 안정화하려면, 먼저 **Web/BFF와 heavy inference 책임을 분리**하는 방향이 가장 현실적이다.
