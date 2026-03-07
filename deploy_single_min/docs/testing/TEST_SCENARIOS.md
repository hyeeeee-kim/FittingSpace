# TEST_SCENARIOS

## 1. 문서 목적

이 문서는 `deploy_single_min`의 현재 기능을 기준으로 팀 프로젝트 수준의 테스트 시나리오를 정의한다. 자동화 가능한 테스트와 수동 검증 시나리오를 함께 포함하며, 통합 프로젝트의 QA 기준선으로 활용할 수 있다.

## 2. 테스트 전략 개요

현재 시스템은 아래 특성을 가진다.

- 단일 Flask 앱
- 외부 AI 서비스 다수 의존
- 브라우저 기능 포함
- 카메라/이미지 업로드 사용
- Blob storage 의존

따라서 테스트는 한 가지 방식으로 충분하지 않다. 아래 5계층 전략이 현실적이다.

1. Unit test
2. API contract test
3. Integration test
4. Browser E2E test
5. 운영 smoke test

## 3. 테스트 환경 구분

### Local Mock 환경

목적:

- core validation 및 UI 기본 흐름 확인

조건:

- local storage 허용
- 외부 API 일부 mock

### Integrated Staging 환경

목적:

- Blob + CatVTON/Qwen/Decart 연동 검증

조건:

- staging secret 사용
- 실서비스와 유사한 네트워크 조건

### Production Smoke 환경

목적:

- 배포 직후 핵심 기능 생존 확인

조건:

- 최소 데이터로 빠르게 점검

## 4. 우선순위 체계

- `P0`: 배포 막는 핵심 실패
- `P1`: 주요 기능 실패
- `P2`: 품질/회복성/UX

## 5. Catalog / Product 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| CAT-001 | P0 | `/v1/products` 호출 | 200, `count`와 `items` 반환 |
| CAT-002 | P0 | 상품 code로 상세 조회 | 200, `code` 일치 |
| CAT-003 | P1 | 상품 alias로 상세 조회 | 동일 상품 반환 |
| CAT-004 | P1 | 상품 name으로 상세 조회 | 동일 상품 반환 |
| CAT-005 | P1 | 없는 상품 조회 | 404, error 반환 |
| CAT-006 | P1 | 상세 조회 시 이미지 확장 가능 상품 | `all_images`가 확장되어 반환 |
| CAT-007 | P2 | reference image proxy 호출 | 이미지 binary 응답 |
| CAT-008 | P2 | 카탈로그 JSON 손상 | 적절한 404/에러 처리 |

## 6. Analyze API 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| ANA-001 | P0 | 정상 front/side 이미지로 `/v1/analyze` 호출 | body/face/emotion 결과 반환 |
| ANA-002 | P0 | `front_image` 누락 | 400 |
| ANA-003 | P0 | `side_image` 누락 | 400 |
| ANA-004 | P1 | 잘못된 gender 입력 | 400 |
| ANA-005 | P1 | height 범위 이탈 | 400 |
| ANA-006 | P1 | weight 범위 이탈 | 400 |
| ANA-007 | P1 | HEIC 업로드 | 400 |
| ANA-008 | P1 | 디버그 활성화 | debug overlay/log URL 생성 |
| ANA-009 | P2 | `request_decart=true` | decart 필드 존재 |
| ANA-010 | P2 | `/v1/analyze/submit` 호출 | 즉시 completed 응답 |

