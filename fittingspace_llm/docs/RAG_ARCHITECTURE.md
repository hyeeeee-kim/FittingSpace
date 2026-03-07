# RAG Architecture (PoC)

## Status
- Retrieval-first local RAG is implemented for `POST /recommend`.
- `mode=outfit` uses deterministic coordinate-set ranking.
- Thin intent router and hybrid orchestration are implemented in `POST /chat/orchestrate`.
- No full agent framework is introduced.

## Goal
Provide fast, inspectable recommendation behavior that can be combined with style analysis without changing existing endpoint contracts.

## Non-Goals (PoC)
- No autonomous planner/agent graph.
- No DB migration or external orchestration infra.
- No LLM-based scoring inside coordinate ranking.
- No raw text/image URL persistence in event blobs.

## High-Level Flow

```text
Client
  -> /chat/orchestrate (optional)
       -> intent router (rule-based)
       -> chat | style | recommend | hybrid
          hybrid: style -> recommend
  -> /recommend (direct path still supported)
       -> query embedding (Azure OpenAI)
       -> local similarity search (NumPy)
       -> coordinate engine (for outfit mode)
       -> SAS URL enrichment
```

## Core Components

### 1) Product Dataset and Vector Assets
- `metadata/metadata.json`
- `data/embeddings.npy`
- `data/embeddings_meta.json`
- Current size: 20 products (`upper` 8, `bottom` 7, `overall` 5)

### 2) Embedding Pipeline
- `scripts/build_embeddings.py`
- Embedding model deployment: `AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT`
- Produces aligned local artifacts for retrieval

### 3) Retrieval Service
- `app/services/recommendation_service.py`
- Input: query + optional filters (`category`, `gender`, `season`, `occasion`)
- Similarity: cosine similarity with NumPy
- Validation: metadata/embedding alignment enforced

### 4) Coordinate Engine (`mode=outfit`)
- `app/services/scoring_rules.py`
- `app/services/coordinate_engine.py`
- Candidate pools:
  - upper
  - bottom
  - optional overall
- Scoring components:
  - query relevance
  - occasion compatibility
  - season compatibility
  - style coherence
  - formality balance
  - fit compatibility
  - color compatibility
  - diversity penalty
- Sparse fallback:
  - strong `overall` candidates can surface when upper/bottom combinations are weak

### 5) Orchestration Layer
- `app/services/intent_router.py`
- `app/services/orchestrator_service.py`
- `app/api/routes_orchestrate.py`

Intent routing:
- image + recommendation keyword -> hybrid
- image only -> style
- recommendation keyword only -> recommend
- else -> chat

Hybrid behavior:
1. style analysis
2. recommendation retrieval
3. deterministic summary compose

### 6) Event and Privacy Layer
- Event logger: one event = one blob
- Safe orchestration events:
  - `fs.chat.intent_routed`
  - `fs.chat.hybrid_started`
  - `fs.chat.hybrid_succeeded`
  - `fs.chat.hybrid_failed`
- Privacy policy:
  - no raw user text
  - no raw assistant text
  - no image URLs in event payloads

## API Layer Snapshot
- `POST /chat`
- `POST /chat/style`
- `POST /recommend`
- `POST /chat/orchestrate` (additive)

All user-facing JSON responses preserve UTF-8 charset headers.

## Known Constraint
- Recommendation quality remains data-density bounded with current small catalog.
- Main bottleneck is sparse lower-body coverage in some occasion slices.

## Next Expansion Candidates
1. Densify sparse slices (`bottom x office/formal/date`) before more scoring complexity.
2. Tune occasion/formality weights with fixed benchmark queries.
3. Add lightweight retrieval metrics for orchestrated recommend path (safe metadata only).
