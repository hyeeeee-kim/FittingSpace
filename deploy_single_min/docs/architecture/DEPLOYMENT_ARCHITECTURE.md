# DEPLOYMENT_ARCHITECTURE

## 목적

Azure 배포 기준으로 현재 서비스 구성을 정리한다.

## 런타임 배포 구조

```text
Browser
  -> deploy_single_min (public)
     -> fittingspace_llm (internal or restricted)
     -> Azure Blob
     -> Decart / CatVTON / Qwen
```

## 서비스 역할

### `deploy_single_min`

- public endpoint 제공
- 정적 UI 제공
- assistant BFF 제공
- Blob artifact 저장
- photo try-on orchestration

### `fittingspace_llm`

- private 또는 제한된 endpoint 권장
- `X-API-Key` 기반 보호
- chat / recommend / orchestrate / style 제공
- event log를 Blob에 저장

## Blob 컨테이너 권장 구조

- `aibody-artifacts`
  - `runtime/...`
  - `assistant/style_uploads/...`
- `fitting-logs`
- `input`
- `model`
- `segmentation`
- `qwenoutput`
- `catvtonoutput`
- `background`
- `products`

## 컨테이너 정책

- 권장 기본값은 private
- 상품 이미지와 assistant 업로드 이미지는 읽기 시점에 SAS 사용
- assistant 업로드는 현재 `deploy_single_min`이 Blob read SAS를 생성한다

## 환경변수 매핑

### `deploy_single_min`

- `STORAGE_BACKEND=blob`
- `AZURE_BLOB_CONNECTION_STRING`
- `AZURE_BLOB_CONTAINER=aibody-artifacts`
- `AZURE_BLOB_PREFIX=runtime`
- `PHOTO_STORAGE_CONNECTION_STRING`
- `PHOTO_INPUT_CONTAINER=input`
- `PHOTO_MODEL_CONTAINER=model`
- `PHOTO_SEGMENTATION_CONTAINER=segmentation`
- `PHOTO_QWEN_OUTPUT_CONTAINER=qwenoutput`
- `PHOTO_CATVTON_OUTPUT_CONTAINER=catvtonoutput`
- `PHOTO_BACKGROUND_CONTAINER=background`
- `LLM_INTERNAL_BASE_URL`
- `LLM_INTERNAL_API_KEY`

### `fittingspace_llm`

- `AZURE_STORAGE_CONNECTION_STRING`
- `BLOB_CONTAINER_NAME=fitting-logs`
- `BLOB_PREFIX=poc/`
- `AZURE_STORAGE_ACCOUNT_KEY`
- `API_KEY`
- `MODEL_PROVIDER`
- `AZURE_OPENAI_*`

## 운영상 중요한 점

- `aibody-artifacts`는 업로드된 style 이미지와 runtime artifact를 함께 담는다.
- assistant 업로드 이미지 분석은 Blob read SAS에 의존하므로, storage connection string에 `AccountKey`가 포함되어야 한다.
- `model` 컨테이너에는 실제 모델 파일이 있어야 한다.
- `background`에는 실제 배경 이미지가 있어야 한다.
- `products`를 LLM metadata와 같이 쓸 경우 blob 구조와 metadata가 일치해야 한다.

## 현재 운영 리스크

- photo try-on 외부 서비스 장애 시 전체 상세/스튜디오 기능이 흔들릴 수 있다.
- assistant asset 메타 일부는 메모리에 의존하므로 재시작 후 오래된 업로드 재사용은 보장되지 않는다.
- 카탈로그 이미지가 외부 SAS URL과 Blob metadata 기반 SAS 두 경로로 공존한다.
