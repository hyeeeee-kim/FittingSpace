# Session Summary

## Project Overview
- FittingSpace PoC LLM service is running on FastAPI.
- Azure OpenAI integration exists for chat/style generation and query embeddings.
- Local vector retrieval and coordinate ranking are implemented.
- Thin orchestration endpoint (`POST /chat/orchestrate`) is implemented additively.

## Current Working Features
- `POST /chat`
  - mock + Azure OpenAI provider modes
- `POST /chat/style`
  - multimodal style evaluation (`user_outfit` required)
  - stable structured JSON response
- `POST /recommend`
  - retrieval-first recommendation
  - modes: `single`, `overall`, `outfit`
  - `outfit` returns ranked `coordinate_sets`
- `POST /chat/orchestrate`
  - deterministic intent routing: `chat|style|recommend|hybrid`
  - hybrid flow: `style -> recommend`
  - common envelope response:
    - `trace_id`, `request_id`, `intent`, `latency_ms`, `data`

## Orchestration Rules Snapshot
- image + recommendation keyword -> `hybrid`
- image only -> `style`
- recommendation keyword only -> `recommend`
- otherwise -> `chat`

Mode inference order:
1. explicit `mode`
2. `category == overall`
3. full-look keyword (`코디`, `룩`, `outfit`, `coordinate`, `매치`)
4. `single`

## Privacy and Safety
- Raw user text is not persisted in event blobs.
- Raw assistant text is not persisted in event blobs.
- Image URLs are not persisted in event blobs.
- Orchestration emits safe events only:
  - `fs.chat.intent_routed`
  - `fs.chat.hybrid_started`
  - `fs.chat.hybrid_succeeded`
  - `fs.chat.hybrid_failed`

## Architecture Snapshot
User
-> FastAPI
-> `/chat` or `/chat/style` or `/recommend` or `/chat/orchestrate`
-> Azure OpenAI + Local Vector Assets
-> Azure Blob Storage (events, SAS URL signing context)

## Current Recommendation Limitation
- Logic is deterministic and stable.
- Quality is still bounded by small catalog density (20 products).
- Bottom coverage is relatively thin for some outfit slices.

## Validation Snapshot
- Command: `python -m pytest -q`
- Result: **44 passed**
- Coverage includes:
  - chat/style flows
  - recommendation API and coordinate engine
  - intent router and orchestrate API
  - safe event payload/no-leak checks
  - text normalization and UI tests

## Immediate Next Actions
1. Expand sparse catalog slices first (`bottom x office/formal/date`).
2. Normalize metadata vocab (`style_tags`, `style_keywords`, `fit`, `color`, `match`).
3. Add benchmark query pack for deterministic quality tracking.
