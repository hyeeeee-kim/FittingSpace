# INTEGRATION_PIPELINE

## 1. 문서 목적

이 문서는 `deploy_single_min` 내부 서비스와 외부 서비스 사이의 실제 데이터 흐름을 파이프라인 관점에서 정리한다. 단순 API 목록이 아니라, **어떤 데이터가 어디서 생성되고 어디로 전달되며 어떤 실패 지점이 있는지**를 설명하는 데 목적이 있다.

## 2. 통합 파이프라인 개요

현재 프로젝트에는 크게 다섯 종류의 파이프라인이 있다.

1. 상품 카탈로그 조회 파이프라인
2. 상품 상세 이미지 확장 파이프라인
3. 사진 기반 virtual try-on 파이프라인
4. 실시간 분석 파이프라인
5. Decart 실시간 garment/prompt 적용 파이프라인
6. Capture 저장 및 gallery 조회 파이프라인

각 파이프라인은 서로 독립적이면서도, 최종 사용자 경험에서는 하나의 앱처럼 연결된다.

## 3. 공통 데이터 엔티티

### Product

source:

- `runtime/catalog/products.json`

핵심 필드:

- `code`
- `name`
- `category`
- `gender`
- `style_tags`
- `summary`
- `thumbnail_url`
- `reference_image_url`
- `look_images`
- `product_images`
- `prompt`
- `aliases`

### RealtimeSession

source:

- `mvp_api/app.py` 내부 `_realtime_sessions`

핵심 필드:

- `session_id`
- `status`
- `created_at`
- `updated_at`
- `frame_count`
- `latest`
- `decart`

### TryOnArtifacts

source:

- photo pipeline Blob containers

단계별 산출물:

- segmentation image
- catvton result
- background composite result
- qwen output

### CaptureArtifact

source:

- `capture/` blob prefix

핵심 메타:

- filename
- product_code
- session_id
- captured_at

## 4. 상품 카탈로그 파이프라인

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant Catalog as products.json

    Browser->>Flask: GET /v1/products
    Flask->>Catalog: load JSON
    Catalog-->>Flask: item list
    Flask-->>Browser: normalized product list
```

### 상세 설명

1. 브라우저는 `script.js`의 `fetchCatalogList()`로 `/v1/products` 호출
2. Flask는 `ArtifactStore.load_json("catalog/products.json")`로 카탈로그 로드
3. code 없는 항목은 제거
4. 최소 필드만 내려줌
5. 브라우저가 다시 자체 normalize 수행

### 특성

- 서버와 클라이언트가 모두 normalize 로직을 부분적으로 가짐
- fallback preset이 프런트에 존재해 완전한 단일 source of truth 구조는 아님

## 5. 상품 상세 확장 파이프라인

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant Blob as Azure Blob Image Folder

    Browser->>Flask: GET /v1/products/{query}
    Flask->>Flask: find product by code/name/alias
    Flask->>Blob: optional list container blobs from seed URL
    Blob-->>Flask: image list
    Flask-->>Browser: expanded product detail
```

### 핵심 동작

- 상품 조회는 query를 code/name/alias로 normalize 검색
- `reference_image_url` 또는 `thumbnail_url`에서 seed URL을 뽑아 Blob container listing 시도
- `look_*`, `product_*` 규칙으로 이미지 분류
- `product_01.*`을 reference image 우선 후보로 사용

### 시사점

카탈로그는 단순 JSON이지만, 실제 상세 페이지는 Blob listing으로 더 풍부한 이미지를 동적으로 구성한다. 즉, 상세 데이터는 정적 JSON만으로 완결되지 않는다.

## 6. 사진 기반 Try-On 파이프라인

