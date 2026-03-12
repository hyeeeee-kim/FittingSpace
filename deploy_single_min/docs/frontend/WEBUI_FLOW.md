# WEBUI_FLOW

## 목적

현재 프런트가 어떤 화면과 상호작용 흐름으로 동작하는지 설명한다.

## 화면 구성

- `index.html`
- `detail.html`
- `studio.html`
- `fitmate.html`

## 1. 카탈로그 화면

주요 역할:

- 상품 목록 로드
- 필터 / 검색
- 작은 FitMate 위젯 제공

FitMate 흐름:

1. 사용자가 작은 위젯에서 메시지 입력
2. `/v1/assistant/chat` 호출
3. 답변 버블 렌더링
4. 추천 카드가 있으면 같이 표시
5. 카드 클릭 시 `detail.html?code=...` 이동

## 2. 상세 화면

주요 역할:

- 상품 정보 표시
- try-on 입력 / 결과 표시
- 현재 상품 문맥 유지

FitMate 관련:

- 상단 `FITMATE` 버튼으로 팝업 이동 가능
- 현재 선택 상품 코드와 이미지 문맥을 팝업으로 전달
- style 리뷰 시 현재 try-on 결과를 재사용할 수 있음

## 3. 스튜디오 화면

주요 역할:

- realtime 분석
- Decart 연결
- capture 갤러리

FitMate 관련:

- 현재 선택 상품
- 최신 capture URL
- body / emotion 등 분석 스냅샷을 팝업으로 전달

## 4. `fitmate.html` 팝업

팝업은 실제 assistant 워크스페이스다.

현재 제공 기능:

- 일반 대화
- orchestrate 기반 추천
- 이미지 업로드
- 현재 페이지 결과 재사용
- style / TPO 리뷰
- 최소 수정 상품 추천

### 팝업 내 일반 대화

1. 입력창에 메시지 입력
2. `/v1/assistant/orchestrate` 호출
3. intent별로 추천 카드 또는 답변 표시

### 팝업 내 style 리뷰

1. 이미지 업로드 또는 `Use Current Result`
2. quick button 선택
   - `이 룩 어디에 어울려?`
   - `우리 상품으로 최소 수정 추천`
3. `/v1/assistant/style` 호출
4. 결과 카드 표시

표시 구성:

- style score
- 한 줄 요약
- TPO 3구간
  - primary
  - secondary
  - avoid
- 최소 수정 상품 카드 1개

## 5. 위젯 / 팝업 동기화

- 같은 탭 기준으로 위젯과 팝업은 상태를 공유한다.
- 공유 대상:
  - 세션 ID
  - 대화 히스토리
  - selected product
  - 현재 페이지 컨텍스트
  - style 이미지 선택
  - style 결과 요약

작은 위젯은 이미지 리뷰 상세 UI를 직접 그리지 않고, 팝업의 진입점 역할만 맡는다.

## 6. 현재 UX 특징

- `Open`은 새 팝업 창을 여는 흐름
- 팝업에서 한 대화는 작은 위젯에도 반영
- 이미지 리뷰는 팝업에 집중
- 일반 텍스트 대화와 이미지 리뷰 경로가 분리됨

## 7. 현재 한계

- 일반 입력창에 이미지를 선택한 상태에서 바로 custom style prompt를 보내는 경로는 아직 분리되어 있지 않다.
- style 결과 카드의 일부 UI 라벨은 영어 표현이 남아 있을 수 있다.
