# Codex Prompt Documentation

## Purpose
This file records key prompt directives used to evolve the current PoC service.

## Prompt A: System Generation

```text
Build a PoC logging pipeline for FittingSpace with FastAPI and Azure Blob Storage.

Requirements:
- Provide POST /chat endpoint with mock AI response.
- Automatically emit structured events for chat/AI flow.
- Persist events to Azure Blob Storage.
- Store one event per blob with deterministic naming.
- Do not store raw user message text (PII protection).
- Keep configuration environment-variable driven.
- Include health and simple metrics endpoints.
- Keep implementation in PoC scope with clear, testable structure.
```

## Prompt B: UI Console Generation

```text
Create a lightweight built-in web UI for the PoC service.

Requirements:
- Serve UI from FastAPI at /ui (and optionally /).
- Allow sending POST /chat requests with message, optional user/session, and optional API key.
- Show live chat response payload.
- Add action to fetch and display /metrics/basic.
- Keep styling readable for demos.
- Include privacy note that raw user text is not persisted in event storage.
```

## Prompt C: Azure OpenAI Extension

```text
Extend the existing PoC /chat endpoint to support optional Azure OpenAI (text-only) while keeping mock as default.

Requirements:
- Add env-driven provider switch (MODEL_PROVIDER=mock|azure_openai).
- Add Azure env vars for endpoint, key, api version, deployment, timeout.
- Keep /chat response schema unchanged.
- Preserve PII policy: do not store or log raw user message/reply text.
- Make Korean user messages default to Korean responses unless another language is explicitly requested.
- Keep same 5 events for successful /chat requests.
- Add provider metadata to generation events.
- Support fallback behavior with FALLBACK_TO_MOCK.
```

## Prompt D: Multimodal Style Endpoint

```text
Add POST /chat/style for PoC style evaluation.

Requirements:
- Accept message + up to 3 image URLs (user_outfit required).
- Support mock mode and Azure OpenAI multimodal mode.
- Return stable structured JSON fields for UI rendering.
- Emit style flow events including fs.fit.style_scored.
- Keep privacy policy: no raw user/reply text or image URLs in event blobs.
- Keep one event = one blob and ASCII-safe blob naming.
```

## Prompt E: Mojibake and UTF-8 Hardening

```text
Fix mojibake in /chat and /chat/style outputs.

Requirements:
- Normalize user-facing strings before response return.
- Keep event logging payloads metadata-only.
- Return JSON responses with explicit UTF-8 charset.
- Add regression tests for normalization and content-type headers.
```

## Prompt F: Retrieval Recommendation API

```text
Add POST /recommend for retrieval-first product recommendation.

Requirements:
- Input: query, mode(single|overall|outfit), top_k, optional filters.
- Use local vector assets.
- Validate metadata/embedding alignment.
- Use Azure OpenAI embeddings for query vectorization.
- Compute cosine similarity with NumPy only.
- Generate read-only image SAS URLs server-side.
- Return structured JSON (no LLM explanation text in this step).
```

## Prompt G: Thin Intent Router + Minimal Hybrid Orchestration

```text
Add POST /chat/orchestrate additively without redesigning existing endpoints.

Requirements:
- Deterministic intent routing: chat | style | recommend | hybrid.
- Rule-based routing only (no LLM router).
- Hybrid must run style -> recommend and return combined response.
- Reuse service-layer logic directly (no internal localhost HTTP calls).
- Keep /chat, /chat/style, /recommend contracts unchanged.
- Emit safe orchestration events.
- Never persist raw message/reply/image URL in event blobs.
- Add focused unit/API/safety tests.
```

## Current Prompt Outcome Snapshot
- Implemented endpoints:
  - `POST /chat`
  - `POST /chat/style`
  - `POST /recommend`
  - `POST /chat/orchestrate`
- Retrieval-first recommendation with coordinate-set ranking is active.
- Thin deterministic orchestration is active.
