# AGENT_HANDOFF

## 현재 상태

`deploy_single_min`과 `fittingspace_llm`의 1차 통합은 완료된 상태다.

현재 연결된 assistant 경로:

- `chat`
- `recommend`
- `orchestrate`
- `style`

현재 프런트 상태:

- 작은 FitMate 위젯 제공
- `fitmate.html` 팝업 제공
- 위젯 / 팝업 히스토리 동기화
- 이미지 업로드 및 style 리뷰 가능

## 핵심 파일

- `mvp_api/app.py`
- `mvp_api/assistant_gateway.py`
- `mvp_api/settings.py`
- `mvp_api/storage.py`
- `web/script.js`
- `web/fitmate.html`
- `runtime/catalog/products.json`

## 중요한 런타임 가정

- 브라우저는 `fittingspace_llm`을 직접 호출하지 않는다.
- `deploy_single_min`이 BFF다.
- `product_id == code`
- Blob backend 사용 시 assistant 업로드는 `aibody-artifacts/assistant/style_uploads/...`
- style 실모델 경로는 Blob read SAS를 사용한다.

## 현재 꼭 알아야 할 점

1. assistant 업로드 asset 메타 일부는 메모리에 남아 있으므로 서버 재시작 후 오래된 `asset_id` 재사용은 보장되지 않는다.
2. photo try-on은 모델 파일과 background 데이터가 있어야 한다.
3. 카탈로그 URL과 `products` 컨테이너 메타가 다르면 이미지 운영 정책이 이중화될 수 있다.

## 다음 우선순위 후보

1. custom style prompt를 일반 입력창과 연결
2. style 결과 저장 / 히스토리
3. assistant asset 메타 영속화
4. deployment env example 정리