```mermaid
sequenceDiagram
    participant User
    participant Browser
    participant Flask
    participant Blob as Azure Blob
    participant CatVTON
    participant Qwen

    User->>Browser: Upload person photo
    Browser->>Flask: POST /v1/photo/segment
    Flask->>Blob: upload original photo
    Flask->>Flask: YOLO segmentation
    Flask->>Blob: upload segmentation PNG
    Flask-->>Browser: seg_filename + dimensions

    Browser->>Flask: POST /v1/photo/fit
    Flask->>Flask: download garment image URL
    Flask->>Blob: upload garment into input container
    Flask->>CatVTON: fitting request
    CatVTON-->>Flask: result_file
    Flask->>Blob: download CatVTON result
    Flask->>Blob: download background
    Flask->>Flask: composite with background
    Flask->>Blob: upload composite result
    Flask-->>Browser: result_file + result_url

    Browser->>Flask: POST /v1/photo/qwen
    Flask->>Blob: download composite result
    Flask->>Qwen: infer_camera_edit
    Qwen-->>Flask: output image file path
    Flask->>Blob: upload qwen output
    Flask-->>Browser: output_url + base64 image
```

## 6.1 Step 1: Segmentation

입력:

- person photo

처리:

- image validation
- OpenCV decode
- YOLO segmentation model lazy load
- person class 존재 확인
- segmentation mask 생성

출력:

- `seg_filename`
- `original_width`
- `original_height`

저장 위치:

- input container
- segmentation container

## 6.2 Step 2: Fit

입력:

- segmentation 결과 파일명
- garment reference image URL
- product code
- background filename
- 원본 크기

처리:

- garment image HTTP download
- input container에 `products/<product_code>/product_01.*` 업로드
- CatVTON API 호출
- 결과 파일명 획득
- background와 composite 생성
- composite 결과 업로드

출력:

- `result_file`
- `result_url`

## 6.3 Step 3: Qwen

입력:

- composite result 파일명
- azimuth
- elevation

처리:

- Blob에서 input image 다운로드
- temp file 생성
- Gradio client로 Qwen 호출
- output file 확인
- output PNG를 Blob에 업로드
- base64 변환

출력:

- `output_file`
- `output_url`
- `image`(data URL)

## 6.4 실패 모델

실패 가능 지점:

- person 미검출
- CatVTON API timeout/error
- background 이미지 decode 실패
- Qwen client init 실패
- Qwen generation timeout

현재 UX 정책:

- Qwen만 실패하면 Step 2 결과 유지

이 정책은 좋은 운영적 결정이다. 생성형 모델의 마지막 단계를 optional enhancement로 취급하기 때문이다.

