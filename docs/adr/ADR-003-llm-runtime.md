# ADR-003: LLM Runtime – Local Ollama over Hosted APIs

**Date:** 2026-12-06
**Status:** Accepted

## Context
The assignment requires the application to work without any paid API key.
We need an LLM for the RAG chatbot and the Mitigation Agent, and an embedding model
for pgvector retrieval.

## Decision
We use **Ollama** as the local LLM and embedding runtime, with:
- `mistral` (7B) as the default instruct model
- `nomic-embed-text` as the embedding model (768 dimensions)

## Alternatives Considered
| Option | Pros | Cons |
|---|---|---|
| Ollama (local) | Free, no data leaves the machine, works offline | Requires >4 GB RAM; slower on CPU |
| OpenAI API | Fast, high quality | Paid; forbidden by cost-safety rules |
| Groq free tier | Fast inference, free tier exists | Rate-limited; requires internet; API key |
| HuggingFace Inference | Free models | Slower; reliability varies |

## Rationale
- Reviewers can run the full stack with docker compose up without any API key
- nomic-embed-text produces 768-dim embeddings matching the pgvector index
- Mistral 7B handles RAG Q&A and tool-calling adequately on 8 GB RAM
- Hosted APIs are supported as an optional override via environment variables

## Consequences
- Ollama model download (~4–5 GB) is excluded from the 30-minute setup SLA (per AC-07)
- A model pull script is included in the README for first-time setup
- Applications must handle Ollama being unavailable gracefully (503 response)
