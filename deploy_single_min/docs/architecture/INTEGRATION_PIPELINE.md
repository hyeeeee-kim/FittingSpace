# INTEGRATION_PIPELINE

## 목적

`deploy_single_min`과 `fittingspace_llm`이 어떤 순서와 데이터 구조로 연결되는지 정리한다.

## 통합 원칙

- 메인 앱은 `deploy_single_min`
- LLM은 `fittingspace_llm`
- 브라우저는 LLM 서비스에 직접 접근하지 않음
- BFF가 문맥 조합, 응답 정규화, fallback 처리를 담당

## 현재 연결된 BFF 경로

- `GET /v1/assistant/health`
- `POST /v1/assistant/chat`
- `POST /v1/assistant/recommend`
- `POST /v1/assistant/orchestrate`
- `POST /v1/assistant/uploads/style-image`
- `POST /v1/assistant/style`

## 1. chat 파이프라인

1. 위젯이 `/v1/assistant/chat` 호출
2. BFF가 `selected_product_code`, `page`, `context` 보강
3. `assistant_gateway.chat()` 호출
4. `fittingspace_llm /chat`
5. 응답을 BFF envelope로 감싸 반환

## 2. recommend 파이프라인

1. 브라우저가 `/v1/assistant/recommend` 호출
2. BFF가 `mode`, `top_k`, `context`를 필터로 정리
3. `assistant_gateway.recommend()` 호출
4. `fittingspace_llm /recommend`
5. 추천 결과의 `product_id`를 `products.json.code`와 조인
6. `name`, `summary`, `thumbnail_url` 보강 후 반환

## 3. orchestrate 파이프라인

1. `fitmate.html` 일반 메시지 입력
2. 브라우저가 `/v1/assistant/orchestrate` 호출
3. BFF가 현재 상품, 페이지, season, occasion 등을 구조화
4. `assistant_gateway.orchestrate()` 호출
5. `fittingspace_llm /chat/orchestrate`
6. `chat`, `recommend`, `hybrid` intent를 공통 payload로 매핑

## 4. style 이미지 리뷰 파이프라인

### 4-1. 이미지 업로드

1. 팝업에서 이미지 선택
2. 브라우저가 `POST /v1/assistant/uploads/style-image`
3. Flask가 파일 유효성 검사
4. storage backend에 저장
5. `asset_id`, `image_url`, `width`, `height` 반환

저장 위치:

- local backend
  - `runtime/assistant_uploads/...`
- blob backend
  - `aibody-artifacts/assistant/style_uploads/...`

### 4-2. style 리뷰 실행

1. 브라우저가 `asset_id` 또는 현재 페이지 결과 URL을 style payload에 포함
2. BFF가 `images.user_outfit_asset_id`를 실제 분석용 URL로 변환
3. blob backend면 Blob read SAS URL 생성
4. `selected_product_code`가 있으면 `reference_image_url`도 함께 전달
5. `assistant_gateway.style()` 호출
6. `fittingspace_llm /chat/style`
7. 응답을 아래 구조로 매핑

```json
{
  "review": {},
  "tpo": {},
  "minimal_change": {}
}
```

### 4-3. 최소 수정 상품 매핑

1. upstream `minimal_change.product_id` 수신
2. `products.json.code`와 조인
3. `product_code`, `name`, `summary`, `thumbnail_url` 보강
4. 카드 1개만 표시

## 5. 팝업 / 위젯 상태 동기화

- 작은 위젯과 `fitmate.html`은 공통 브라우저 저장소를 사용
- 동기화 대상:
  - session id
  - chat history
  - current page context
  - selected product
  - style image selection
  - style review 결과 요약

## 6. Blob / SAS 정책

- 상품 이미지
  - 기존 카탈로그 URL 또는 SAS URL 사용
- assistant 업로드 이미지
  - private Blob에 저장 가능
  - 리뷰 요청 시 read SAS URL 생성
- event log
  - `fitting-logs`에 저장

## 현재 남은 과제

- assistant 업로드 asset 메타를 재시작 후에도 복구할지 결정
- photo try-on 결과와 style 리뷰 결과의 장기 저장 전략 정의
- `products` 컨테이너와 프런트 카탈로그 이미지 소스 통일 여부 결정