## 7. Photo Try-On 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| TRY-001 | P0 | `/v1/photo/backgrounds` 조회 | 배경 목록 반환 |
| TRY-002 | P0 | 사람 사진으로 `/v1/photo/segment` | `seg_filename` 반환 |
| TRY-003 | P0 | 인물 없는 사진으로 segment | 실패 메시지 반환 |
| TRY-004 | P0 | segment 후 `/v1/photo/fit` 정상 호출 | fitted result 반환 |
| TRY-005 | P0 | fit 후 `/v1/photo/qwen` 정상 호출 | qwen output 반환 |
| TRY-006 | P1 | `background_filename` 누락 | 400 |
| TRY-007 | P1 | `garment_image_url` 누락 | 400 |
| TRY-008 | P1 | Qwen azimuth 360 이상 | 400 |
| TRY-009 | P1 | Qwen elevation -31 이하 | 400 |
| TRY-010 | P1 | CatVTON 장애 | 실패 메시지 반환 |
| TRY-011 | P1 | Qwen timeout | detail UI는 Step 2 결과 유지 |
| TRY-012 | P2 | 모델 파일 미존재 시 blob/model fallback | segmentation 동작 |

## 8. Realtime 분석 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| RT-001 | P0 | `/v1/realtime/start` 정상 호출 | session id 반환 |
| RT-002 | P0 | frame 업로드 정상 | latest summary 반환 |
| RT-003 | P0 | stop 호출 | status=`stopped` |
| RT-004 | P1 | 존재하지 않는 session에 frame 업로드 | 404 |
| RT-005 | P1 | 잘못된 `view` 값 업로드 | 400 |
| RT-006 | P1 | session stop 후 frame 업로드 | 404 또는 inactive 처리 |
| RT-007 | P2 | 일정 시간 후 realtime JSONL 생성 확인 | tick 로그 존재 |
| RT-008 | P2 | front/side 분리 view 테스트 | 마지막 frame 슬롯 반영 |

## 9. Decart 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| DEC-001 | P0 | `request_decart=false`로 token 요청 | `mode=off`, `reason=not_requested` |
| DEC-002 | P0 | API key 없음 | `mode=off`, `reason=missing_api_key` |
| DEC-003 | P1 | mock mode 활성 | client token 미반환, policy reason 반환 |
| DEC-004 | P1 | 실제 token 발급 성공 | `mode=on`, `client_token` 반환 |
| DEC-005 | P1 | Decart API 장애 | `mode=error`, reason 포함 |
| DEC-006 | P2 | 브라우저 SDK 로드 실패 | studio에 에러 표시 |

## 10. Capture 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| CAP-001 | P0 | blob backend에서 capture 업로드 | 업로드 성공 |
| CAP-002 | P0 | 업로드 후 `/v1/captures` 조회 | gallery item 포함 |
| CAP-003 | P1 | local backend에서 capture 업로드 | 503 |
| CAP-004 | P1 | `capture_image` 누락 | 400 |
| CAP-005 | P2 | session_id/product_code 포함 업로드 | metadata가 blob에 저장 |
| CAP-006 | P2 | capture file 조회 | binary image 반환 |

## 11. Frontend E2E 시나리오

### Catalog

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| UI-001 | P0 | `/ui/` 로드 | 카탈로그 그리드 렌더링 |
| UI-002 | P1 | 카테고리 클릭 | 목록 필터링 |
| UI-003 | P1 | 검색 입력 | 카드 필터링 |
| UI-004 | P2 | API 실패 시 preset fallback | 최소 상품 카드 렌더링 |

### Detail

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| UI-101 | P0 | 상세 페이지 진입 | 상품 정보 렌더링 |
| UI-102 | P0 | 사진 업로드 | preview 표시 |
| UI-103 | P0 | 배경 선택 후 Generate | 결과 이미지 표시 |
| UI-104 | P1 | Qwen 실패 유도 | Step 2 결과 + fallback note 표시 |
| UI-105 | P1 | azimuth/elevation 조작 | summary/prompt 텍스트 갱신 |
| UI-106 | P2 | save 버튼 | 파일 다운로드 또는 새 창 fallback |
| UI-107 | P2 | share 버튼 | share/clipboard/prompt 중 하나 동작 |

