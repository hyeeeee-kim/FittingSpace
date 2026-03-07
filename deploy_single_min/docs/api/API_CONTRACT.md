# API_CONTRACT

## 1. 문서 목적

이 문서는 `mvp_api/app.py`와 `mvp_api/schemas.py`를 기준으로 현재 API 계약을 정리한 것이다. 실제 코드가 우선이며, 별도 OpenAPI 스펙은 존재하지 않는다고 가정한다.

## 2. 공통 사항

### Base URL

- 로컬 기본값: `http://127.0.0.1:8000`
- UI 진입: `/ui/`
- API 진입: `/v1/*`

### 인증

- 현재 인증 없음
- 사용자 세션 없음
- API key는 서버-외부 서비스 간 통신에만 사용됨

### 응답 형식

현재 응답 형식은 완전히 통일되어 있지 않다.

#### 유형 A. Pydantic/Flask JSON 응답

```json
{
  "status": "ok"
}
```

#### 유형 B. Validation/Error handler 기반 응답

```json
{
  "detail": "not found"
}
```

#### 유형 C. Photo pipeline 스타일 응답

```json
{
  "success": false,
  "message": "No file uploaded."
}
```

### 통합 프로젝트 시사점

API 표준화가 필요하다. 현재는 route 별로 error contract가 다르다.

## 3. System / Health API

### `GET /api`

루트 API 정보 반환.

응답 필드:

- `name`
- `version`
- `ui_url`
- `docs_url`
- `health_url`
- `analyze_sync_url`
- `analyze_submit_url`
- `realtime_start_url`

### `GET /health`

헬스체크.

응답 필드:

- `status`
- `decart_enabled_default`
- `decart_mock_mode`
- `storage_root`
- `storage_backend`
- `queue_max_size`

### `GET /v1/config`

브라우저 또는 운영자가 런타임 설정 일부를 확인할 수 있는 API.

주요 필드:

- `app_env`
- `storage_root`
- `storage_backend`
- `artifact_url_prefix`
- `max_upload_mb`
- `azure_blob_container`
- `azure_blob_prefix`
- `decart_enabled_default`
- `decart_mock_mode`
- `decart_base_url`
- `photo_background_container`
- `photo_catvton_configured`
- `photo_qwen_configured`

## 4. Decart API

### `POST /v1/decart/session`

Decart realtime session 정보 반환.

#### Request

`multipart/form-data`

필드:

- `request_decart`: bool, default `true`
- `decart_enable_override`: optional bool
- `decart_model`: string, default `lucy_2_rt`

#### Response

`DecartSessionInfo`

주요 필드:

- `requested`
- `enabled`
- `mode`
- `session_token`
- `reason`
- `model`
- `raw`

#### 실제 동작 메모

현재 구현상 이 endpoint는 완전한 세션 토큰 발급보다 상태 판단 성격이 강하다.

### `POST /v1/decart/client-token`

브라우저가 Decart SDK 연결에 사용할 client token 반환.

#### Request

`multipart/form-data`

필드:

- `request_decart`
- `decart_enable_override`
- `decart_model`

#### Response

`DecartClientTokenInfo`

주요 필드:

- `requested`
- `enabled`
- `mode`
- `client_token`
- `reason`
- `model`
- `expires_at`
- `raw`

#### 운영 메모

- `DECART_MOCK_MODE=true`이면 실제 토큰을 주지 않음
- 브라우저가 이 토큰으로 직접 SDK 연결을 수행함

## 5. Analyze API

### `POST /v1/analyze`

단건 분석 실행.

#### Request

`multipart/form-data`

필수 필드:

- `gender`: `male` 또는 `female`
- `height_cm`: 120~230
- `weight_kg`: 30~250
- `front_image`: 파일
- `side_image`: 파일

선택 필드:

- `enable_debug`: bool, default `true`
- `request_decart`: bool, default `false`
- `decart_enable_override`
- `decart_model`

#### Response

