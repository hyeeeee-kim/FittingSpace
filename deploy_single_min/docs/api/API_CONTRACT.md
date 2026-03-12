# API_CONTRACT

## 목적

이 문서는 2026-03-08 기준 `deploy_single_min`의 핵심 API 계약을 정리한다. 특히 assistant BFF 경로를 현재 구현 기준으로 설명한다.

## 기본 정보

- Base URL: `http://127.0.0.1:8000`
- UI: `/ui/`
- API: `/v1/*`

## assistant BFF 공통 응답

성공:

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "meta": {
    "request_id": "req_123",
    "trace_id": "trace_123",
    "session_id": "sess_123",
    "source": "llm",
    "intent": "chat",
    "latency_ms": 420
  }
}
```

실패:

```json
{
  "ok": false,
  "data": null,
  "error": {
    "code": "ASSISTANT_UNAVAILABLE",
    "message": "assistant temporarily unavailable",
    "retryable": true,
    "details": {}
  },
  "meta": {
    "request_id": "req_123",
    "session_id": "sess_123",
    "source": "bff",
    "intent": "chat"
  }
}
```

## 핵심 일반 API

- `GET /health`
- `GET /v1/config`
- `GET /v1/products`
- `GET /v1/products/<query>`
- `POST /v1/realtime/start`
- `POST /v1/realtime/<session_id>/frame`
- `POST /v1/realtime/<session_id>/stop`
- `GET /v1/photo/backgrounds`
- `POST /v1/photo/segment`
- `POST /v1/photo/fit`
- `POST /v1/photo/qwen`
- `GET /v1/captures`
- `POST /v1/captures`

## assistant API

### `GET /v1/assistant/health`

내부 assistant 서비스 상태 확인.

예시:

```json
{
  "ok": true,
  "data": {
    "assistant_service": "up",
    "chat": true,
    "recommend": true,
    "orchestrate": true,
    "style": true
  },
  "error": null,
  "meta": {
    "intent": "health",
    "source": "llm"
  }
}
```

### `POST /v1/assistant/chat`

작은 FitMate 위젯의 일반 대화 경로.

요청 예시:

```json
{
  "message": "오피스룩 상의 추천해줘",
  "session_id": "web-session-001",
  "page": "catalog",
  "selected_product_code": "upper_001",
  "context": {
    "gender": "male",
    "category": "upper"
  }
}
```

### `POST /v1/assistant/recommend`

추천 전용 경로.

요청 예시:

```json
{
  "query": "봄 남성 출근룩 추천",
  "mode": "outfit",
  "top_k": 3,
  "session_id": "web-session-001",
  "context": {
    "gender": "male",
    "category": "upper",
    "season": "봄",
    "occasion": "office"
  }
}
```

응답의 `recommendations[].product_code`는 반드시 `products.json.code`와 매핑된다.

### `POST /v1/assistant/orchestrate`

`fitmate.html` 팝업의 일반 메시지 기본 경로.

요청 예시:

```json
{
  "message": "이 상품이랑 어울리는 룩 추천해줘",
  "session_id": "fitmate-session-001",
  "page": "fitmate",
  "selected_product_code": "upper_001",
  "context": {
    "gender": "male",
    "category": "upper",
    "season": "봄",
    "occasion": "office"
  },
  "top_k": 5
}
```

응답은 intent에 따라 `reply`, `recommendations`, `coordinate_sets`, `style`, `ui_actions`를 포함할 수 있다.

### `POST /v1/assistant/uploads/style-image`

style 리뷰용 이미지 업로드.

입력:

- `multipart/form-data`
- 필드명: `image` 또는 `file`

응답 예시:

```json
{
  "ok": true,
  "data": {
    "asset_id": "assistant_img_xxx",
    "image_url": "/v1/assistant/assets/assistant_img_xxx",
    "mime_type": "image/jpeg",
    "width": 1024,
    "height": 1365
  },
  "error": null,
  "meta": {
    "intent": "style_upload",
    "source": "bff"
  }
}
```

### `GET /v1/assistant/assets/<asset_id>`

업로드된 assistant 이미지 preview / retrieval 경로.

- local backend면 local file을 읽는다.
- blob backend면 blob bytes를 읽는다.

### `POST /v1/assistant/style`

이미지 기반 style / TPO 리뷰 경로.

요청 예시:

```json
{
  "message": "이 룩이 어떤 TPO에 가장 잘 맞는지 한국어로 설명해줘.",
  "session_id": "fitmate-session-001",
  "page": "fitmate",
  "selected_product_code": "upper_001",
  "context": {
    "gender": "male",
    "occasion_hint": "office"
  },
  "images": {
    "user_outfit_asset_id": "assistant_img_xxx"
  }
}
```

`images` 규칙:

- `user_outfit_asset_id` 또는 `user_outfit_url` 중 하나는 필수
- `product_url`, `tryon_url`은 선택

응답 예시:

```json
{
  "ok": true,
  "data": {
    "review": {
      "one_line": "오피스 캐주얼로 가장 무난한 룩입니다.",
      "style_score": 7.8,
      "strengths": ["실루엣이 단정함"],
      "cautions": ["포인트가 약함"]
    },
    "tpo": {
      "primary": [{"label": "office", "reason": "단정한 밸런스"}],
      "secondary": [{"label": "date", "reason": "깔끔한 인상"}],
      "avoid": [{"label": "festival", "reason": "표현력이 약함"}]
    },
    "minimal_change": {
      "action": "replace_upper",
      "product_code": "upper_008",
      "name": "블레이저 자켓",
      "summary": "포멀, 오피스 | MALE",
      "thumbnail_url": "https://...",
      "reason": "상의에 구조감을 더하면 포멀 TPO 적합도가 높아집니다."
    }
  },
  "error": null,
  "meta": {
    "intent": "style",
    "source": "llm"
  }
}
```

## 업로드 이미지 저장 정책

- `STORAGE_BACKEND=blob`
  - `aibody-artifacts/assistant/style_uploads/...`
  - style 요청 시 read SAS URL 생성
- `STORAGE_BACKEND=local`
  - `runtime/assistant_uploads/...`

## 계약상 주의점

1. `analyze/submit`는 이름과 달리 실질적으로 동기 처리에 가깝다.
2. assistant 결과는 BFF가 카탈로그 기준으로 다시 정리한다.
3. assistant 업로드 이미지는 asset 파일은 Blob에 남더라도 asset 메타 일부는 서버 메모리에 의존한다.
