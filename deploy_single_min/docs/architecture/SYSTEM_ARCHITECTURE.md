# SYSTEM_ARCHITECTURE

## 1. 문서 목적

이 문서는 `deploy_single_min` 디렉토리의 실제 코드 구조를 기준으로 현재 시스템 아키텍처를 분석하고, 향후 통합 프로젝트의 기준선으로 사용할 수 있도록 정리한 문서다.

문서 작성 기준:

- 분석 기준일: 2026-03-08
- 분석 대상: `run.py`, `mvp_api/`, `web/`, `runtime/`, 기존 프로젝트 문서
- 해석 원칙: 문서 설명보다 실제 코드 동작을 우선함

## 2. 현재 시스템 한 줄 요약

현재 프로젝트는 단일 Flask 애플리케이션이 다음 기능을 한 번에 제공하는 구조다.

- 정적 웹 UI 제공
- 상품 카탈로그/상세 조회 API
- 실시간 신체/얼굴/감정 분석 API
- Decart 실시간 연동용 토큰 API
- 사진 기반 AI virtual try-on 파이프라인
- 로컬/Blob 스토리지 기반 런타임 아티팩트 관리

즉, **웹 UI + BFF(API) + 분석 엔진 + 외부 AI 서비스 연동 로직이 한 프로세스에 응집된 모놀리식 서비스**다.

## 3. 아키텍처 개요

```mermaid
flowchart LR
    Browser["Browser\nindex/detail/studio + script.js"] -->|HTTP| Flask["Flask App\nrun.py -> mvp_api.app"]
    Browser -->|ESM import| DecartSDK["@decartai/sdk CDN"]
    Browser -->|Media stream| LocalCamera["User Camera"]

    Flask --> Catalog["runtime/catalog/products.json"]
    Flask --> Store["ArtifactStore\nlocal runtime or Azure Blob"]
    Flask --> Pipeline["AnalysisPipeline\nMediaPipe/OpenCV/PIL"]
    Flask --> Photo["PhotoTryOnService\nYOLO + CatVTON + Qwen"]
    Flask --> DecartSvc["DecartService"]

    Photo --> BlobPhoto["Photo containers\nAzure Blob"]
    Photo --> CatVTON["External CatVTON API"]
    Photo --> Qwen["Qwen Gradio Space"]

    Store --> BlobRuntime["Azure Blob runtime container"]
    DecartSvc --> DecartAPI["Decart API"]
    Browser -->|client token| DecartAPI
```

## 4. 런타임 구성 요소

### 4.1 Browser Layer

브라우저는 세 개의 HTML 진입점을 가진다.

- `web/index.html`: 상품 카탈로그
- `web/detail.html`: 상품 상세 및 사진 기반 try-on
- `web/studio.html`: 실시간 FitStream 스튜디오

실제 클라이언트 로직은 대부분 `web/script.js` 하나에 집중되어 있다. 따라서 프런트엔드는 파일 분리는 되어 있지만 논리적으로는 **단일 스크립트 애플리케이션**에 가깝다.

### 4.2 Application Layer

Flask 앱은 `mvp_api/app.py`에 정의되어 있고 `run.py`가 이를 외부에 노출한다.

백엔드는 다음 역할을 동시에 가진다.

- 정적 파일 서빙(`/ui/*`)
- 카탈로그 API 제공
- 이미지 업로드 수신
- 분석/분류 파이프라인 실행
- 외부 AI 서비스 호출 중재
- 스토리지 추상화
- 실시간 세션 상태 유지

즉, 현재 서버는 API 서버인 동시에 프런트엔드 호스팅 서버이고, 일부 AI orchestration 역할도 맡고 있다.

### 4.3 Analysis Layer

분석 엔진은 `AnalysisPipeline`이 담당한다.

- 입력: front/side 이미지 바이트
- 처리:
  - OpenCV/PIL 디코드
  - MediaPipe pose/segmentation/face mesh
  - feature 계산
  - body shape / face shape / emotion heuristic classification
