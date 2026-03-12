# TEST_SCENARIOS

## 목적

현재 구현 기준으로 우선 확인해야 할 수동 테스트 시나리오를 정리한다.

## 1. 기본 헬스체크

- `GET /health`가 `200`
- `GET /v1/assistant/health`가 `ok=true`
- assistant health에서 `chat`, `recommend`, `orchestrate`, `style`가 정상 상태

## 2. catalog FitMate

- 카탈로그 페이지 진입
- 작은 위젯 열기
- 메시지 전송
- 답변 버블 표시
- 추천 카드 표시
- 카드 클릭 시 상세 페이지 이동

## 3. fitmate 팝업 대화

- `Open` 또는 상단 `FITMATE` 클릭
- 새 팝업 열림
- 팝업에서 일반 메시지 전송
- `/v1/assistant/orchestrate` 응답 반영
- 추천성 질문이면 추천 카드 표시

## 4. 팝업 / 위젯 동기화

- 위젯에서 대화 후 팝업 열기
- 대화 히스토리가 팝업에도 보이는지 확인
- 팝업에서 대화 후 위젯 재오픈
- 요약이 반영되는지 확인

## 5. style 이미지 업로드

- 팝업에서 이미지 선택
- `/v1/assistant/uploads/style-image`가 `ok=true`
- preview 이미지 표시
- `asset_id` 생성
- 업로드 후 상태 문구 정상 표시

## 6. style 리뷰

- `이 룩 어디에 어울려?` 버튼 클릭
- `/v1/assistant/style`가 `ok=true`
- `meta.source=llm`
- `review.one_line`
- `review.style_score`
- `tpo.primary`
- `tpo.secondary`
- `tpo.avoid`
- `minimal_change` 표시

## 7. 최소 수정 상품 매핑

- `minimal_change.product_code`가 실제 카탈로그에 존재
- 상품 카드에 이름 / 썸네일 / 요약 표시
- 카드 클릭 시 상세 페이지 이동

## 8. detail 결과 재사용

- detail에서 try-on 결과 생성
- 팝업에서 `Use Current Result`
- style 리뷰 실행
- 현재 결과 기반으로 분석이 수행되는지 확인

## 9. studio 결과 재사용

- studio에서 capture 생성
- 팝업에서 현재 결과 재사용
- style 리뷰 실행
- 최신 capture 기반으로 분석이 수행되는지 확인

## 10. Blob / SAS 검증

- `STORAGE_BACKEND=blob`
- 업로드 후 `aibody-artifacts/assistant/style_uploads/...`에 blob 생성
- style 요청 시 private Blob read SAS로 upstream 호출 가능
- public access 없이도 실모델 분석이 동작하는지 확인

## 11. fallback 검증

- `fittingspace_llm` 중지
- chat / recommend / style 요청
- UI가 완전히 깨지지 않고 fallback 문구 또는 기본 추천 제공

## 12. 실모델 검증

- `MODEL_PROVIDER=azure_openai`
- `FALLBACK_TO_MOCK=false`
- chat 실모델 응답 확인
- recommend 실모델 응답 확인
- style 실모델 응답 확인

## 13. 현재 확인 필요 리스크

- 서버 재시작 후 오래된 `asset_id` 재사용 동작
- photo try-on 외부 API 장애 시 화면 fallback
- 카탈로그 이미지와 LLM metadata 이미지 출처 불일치
