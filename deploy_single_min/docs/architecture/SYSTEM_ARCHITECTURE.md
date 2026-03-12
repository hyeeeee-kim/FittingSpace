# SYSTEM_ARCHITECTURE

## 목적

이 문서는 `deploy_single_min`이 현재 어떤 런타임 구조로 동작하는지, 그리고 `fittingspace_llm`과 어떻게 연결되는지를 코드 기준으로 정리한다.

## 상위 구조

```text
Browser
  -> deploy_single_min (Flask)
     -> runtime/catalog/products.json
     -> Azure Blob Storage
     -> Decart / CatVTON / Qwen
     -> fittingspace_llm (FastAPI)
```

## 핵심 특징

- 브라우저는 `fittingspace_llm`을 직접 호출하지 않는다.
- `deploy_single_min`이 BFF 역할을 하며 assistant 요청을 정규화한다.
- 상품 데이터의 canonical ID는 `products.json.code`다.
- assistant 추천 결과의 `product_id`는 이 `code`와 동일 규칙을 사용한다.
- FitMate 이미지 리뷰는 사용자 업로드 이미지 또는 현재 페이지 결과 이미지를 기반으로 수행된다.

## 주요 계층

### 1. UI 계층

- `web/index.html`
- `web/detail.html`
- `web/studio.html`
- `web/fitmate.html`
- `web/script.js`
- `web/style.css`

역할:

- 카탈로그, 상세, 스튜디오 렌더링
- FitMate 위젯 / 팝업 상태 유지
- assistant request payload 구성
- 이미지 업로드 및 style 리뷰 UI 제공

### 2. Flask BFF 계층

- `mvp_api/app.py`
- `mvp_api/assistant_gateway.py`
- `mvp_api/settings.py`
- `mvp_api/storage.py`

역할:

- `/v1/assistant/*` 노출
- 카탈로그와 recommendation 결과 매핑
- 업로드 이미지 저장
- Blob read SAS URL 생성
- upstream 에러를 BFF envelope로 변환

### 3. 내부 LLM 서비스 계층

- `fittingspace_llm /chat`
- `fittingspace_llm /recommend`
- `fittingspace_llm /chat/orchestrate`
- `fittingspace_llm /chat/style`

역할:

- 일반 대화
- 임베딩 기반 추천
- intent 기반 orchestrate
- 이미지 style / TPO 평가

### 4. 외부 스토리지 / 외부 서비스

- Azure Blob
- Decart
- CatVTON API
- Qwen Space

## FitMate 흐름

### 일반 대화

1. 브라우저가 작은 위젯 또는 `fitmate.html`에서 메시지 입력
2. 위젯은 `/v1/assistant/chat`, 팝업은 `/v1/assistant/orchestrate` 호출
3. Flask가 현재 상품 / 페이지 문맥을 보강
4. `fittingspace_llm` 호출
5. 추천 결과는 카탈로그와 다시 조인해 UI-friendly payload로 반환

### 이미지 style 리뷰

1. 사용자가 팝업에서 이미지를 업로드하거나 현재 결과를 재사용
2. `POST /v1/assistant/uploads/style-image`
3. Flask가 이미지를 Blob 또는 local runtime에 저장
4. Blob backend이면 `aibody-artifacts/assistant/style_uploads/...`에 저장
5. style 요청 시 Blob read SAS URL 생성
6. `POST /v1/assistant/style`
7. Flask가 `fittingspace_llm /chat/style` 호출
8. 응답을 `review + tpo + minimal_change` 구조로 정리
9. 최소 수정 상품은 메인 카탈로그 기준으로 카드 1개로 매핑

## 데이터 소스

### 상품

- `runtime/catalog/products.json`

중요 필드:

- `code`
- `name`
- `category`
- `gender`
- `style_tags`
- `thumbnail_url`
- `reference_image_url`

### runtime artifact

- `runtime/logs`
- `runtime/overlays`
- `runtime/jobs`
- `runtime/realtime`

### Blob artifact

- `aibody-artifacts/runtime/...`
- `aibody-artifacts/assistant/style_uploads/...`

## 현재 상태 요약

- assistant `chat`, `recommend`, `orchestrate`, `style` BFF 모두 노출됨
- `fitmate.html` 팝업은 이미지 업로드와 style 리뷰까지 연결됨
- assistant 업로드 이미지는 Blob read SAS 기반으로 실모델에 전달됨
- photo try-on은 별도 Blob 컨테이너와 외부 서비스에 의존함

## 현재 남은 운영 리스크

- assistant 업로드 asset 메타는 메모리에도 유지되므로 서버 재시작 직후 오래된 `asset_id` 재사용은 보장되지 않는다.
- photo try-on은 모델 파일, background 이미지, 외부 API 설정이 맞아야 전체 경로가 동작한다.
- 카탈로그 이미지 URL과 LLM metadata 이미지 컨테이너 정책이 다르면 운영 시 혼선이 생길 수 있다.