- 출력:
  - 분류 결과
  - quality flags
  - metrics
  - debug overlay/log path

이 파이프라인은 외부 LLM 없이도 독립적으로 동작한다.

### 4.4 Photo Try-On Layer

사진 기반 try-on은 `PhotoTryOnService`가 담당한다.

파이프라인은 3단계다.

1. YOLO segmentation으로 인물 마스크 생성
2. CatVTON API로 의상 적용
3. Qwen으로 카메라 각도 기반 결과 생성

중간 산출물은 Azure Blob 컨테이너에 저장되며, 최종 결과는 다시 Flask API를 통해 브라우저에 전달된다.

### 4.5 Storage Layer

스토리지는 두 갈래로 나뉜다.

- `ArtifactStore`
  - runtime 로그/오버레이/캡처/카탈로그를 관리
  - 로컬 파일 시스템 또는 Azure Blob 중 하나 사용
- Photo container storage
  - try-on 파이프라인 전용 Blob 컨테이너 세트 사용

이 구조는 "runtime 아티팩트"와 "photo pipeline 데이터"가 완전히 같은 저장소 추상화 위에 있지 않다는 뜻이다. 통합 프로젝트에서는 이 차이를 분명히 관리해야 한다.

## 5. 상태 관리 구조

현재 프로젝트에는 데이터베이스가 없다. 상태는 아래 위치에 분산된다.

- 브라우저 메모리
  - 선택된 상품
  - 업로드 사진
  - 카메라 상태
  - Decart 연결 상태
- Flask 프로세스 메모리
  - `_realtime_sessions`
  - `_jobs`
  - `_job_results`
- 로컬 파일 시스템
  - `runtime/logs`
  - `runtime/overlays`
  - `runtime/realtime`
  - `runtime/models`
- Azure Blob Storage
  - runtime artifact
  - capture 이미지
  - photo try-on 입력/출력/배경/모델

### 아키텍처적 의미

- 서버 재시작 시 메모리 세션은 사라진다.
- 멀티 인스턴스 배포 시 세션 일관성이 깨질 수 있다.
- 스토리지 경로가 사실상 계약(contract) 역할을 한다.

## 6. 실제 코드 기준 계층 분리

현재 코드에서 드러나는 논리 계층은 아래와 같다.

### Presentation

- `web/*.html`
- `web/style.css`
- `web/script.js`

### API / BFF

- `mvp_api/app.py`

### Domain / Orchestration

- `mvp_api/pipeline.py`
- `mvp_api/photo_tryon_service.py`
- `mvp_api/decart_service.py`

### Infrastructure

- `mvp_api/storage.py`
- `mvp_api/settings.py`

### Runtime Data

- `runtime/catalog/products.json`
- `runtime/models/*`
- `runtime/realtime/*.jsonl`

다만 실제 구현은 계층 간 경계가 엄격하지 않다. 예를 들어 `app.py`가 route handler, validation, orchestration, 일부 session management를 동시에 맡는다.

## 7. 아키텍처 상 주요 사용자 흐름

### 7.1 Catalog / Product Detail

1. 브라우저가 `/v1/products` 호출
2. Flask가 `runtime/catalog/products.json` 로드
3. 필요 시 Blob URL 확장
4. 클라이언트가 상세 페이지 렌더링

### 7.2 Realtime Analysis

1. 브라우저가 `/v1/realtime/start` 호출
2. Flask가 세션을 메모리에 생성
3. 브라우저가 주기적으로 `/v1/realtime/<id>/frame` 호출
4. `AnalysisPipeline`이 각 프레임 분석
5. 결과가 JSON으로 반환되고 일부 tick은 JSONL로 저장

### 7.3 Detail Photo Try-On

1. 사진 업로드
2. `/v1/photo/segment`
3. `/v1/photo/fit`
4. `/v1/photo/qwen`
5. 실패 시 Step 2 결과를 fallback으로 사용

### 7.4 Decart Realtime

1. 브라우저가 `/v1/decart/client-token` 호출
2. Flask가 Decart API에 클라이언트 토큰 요청
3. 브라우저가 CDN SDK를 로드
4. 브라우저가 직접 Decart 세션을 연결

