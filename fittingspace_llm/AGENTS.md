# AGENTS.md

## Repository Rules for Codex

1. Never store raw user messages in logs, events, or persisted blobs.
2. Blob names must be ASCII-safe.
3. All runtime configuration must be provided via environment variables.
4. Keep all implementation decisions within PoC scope; avoid production-scale expansion unless explicitly requested.
