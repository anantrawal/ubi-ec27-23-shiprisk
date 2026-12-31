# ADR-003: Local Ollama with llama3.2:3b

**Date:** 2026-12-06, revised 2026-12-29
**Status:** Accepted

## Context
The application must run without a paid API key, on an 8 GB laptop.

## Decision
Ollama serves `llama3.2:3b` for text and `nomic-embed-text` (768 dimensions) for embeddings.
`OLLAMA_BASE_URL` selects the Ollama container (default) or a native install on the host.

## Alternatives considered
| Option | Why not |
|---|---|
| mistral 7B in Docker on macOS (first choice) | Measured 0.2 to 0.3 tokens per second. Docker on macOS has no GPU access. |
| Hosted API | Needs a key and sends data outside the machine. |

## Consequences
- llama3.2:3b on native Ollama measured 13.6 to 38.9 tokens per second on the development Mac.
- A 3B model sometimes embellishes. Recommendations are drafts, sources are added by code, and a Lead must approve.
- If Ollama is down, the agent returns 502 and saves nothing.