### Studio

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| UI-201 | P0 | 카메라 ON | input video 표시 |
| UI-202 | P0 | realtime frame 반영 | body/face/emotion 카드 업데이트 |
| UI-203 | P1 | target product 적용 | selected product card 표시 |
| UI-204 | P1 | Decart 연결 성공 | output video 연결 |
| UI-205 | P1 | prompt 적용 | success 상태 표시 |
| UI-206 | P1 | capture 버튼 | gallery 갱신 |
| UI-207 | P2 | 타이머 capture | countdown 후 capture 저장 |

## 12. 회복성 / 실패 처리 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| RES-001 | P0 | Blob 인증 실패 | API가 명확한 에러 반환 |
| RES-002 | P1 | CatVTON timeout | detail step 2 실패 메시지 |
| RES-003 | P1 | Qwen init retry 모두 실패 | step 3 실패 메시지 |
| RES-004 | P1 | Decart token API 500 | studio connect 실패 메시지 |
| RES-005 | P2 | 프레임 업로드 중 네트워크 끊김 | frameInFlight 해제, 재시도 가능 |
| RES-006 | P2 | 서버 재시작 후 realtime session 조회 | 세션 유실이 명확히 드러남 |

## 13. 데이터 품질 시나리오

| ID | Priority | 시나리오 | 기대 결과 |
| --- | --- | --- | --- |
| DATA-001 | P1 | `products.json`에 code 없는 항목 | 목록에서 제외 |
| DATA-002 | P1 | alias 중복 | normalize 후 정상 검색 |
| DATA-003 | P2 | thumbnail 없는 상품 | 대체 이미지 사용 |
| DATA-004 | P2 | blob listing 가능한 상품 | look/product 이미지 분리 |

## 14. 자동화 권장 범위

### 바로 자동화 가능한 영역

- `settings.py`
- `storage.py`
- `pipeline.py` 일부 pure logic
- `app.py` validation/API contract
- product lookup normalization

### mock 기반 자동화 권장

- `photo_tryon_service.py`
- `decart_service.py`
- capture blob list/upload

### 수동 또는 고급 E2E 권장

- 실제 카메라/Decart 연결
- Qwen/Gradio 외부 응답
- 브라우저 share API

## 15. 테스트 더블 전략

통합 프로젝트에서는 외부 서비스를 모두 실 호출하면 테스트가 불안정해진다. 아래 mock 계층이 필요하다.

### Mock 대상

- Azure Blob
- CatVTON API
- Qwen client
- Decart token API

### Stub 데이터

- 샘플 product catalog
- person/no-person test 이미지
- front/side 분석 이미지 세트
- background 이미지 세트

## 16. 배포 전 Smoke Test 최소 세트

배포 직후 반드시 확인할 최소 시나리오:

1. `/health` 200
2. `/ui/` 로드
3. `/v1/products` 200
4. 상세 페이지 상품 진입
5. `/v1/photo/backgrounds` 200
6. studio 카메라 시작
7. realtime frame 1회 성공
8. capture gallery 조회

## 17. 통합 프로젝트 추가 시나리오 제안

향후 LLM 프로젝트가 붙으면 아래 테스트를 추가해야 한다.

### LLM 추천

- body_shape 기반 추천 응답
- 상품명/카테고리 자연어 검색
- 빈 추천 결과 fallback

### LLM 챗봇

- FitMate widget message round-trip
- 현재 선택 상품 컨텍스트 반영
- timeout 시 graceful fallback

### Prompt Generation

- studio prompt auto-complete
- detail page 설명 문구 생성

## 18. 결론

이 프로젝트는 단순 API 테스트만으로 품질을 보장할 수 없다. 실제 품질은 아래 세 층이 동시에 안정적이어야 나온다.

1. API validation
2. 외부 서비스 연동
3. 브라우저 사용자 흐름

통합 프로젝트로 확장할수록 테스트의 핵심은 "정답 여부"보다 "실패했을 때도 사용자 흐름이 유지되는가"로 이동한다.
