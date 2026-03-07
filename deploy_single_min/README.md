# deploy_single_min

`deploy_single_min`은 단일 Flask 애플리케이션 안에 다음 기능을 통합한 프로젝트다.

- 상품 카탈로그 및 상세 UI
- 실시간 신체/얼굴/감정 분석
- Decart 연동 FitStream 스튜디오
- 사진 기반 AI virtual try-on
- Azure Blob 기반 이미지/아티팩트 저장

## 실행 파일

- 앱 엔트리포인트: `run.py`
- Python 의존성: `requirements.txt`
- 백엔드 코드: `mvp_api/`
- 프런트엔드 정적 파일: `web/`
- 런타임 데이터: `runtime/`

## 문서 구조

모든 프로젝트 문서는 `docs/` 아래로 정리했다.

```text
docs/
  architecture/
  api/
  frontend/
  testing/
  project/
  handoff/
```

## 문서 인덱스

### Architecture

- [System Architecture](docs/architecture/SYSTEM_ARCHITECTURE.md)
- [Module Overview](docs/architecture/MODULE_OVERVIEW.md)
- [Integration Pipeline](docs/architecture/INTEGRATION_PIPELINE.md)
- [Deployment Architecture](docs/architecture/DEPLOYMENT_ARCHITECTURE.md)

### API

- [API Contract](docs/api/API_CONTRACT.md)

### Frontend

- [Web UI Flow](docs/frontend/WEBUI_FLOW.md)

### Testing

- [Test Scenarios](docs/testing/TEST_SCENARIOS.md)

### Project

- [Project Overview](docs/project/PROJECT_OVERVIEW.md)
- [Detail AI Try-On Integration Plan](docs/project/DETAIL_AI_TRYON_INTEGRATION_PLAN.md)

### Handoff

- [Agent Handoff](docs/handoff/AGENT_HANDOFF.md)

## 로컬 실행

```powershell
python -m flask --app run:app run --host=127.0.0.1 --port=8000
```

메인 UI:

- `http://127.0.0.1:8000/ui/`

## 비고

- 환경설정은 루트 `.env`를 사용한다.
- 외부 연동 기능은 Azure Blob, Decart, CatVTON, Qwen 설정이 필요하다.
- 문서 기준선은 현재 `deploy_single_min` 코드 구조다.
