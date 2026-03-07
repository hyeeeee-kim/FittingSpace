# WEBUI_FLOW

## 1. 문서 목적

이 문서는 `web/` 디렉터리와 `web/script.js`의 실제 동작을 기준으로 현재 UI 플로우를 정리한다. 향후 통합 프로젝트에서 프런트엔드 구조를 재설계하거나 LLM 기능을 붙일 때 기본 참조 문서로 사용한다.

## 2. 프런트엔드 전체 구조

현재 웹 UI는 세 개의 페이지와 하나의 메인 스크립트로 구성된다.

- `index.html`: 상품 카탈로그
- `detail.html`: 상품 상세 + AI virtual try-on
- `studio.html`: 실시간 FitStream
- `script.js`: 모든 페이지 로직을 공용으로 처리

페이지별로 JS 번들을 분리하지 않고, `script.js`가 페이지 여부를 감지해 초기화한다.

## 3. 초기화 흐름

### 3.1 페이지 부트스트랩

브라우저 로드 시 `initializePage()`가 호출된다.

실행 순서:

1. `initializeCatalogPages()`
2. `initializeStudioPage()`

### 3.2 페이지 판별 방식

`script.js`는 DOM 존재 여부로 현재 페이지를 판별한다.

- `isIndexPage()`
- `isDetailPage()`
- `isStudioPage()`

### 구조적 평가

- 장점: 파일이 적고 빠르게 개발 가능
- 단점: DOM 구조가 바뀌면 로직 감지가 깨질 수 있음

## 4. 공통 클라이언트 상태

### 4.1 `catalogState`

관리 항목:

- 상품 목록
- 현재 카테고리
- 현재 검색어

### 4.2 `studioState`

관리 항목:

- 카메라 stream
- realtime session id
- frame 전송 interval
- Decart client/SDK 상태
- 선택된 상품 preset
- capture timer/capture items

### 4.3 `detailTryOnState`

관리 항목:

- 업로드 파일
- segmentation filename
- step2 결과 파일명
- 선택된 배경
- 원본 이미지 크기
- 최종 이미지 소스
- 최종 결과 URL

### 4.4 `detailCameraState`

관리 항목:

- azimuth/elevation drag 상태
- preview texture
- canvas 크기 캐시

## 5. Catalog 화면 플로우

### 5.1 진입

사용자는 `/ui/` 또는 `index.html`로 진입한다.

### 5.2 데이터 로드

흐름:

1. `loadCatalog()`
2. `fetchCatalogList()`
3. `/v1/products` 호출
4. 실패 시 `app-config.js`의 preset fallback 사용

### 5.3 렌더링

`renderProductGrid()`가 상품 카드를 생성한다.

카드 링크 형식:

`detail.html?code=<product_code>`

### 5.4 사용자 상호작용

- 카테고리 필터
- 텍스트 검색
- 상품 카드 클릭

### 5.5 UI 특징

- 서버 렌더링이 아니라 브라우저에서 카탈로그를 가져와 동적으로 그림
- 카탈로그가 실패해도 최소 preset 상품으로 fallback 가능

## 6. Product Detail 화면 플로우

## 6.1 상품 조회

상세 페이지 로드 시 query string에서 다음 값을 순차 확인한다.

- `code`
- `id`
- `product`

이후:

1. `/v1/products/<query>` API 호출
2. 실패 시 local catalog에서 fallback 검색
3. 그래도 없으면 첫 상품 사용

### 6.2 상세 렌더링

`renderDetailProduct()`가 다음 항목을 채운다.

- 메인 이미지
- 상품명
- 요약
- 코드
- 이미지 갤러리
- `productImageUrl` hidden input

### 6.3 사진 업로드 플로우

사용자 액션:

- `UPLOAD PHOTO` 버튼 클릭
- 파일 선택

내부 동작:

1. `handleDetailPhotoUpload()`
2. FileReader로 미리보기 생성
3. preview 이미지를 output zone에 렌더링
4. original width/height 계산
5. `loadDetailBackgrounds()` 실행

### 6.4 배경 로드 플로우

`/v1/photo/backgrounds?limit=18` 호출 후 배경 grid 렌더링

실패 시:

- 배경 목록은 빈 상태로 렌더링
- 업로드 전이면 output zone에 에러 메시지 출력

## 7. Detail AI Try-On 플로우

현재 detail page의 핵심 기능은 3단계 파이프라인이다.

### Step 1. Segment

`runDetailSegmentStep()`

- request: `multipart/form-data`
- field: `photo`
- endpoint: `/v1/photo/segment`

결과:

- `seg_filename`
- `original_width`
- `original_height`

### Step 2. Fit

`runDetailFitStep()`

- request: JSON
- endpoint: `/v1/photo/fit`
- 입력:
  - segmentation 결과 파일명
  - product reference image URL
  - product code
  - 선택한 background filename
  - 원본 이미지 크기

결과:

- `result_file`
- `result_url`

### Step 3. Qwen

`runDetailQwenStep()`