`AnalyzeResponse`

주요 필드:

- `request_id`
- `body_shape`
- `face_shape`
- `emotion`
- `quality_flags`
- `metrics`
- `debug`
- `decart`

### `POST /v1/analyze/submit`

이름은 submit이지만 실제로는 동기 처리 후 완료 응답을 준다.

#### Response

`AnalyzeSubmitResponse`

현재 반환 특성:

- `status`는 사실상 즉시 `completed`
- `queue_size`는 `0`

### `GET /v1/analyze/jobs`

저장된 job 목록 반환.

Query:

- `limit`: 1~200, default 20

### `GET /v1/analyze/jobs/<job_id>`

job 상태와 결과를 함께 반환.

### `GET /v1/analyze/jobs/<job_id>/status`

job 상태만 반환.

### `GET /v1/analyze/jobs/<job_id>/result`

job 결과만 반환.

오류 조건:

- job 없음: 404
- failed 상태: 409
- 아직 완료되지 않음: 409
- result 누락: 500

## 6. Product API

### `GET /v1/products`

상품 목록 반환.

#### Response

```json
{
  "count": 1,
  "items": [
    {
      "code": "upper_001",
      "name": "옥스포드 셔츠",
      "summary": "MINIMAL, OFFICE | MALE",
      "category": "upper",
      "gender": "male",
      "style_tags": ["minimal"],
      "thumbnail_url": "https://...",
      "reference_image_url": "https://...",
      "reference_image_fetch_url": "/v1/products/upper_001/reference-image",
      "aliases": ["upper_001", "oxford shirt"]
    }
  ]
}
```

### `GET /v1/products/<query>`

상품 상세 조회.

검색 규칙:

- code 매칭
- name 매칭
- alias 매칭
- normalization: 공백/구분자 제거 + casefold

응답 필드 추가:

- `prompt`
- `all_images`
- `look_images`
- `product_images`

### `GET /v1/products/<query>/reference-image`

상품 reference image를 서버가 upstream fetch 후 same-origin으로 반환.

용도:

- 브라우저에서 외부 Blob 이미지 CORS/도메인 이슈를 줄이기 위함

## 7. Photo Try-On API

### `GET /v1/photo/backgrounds`

배경 목록 조회.

Query:

- `limit`: 1~100, default 18

응답:

```json
{
  "success": true,
  "backgrounds": [
    {
      "filename": "bg_01.jpg",
      "size": 12345,
      "captured_at": "2026-03-08T00:00:00+00:00",
      "image_url": "/v1/photo/backgrounds/files/bg_01.jpg"
    }
  ]
}
```

### `GET /v1/photo/backgrounds/files/<filename>`

배경 이미지 바이너리 반환.

### `GET /v1/photo/results/<stage>/<filename>`

결과 이미지 바이너리 반환.

허용 stage:

- `catvton`
- `qwen`

### `POST /v1/photo/segment`

Step 1. 인물 segmentation.

#### Request

`multipart/form-data`

필드:

- `photo` 또는 `file`

#### Response

```json
{
  "success": true,
  "message": "Step 1 complete: person segmented.",
  "seg_filename": "xxx_seg.png",
  "original_width": 1024,
  "original_height": 1536
}
```

#### 실패 조건

- 파일 없음
- 이미지 디코드 실패
- 인물 미검출
- segmentation mask 미생성

### `POST /v1/photo/fit`

Step 2. CatVTON fitting + background composite.

#### Request

`application/json`

필수 필드:

- `seg_filename`
- `garment_image_url`
- `background_filename`
- `original_width`
- `original_height`

선택 필드:

- `product_code`

#### Response

```json
{
  "success": true,
  "message": "Step 2 complete: virtual fitting applied.",
  "result_file": "xxx_bg.png",
  "result_url": "/v1/photo/results/catvton/xxx_bg.png"
}
```

### `POST /v1/photo/qwen`

Step 3. 카메라 각도 기반 생성.

#### Request