## 7. 실시간 분석 파이프라인

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant Pipeline
    participant Runtime as runtime/realtime/*.jsonl

    Browser->>Flask: POST /v1/realtime/start
    Flask-->>Browser: session_id + endpoints

    loop every frameIntervalMs
        Browser->>Flask: POST /v1/realtime/{id}/frame
        Flask->>Pipeline: analyze(frame bytes)
        Pipeline-->>Flask: body/face/emotion + metrics
        Flask->>Runtime: append tick log (interval based)
        Flask-->>Browser: latest summary
    end

    Browser->>Flask: POST /v1/realtime/{id}/stop
    Flask->>Runtime: append stop log
    Flask-->>Browser: stopped state
```

## 7.1 세션 시작

입력:

- gender
- height_cm
- weight_kg
- debug flag

처리:

- validation
- session_id 생성
- in-memory runtime 생성
- session_started JSONL 기록

## 7.2 프레임 전송

입력:

- JPEG frame blob
- `view` 값

처리:

- front/side frame 슬롯 갱신
- `AnalysisPipeline.analyze(..., persist_artifacts=False)`
- latest summary 구성
- 일정 주기마다 JSONL append

출력:

- latest body/face/emotion 결과
- frame index
- updated session state

## 7.3 세션 종료

처리:

- status `stopped`
- reason 기록
- JSONL 종료 이벤트 append

## 8. Decart Realtime 파이프라인

현재 Decart 파이프라인은 서버 절반, 브라우저 절반 구조다.

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant DecartAPI
    participant DecartSDK

    Browser->>Flask: POST /v1/decart/client-token
    Flask->>DecartAPI: request token
    DecartAPI-->>Flask: client token
    Flask-->>Browser: token info
    Browser->>DecartSDK: import SDK from CDN
    Browser->>DecartSDK: connect(stream, initialState)
    DecartSDK->>DecartAPI: realtime session
    DecartAPI-->>Browser: remote stream
```

### 주요 특징

- 서버는 토큰만 발급
- 실제 비디오 연결은 브라우저가 담당
- 상품 이미지 적용도 브라우저 측 Decart client를 통해 수행

### 장점

- 서버 부하 감소
- 브라우저-직접 실시간 처리 가능

### 단점

- 브라우저 SDK 상태에 강하게 의존
- telemetry와 audit log가 서버에 충분히 남지 않음

## 9. Capture 저장 파이프라인

```mermaid
sequenceDiagram
    participant Browser
    participant Flask
    participant Blob

    Browser->>Browser: capture output video frame
    Browser->>Flask: POST /v1/captures
    Flask->>Blob: upload capture/<filename>
    Flask-->>Browser: stored file info
    Browser->>Flask: GET /v1/captures
    Flask->>Blob: list blobs
    Flask-->>Browser: gallery items
```

### 특징

- Blob backend가 아니면 동작하지 않음
- 캡처명에 product_code, session_id, timestamp 일부가 포함됨

## 10. 통합 지점 분석

현재 구조에서 외부 LLM 프로젝트를 붙일 수 있는 지점은 아래와 같다.

### 10.1 Catalog Discovery Layer

가능한 기능:

- 자연어 기반 상품 검색
- body shape 기반 상품 추천
- 스타일 태그 기반 추천 이유 생성

입력 후보:

- `products.json`
- 분석 결과(`body_shape`, `face_shape`, `emotion`)

### 10.2 Detail Try-On Prompt Layer

가능한 기능:

- Qwen angle prompt 보조 문구 생성
- 상품/배경/카메라 각도 조합 추천
- 결과 설명 텍스트 생성

### 10.3 FitMate Chat Widget

가능한 기능:

- 상품 추천
- try-on 안내
- 사이즈/스타일 Q&A
- 현재 선택 상품 기반 대화

현재 상태:

- UI shell만 존재
- 실제 API 연결이 없음

### 10.4 Studio Prompt Assist

가능한 기능:

- Decart prompt 자동 생성
- 현재 제품 + 분석 결과 기반 실시간 추천 프롬프트 제안

## 11. 통합 프로젝트용 권장 파이프라인 구조

현실적인 통합 방향은 아래와 같다.

```mermaid
flowchart LR
    Browser --> FlaskBFF["Flask BFF / Orchestrator"]
    FlaskBFF --> Catalog["Product Catalog"]
    FlaskBFF --> Vision["Analysis + Try-On"]
    FlaskBFF --> Blob["Artifact/Media Storage"]
    FlaskBFF --> LLM["LLM Service"]
    FlaskBFF --> Decart["Decart API"]
    Vision --> CatVTON["CatVTON API"]
    Vision --> Qwen["Qwen API/Space"]
```

### 권장 역할 분리

- Flask BFF
  - 인증/세션/BFF/API 조합
  - 상품/분석/캡처 관리
- Vision pipeline
  - 기존 `AnalysisPipeline`, `PhotoTryOnService`
- LLM service
  - 추천, 챗봇, prompt generation, explanation

## 12. 파이프라인 레벨 리스크

### 외부 의존성 리스크

- CatVTON
- Qwen
- Decart
- Azure Blob
- Decart CDN SDK

### 데이터 계약 리스크

- product schema와 frontend preset schema 이중화
- photo pipeline storage naming contract 암묵적 의존
- error response schema 불일치

### 운영 리스크

- 실시간 세션이 메모리 기반
- long-running inference timeout 관리 부족
- capture 기능이 blob backend에 강결합

## 13. 결론

현재 `deploy_single_min`의 핵심은 "단일 서버"가 아니라 "단일 서버가 조합하는 여러 파이프라인"이다. 통합 프로젝트에서 가장 중요한 작업은 새로운 기능 추가보다 먼저 아래를 표준화하는 것이다.

1. 파이프라인별 input/output contract
2. artifact naming convention
3. error/fallback policy
4. 외부 서비스 timeout/retry 전략

이 네 가지가 정리되면 LLM 프로젝트를 포함한 추가 서비스 통합도 비교적 자연스럽게 흡수할 수 있다.
