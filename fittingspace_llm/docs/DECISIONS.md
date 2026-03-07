# Architectural Decisions

## 1) One Event = One Blob
- **Decision:** Store each event as a single JSON blob.
- **Reasoning:** Simple ingestion path, immutable audit trail, easy replay/debug.

## 2) No CosmosDB in PoC
- **Decision:** Use Azure Blob Storage only for event persistence.
- **Reasoning:** Lower cost and lower operational complexity for PoC scope.

## 3) East US Region
- **Decision:** Standardize PoC deployment in East US.
- **Reasoning:** Consistent infra configuration and easier environment alignment.

## 4) ASCII Blob Naming
- **Decision:** Keep blob paths ASCII-safe.
- **Reasoning:** Avoid cross-platform/tooling encoding edge cases.

## 5) Privacy by Design (No Raw Message Persistence)
- **Decision:** Never persist raw user message text or raw assistant reply text in logs/events/blobs.
- **Reasoning:** Reduce PII risk surface.
- **Implementation:** Store safe metadata only (lengths, language, latency, token counts, image count/types, score/confidence).

## 6) Azure OpenAI as Optional Provider
- **Decision:** Use Azure OpenAI (`gpt-4o` family deployments) as the real model path, with env-driven switching.
- **Reasoning:** Enables realistic behavior while keeping mock mode for demo stability.
- **Scope:**
  - `/chat`: text generation
  - `/chat/style`: multimodal style evaluation (SAS image URL references)

## 7) Env-Driven Provider Switching
- **Decision:** Select provider via `MODEL_PROVIDER` (`mock` or `azure_openai`).
- **Reasoning:** No code change required to switch runtime behavior.

## 8) Mock Fallback Policy
- **Decision:** Keep `FALLBACK_TO_MOCK=true` as default.
- **Reasoning:** Protect PoC/demo continuity for transient Azure issues.

## 9) Image Handling Scope
- **Decision:** Do not download or persist image binaries in this service.
- **Reasoning:** Keep PoC surface small and privacy-safe.
- **Implementation:** `/chat/style` forwards provided SAS URLs to model calls; event payloads store only image presence/count metadata.

## 10) UTF-8 JSON Response Policy
- **Decision:** Return API JSON with explicit UTF-8 charset (`application/json; charset=utf-8`).
- **Reasoning:** Prevent client-side mojibake in PowerShell and similar tools.

## 11) Retrieval-First Recommendation API
- **Decision:** Implement `POST /recommend` as retrieval-first output without LLM-generated explanation.
- **Reasoning:** Deterministic, cost-efficient behavior that is easy to evaluate.

## 12) Local Vector Assets for PoC
- **Decision:** Store vector index artifacts as local files (`metadata/metadata.json`, `data/embeddings.npy`, `data/embeddings_meta.json`).
- **Reasoning:** Minimal operational overhead and fast local iteration.

## 13) Server-Side SAS Generation for Product Images
- **Decision:** Keep product blobs private and generate read-only SAS URLs in API server.
- **Reasoning:** Avoid client-side signing and keep access time-bound.
- **Implementation:** account `3dt1stteam3`, read-only SAS, 30-minute expiry.

## 14) Outfit Mode as Coordinate-Set Ranking
- **Decision:** Upgrade `/recommend` `mode=outfit` from split lists to ranked coordinate sets.
- **Reasoning:** Independent top-k lists are insufficient for true coordination quality.

## 15) Deterministic Rule-Based Scoring (No LLM in Ranking Path)
- **Decision:** Keep coordinate scoring deterministic and inspectable with explicit rules.
- **Reasoning:** Stable demos/tests and debuggable behavior on small data.

## 16) Data Density-First Improvement Strategy
- **Decision:** Prioritize dataset densification over more scoring complexity.
- **Reasoning:** Quality ceiling is currently candidate coverage, not model sophistication.

## 17) Thin Intent Router (Additive Only)
- **Decision:** Add `POST /chat/orchestrate` as a thin rule-based router instead of introducing an agent framework.
- **Reasoning:** Keep scope controlled and preserve backward compatibility.
- **Implementation:** route to `chat|style|recommend|hybrid` by deterministic keyword/image rules.

## 18) Hybrid Flow = Style Then Recommend
- **Decision:** Hybrid path must execute `style -> recommend` only.
- **Reasoning:** Smallest viable orchestration that creates user value without autonomous planning.
- **Implementation:** internal service calls only (no localhost HTTP recursion).

## 19) Common Envelope for Orchestrated Responses
- **Decision:** `/chat/orchestrate` returns a common envelope (`trace_id`, `request_id`, `intent`, `latency_ms`, `data`).
- **Reasoning:** Unified client handling while preserving downstream payloads in `data`.

## 20) Safe Orchestration Events
- **Decision:** Emit orchestration events with safe metadata only.
- **Reasoning:** Preserve privacy constraints while improving observability.
- **Events:**
  - `fs.chat.intent_routed`
  - `fs.chat.hybrid_started`
  - `fs.chat.hybrid_succeeded`
  - `fs.chat.hybrid_failed`