- request: JSON
- endpoint: `/v1/photo/qwen`
- 입력:
  - Step 2 결과 파일명
  - azimuth
  - elevation

결과:

- base64 image
- output URL

### 실패 처리

Qwen 단계가 실패하면:

- Step 2 fitted image 유지
- fallback 메시지 표시
- 전체 플로우는 실패로 간주하지 않음

이 fallback은 실제 운영 UX에서 매우 현실적인 선택이다.

## 8. Qwen Camera UI 플로우

detail page에는 일반 slider 외에 custom camera preview canvas가 존재한다.

기능:

- azimuth handle drag
- elevation handle drag
- preset button
- angle summary 표시
- prompt preview 표시

### 의미

단순한 이미지 생성 버튼이 아니라, 사용자가 "카메라 뷰"를 조작하도록 설계되어 있다. 이는 future LLM prompt generation이나 scene control과 잘 연결될 수 있다.

## 9. Save / Share 플로우

### Save

`saveDetailResult()`

- 현재 결과 이미지를 fetch
- blob 변환
- anchor download
- 실패 시 새 창 열기 fallback

### Share

`shareDetailProduct()`

- `navigator.share` 우선 사용
- 없으면 clipboard write
- 그것도 실패하면 prompt로 URL 표시

## 10. Studio 화면 플로우

## 10.1 초기화

`initializeStudioPage()`가 실행한다.

주요 작업:

- capture timer 버튼 초기화
- studio meta 업데이트
- capture gallery 로드
- query string의 `product` 또는 `code`가 있으면 target product 사전 적용

### 10.2 카메라 시작

`toggleCamera()`

흐름:

1. `getUserMedia`로 카메라 획득
2. input video에 stream 연결
3. `/v1/realtime/start` 호출
4. session id 저장
5. 주기적 frame 전송 interval 시작
6. 첫 분석 프레임 제출

### 10.3 실시간 분석

`sendRealtimeFrame()`

흐름:

1. input video frame을 canvas로 캡처
2. JPEG blob 생성
3. `/v1/realtime/<session_id>/frame` 업로드
4. 결과 JSON 수신
5. body/face/emotion card 갱신
6. raw JSON panel 업데이트

### 10.4 Decart 연결

`startRealtimeFit()` -> `connectDecartRealtime()`

흐름:

1. `/v1/decart/client-token` 호출
2. Decart CDN SDK 동적 import
3. client token으로 Decart client 생성
4. 필요 시 상품 reference image와 prompt를 initialState로 전달
5. remote output stream을 `outputCamera`에 연결

### 10.5 상품 적용

`applyTargetProductCode()`

동작:

- API에서 상품 조회
- 실패 시 local catalog / preset fallback
- 선택된 상품 카드 렌더링
- Decart 연결 중이면 garment image 즉시 적용

### 10.6 Prompt 적용

`applyDecartPrompt()`

동작:

- manual prompt를 Decart client에 전달
- `setPrompt` 또는 `set({ prompt })` 방식 지원

### 10.7 Capture

`captureDecartOutput()`

흐름:

1. output video frame 캡처
2. `/v1/captures`에 업로드
3. capture gallery 재조회

## 11. Chatbot UI 상태

`index.html`에는 FitMate 챗봇 UI가 존재한다.

현재 상태:

- 열기/닫기/확장 UI만 존재
- 실제 backend 요청 로직 없음
- quick reply 버튼도 미연결 상태

### 통합 프로젝트 시사점

이 영역은 LLM 프로젝트와의 가장 직접적인 통합 지점이 될 수 있다.

## 12. 프런트엔드 API 경계

`API_BASE`는 세 종류를 정의한다.

- `decart`
- `qwen`
- `llm`

하지만 실제 코드에서 핵심 호출은 대부분 `decart` base를 향한다. 즉, 현재 프런트는 별도 LLM/BFF가 있는 구조를 완전히 쓰고 있지 않다.

## 13. UX 및 구조적 장단점

### 장점

- 빠르게 데모 가능한 통합 UX
- 같은 스크립트에서 세 페이지를 일관되게 관리
- fallback 로직이 비교적 많이 들어가 있음

### 단점

- page-specific logic이 한 파일에 몰려 있음
- 테스트 분리가 어려움
- DOM 의존도가 높음
- 실제 챗봇/LLM 기능은 자리만 있고 구현이 없음

## 14. 통합 프로젝트에서의 권장 프런트 구조

실무 기준으로는 아래처럼 쪼개는 것이 적절하다.

- `catalog-page.js`
- `detail-tryon-page.js`
- `studio-page.js`
- `api-client.js`
- `state-store.js`
- `llm-chat-widget.js`
- `decart-adapter.js`

## 15. 결론

현재 Web UI는 겉보기보다 훨씬 많은 제품 흐름을 포함한다.

- 상품 탐색
- 상품 상세
- 사진 try-on
- 실시간 분석
- Decart 연결
- capture gallery

즉, 이 프로젝트의 프런트엔드는 단순 쇼핑몰 UI가 아니라 **commerce UI + AI experience console**에 가깝다.