즉, Decart는 **서버가 프록시하고 브라우저가 실제 세션을 붙는 구조**다.

## 8. 코드에서 드러나는 중요한 사실

### 8.1 `run.py`는 Azure 배포 흔적을 포함한다

`run.py`는 다음 경로를 import 후보에 추가한다.

- `/home/site/wwwroot`
- `/tmp/zipdeploy/extracted`

이는 현재 프로젝트가 Azure App Service 또는 유사한 zip deploy 환경을 염두에 두고 작성되었음을 시사한다.

### 8.2 비동기 Job Manager는 구현돼 있지만 현재 미사용 상태다

`job_manager.py`, `realtime_manager.py`가 존재하지만 `app.py`는 자체 in-memory dict와 thread lock을 직접 사용한다.

아키텍처적으로는 아래 의미가 있다.

- 설계상 비동기 manager 계층을 만들려 했음
- 현재 운영 코드는 더 단순한 inline 방식으로 정리된 상태
- 통합 프로젝트에서 manager 계층을 되살릴지, 제거할지 결정 필요

### 8.3 `analyze/submit`은 이름과 달리 실질적으로 동기 처리다

`/v1/analyze/submit`는 "submit"이라는 이름을 가지지만 실제로는 inline 실행 후 즉시 `completed` 상태를 반환한다. 즉, 진짜 queue 기반 async job contract가 아니다.

## 9. 현재 구조의 장점

- 단일 배포 단위라서 로컬 실행과 데모 운영이 쉽다
- 프런트/백엔드가 같은 origin에 있어 CORS 부담이 적다
- Blob 기반 이미지 관리가 이미 붙어 있어 미디어 중심 기능 확장이 쉽다
- 상품 카탈로그와 try-on 기능이 한 서버 안에 있어 흐름이 단순하다

## 10. 현재 구조의 한계

- `app.py`와 `script.js`가 너무 많은 책임을 가진다
- 세션 상태가 메모리 기반이라 수평 확장에 취약하다
- 외부 AI 서비스 실패가 UI 경험에 직접 노출된다
- 에러 응답 형식이 엔드포인트별로 일관되지 않다
- photo pipeline storage와 runtime storage가 이원화되어 있다
- LLM 기능이 실제로는 통합되지 않았는데 프런트 설정에는 `llmApiBase`가 남아 있다

## 11. 통합 프로젝트 관점의 권장 아키텍처 방향

현재 구조를 기반으로 다른 프로젝트, 특히 LLM 프로젝트를 통합하려면 아래 원칙이 현실적이다.

### 권장 방향

- Flask 앱은 당분간 BFF + UI 서버 역할 유지
- LLM 기능은 별도 서비스로 분리
- Flask는 상품/세션/try-on/analysis 중심 orchestration 담당
- LLM 서비스는 추천, 프롬프트 생성, 검색 보강, 챗봇 응답 생성 담당

### 권장 이유

- 현재 Flask 앱은 이미 외부 API orchestration 패턴을 가지고 있음
- Decart, CatVTON, Qwen처럼 외부 서비스 연동 모델과 잘 맞음
- LLM 장애를 core fitting API와 분리 가능

## 12. 통합 문서 기준 결론

`deploy_single_min`은 단순한 프런트 프로젝트가 아니라, **상품 카탈로그, 실시간 분석, 사진 기반 virtual try-on, 외부 생성형 AI 연동을 한 프로세스 안에 묶은 통합형 Flask 플랫폼**이다.

향후 통합 프로젝트 문서는 아래 전제를 가져야 한다.

- 현재 구조는 모놀리식이지만 기능적으로는 멀티 서비스형
- 외부 AI 서비스 연동이 핵심이므로 network boundary를 먼저 문서화해야 함
- 데이터베이스보다 Blob/path/session contract가 더 중요한 시스템임
- 통합 시 가장 먼저 정리해야 할 것은 세션/에러/스토리지 계약의 표준화다