`application/json`

필수 필드:

- `result_file`
- `azimuth`
- `elevation`

제약:

- `azimuth`: 0~359
- `elevation`: -30~60

#### Response

```json
{
  "success": true,
  "message": "Step 3 complete: Qwen output generated.",
  "output_file": "xxx_3d.png",
  "output_url": "/v1/photo/results/qwen/xxx_3d.png",
  "image": "data:image/png;base64,..."
}
```

## 8. Capture API

### `GET /v1/captures`

capture gallery 조회.

제약:

- `ArtifactStore.backend == blob`여야 함

응답 필드:

- `filename`
- `blob_name`
- `size`
- `captured_at`
- `image_url`

### `POST /v1/captures`

capture 업로드.

#### Request

`multipart/form-data`

필수 필드:

- `capture_image`

선택 필드:

- `product_code`
- `session_id`

#### Response

```json
{
  "ok": true,
  "filename": "capture_20260308_000000_upper_001_abcd1234.jpg",
  "blob_name": "capture/...",
  "image_url": "/v1/captures/files/..."
}
```

### `GET /v1/captures/files/<filename>`

capture 이미지 바이너리 반환.

## 9. Realtime API

### `POST /v1/realtime/start`

실시간 분석 세션 시작.

#### Request

`multipart/form-data`

필수 필드:

- `gender`
- `height_cm`
- `weight_kg`

선택 필드:

- `enable_debug`
- `request_decart`
- `decart_enable_override`
- `decart_model`

#### Response

`RealtimeStartResponse`

주요 필드:

- `session`
- `frame_submit_url`
- `session_status_url`
- `stop_url`

### `POST /v1/realtime/<session_id>/frame`

프레임 업로드 후 분석 결과 반환.

#### Request

`multipart/form-data`

필드:

- `frame_image`
- `view`: `auto`, `front`, `side`

#### Response

`RealtimeFrameResponse`

주요 필드:

- `session`
- `latest`

### `GET /v1/realtime/<session_id>`

세션 상태 조회.

### `POST /v1/realtime/<session_id>/stop`

세션 종료.

선택 필드:

- `reason`

## 10. Validation Rules

### 이미지 업로드 공통

- 비어 있으면 실패
- `MAX_UPLOAD_MB` 초과 시 실패
- HEIC/HEIF 거부

### 프로필 공통

- `gender`는 `male` 또는 `female`
- `height_cm`는 120~230
- `weight_kg`는 30~250

### Product Query

- code/name/alias 기반 normalized match

## 11. 계약 상 불일치 및 개선 필요 포인트

### 11.1 에러 스키마 불일치

- 일부 endpoint는 `detail`
- 일부는 `success/message`

### 11.2 `analyze/submit` 이름과 의미 불일치

- 실제 async queue contract가 아님

### 11.3 binary response endpoint가 문서화되어 있지 않음

- capture/image/result route에 대한 cache/content-disposition 전략 없음

### 11.4 versioning은 있지만 schema evolution 전략은 없음

- `/v1/` prefix는 있으나 backward compatibility policy 없음

## 12. 통합 프로젝트용 권장 API 표준화

향후 통합 시 아래 형식으로 통일하는 것이 좋다.

### 성공 응답

```json
{
  "ok": true,
  "data": {},
  "meta": {}
}
```

### 실패 응답

```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "height_cm out of range",
    "details": {}
  }
}
```

## 13. 결론

현재 API는 데모/실서비스 초기 단계 수준으로는 충분히 작동하지만, 통합 프로젝트 계약서로 쓰기에는 표준화가 덜 되어 있다. 그럼에도 `schemas.py`와 `app.py`를 기반으로 보면 core domain은 이미 명확하다.

- 상품
- 분석 결과
- 실시간 세션
- try-on stage 결과
- capture artifact

즉, 지금 필요한 것은 "새 API를 만드는 것"보다 "이미 있는 API를 계약 수준으로 정리하는 것"이다.
