# ADR-004: Embeddings as JSON, compared in Python

**Date:** 2026-12-07
**Status:** Accepted

## Context
The corpus is 17 chunks. The assignment allows pgvector or a documented alternative.

## Decision
Store each embedding as JSON text in `document_chunks` and compute cosine similarity in the RAG service.

## Alternatives considered
| Option | Why not now |
|---|---|
| pgvector column with an index | An index gives no benefit at 17 rows, and it ties the schema to one PostgreSQL image. |
| Separate vector database | One more service to run and back up. |

## Consequences
- Every question reads all chunks. This is fine for tens of chunks, not for thousands.
- The PostgreSQL image already ships pgvector, so moving to a `vector(768)` column is a small change.
