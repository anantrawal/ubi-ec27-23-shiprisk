"""
ShipRisk – RAG Service
Embeds the question, retrieves top-k chunks from PostgreSQL/pgvector,
builds a cited prompt, and calls Ollama for a grounded answer.
Every answer includes source citations (AC-04).
Out-of-corpus questions receive a 'not found' response (AC-12).
"""

import os
from typing import List

import psycopg2
import psycopg2.extras
from sentence_transformers import SentenceTransformer

from core.config import settings
from models.schemas import ChatResponse, CitationOut

# Load embedding model once at startup
_embed_model = None


def _get_embed_model() -> SentenceTransformer:
    global _embed_model
    if _embed_model is None:
        _embed_model = SentenceTransformer("nomic-ai/nomic-embed-text-v1", trust_remote_code=True)
    return _embed_model


def _db_conn():
    return psycopg2.connect(
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        dbname=settings.POSTGRES_DB,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
    )


def _retrieve(question: str, top_k: int = None) -> List[dict]:
    top_k = top_k or settings.TOP_K_RETRIEVAL
    model = _get_embed_model()
    embedding = model.encode(question, normalize_embeddings=True).tolist()

    conn = _db_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("""
            SELECT id, doc_name, section, chunk_index, content,
                   1 - (embedding <=> %s::vector) AS similarity
            FROM document_chunks
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """, (embedding, embedding, top_k))
        rows = cur.fetchall()
        return [dict(r) for r in rows]
    finally:
        cur.close()
        conn.close()


def _call_ollama(prompt: str) -> str:
    import httpx
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/generate",
        json={"model": settings.OLLAMA_LLM_MODEL, "prompt": prompt, "stream": False},
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["response"].strip()


NOT_FOUND_RESPONSE = (
    "I could not find relevant information in the available sources "
    "(mitigation playbook, carrier contracts, notification templates) "
    "to answer this question."
)

SIMILARITY_THRESHOLD = 0.3  # below this → treat as unanswerable (AC-12)


def ask_rag(question: str) -> ChatResponse:
    chunks = _retrieve(question)

    # If top result is below threshold → unanswerable (AC-12)
    if not chunks or chunks[0]["similarity"] < SIMILARITY_THRESHOLD:
        return ChatResponse(answer=NOT_FOUND_RESPONSE, citations=[])

    # Build context block
    context_parts = []
    citations = []
    for i, chunk in enumerate(chunks):
        context_parts.append(
            f"[Source {i+1}: {chunk['doc_name']}"
            + (f", {chunk['section']}" if chunk["section"] else "")
            + f"]\n{chunk['content']}"
        )
        citations.append(CitationOut(
            doc_name=chunk["doc_name"],
            section=chunk.get("section"),
            chunk_index=chunk["chunk_index"],
            content_snippet=chunk["content"][:200],
        ))

    context = "\n\n".join(context_parts)

    prompt = f"""You are a logistics control tower assistant for ShipRisk.
Answer ONLY using the provided source documents. If the answer is not in the sources, say so clearly.
Always reference the source(s) you used.

Sources:
{context}

Question: {question}

Answer:"""

    try:
        answer = _call_ollama(prompt)
    except Exception as e:
        answer = f"[LLM unavailable: {e}] Based on retrieved sources: {context_parts[0][:300]}"

    return ChatResponse(answer=answer, citations=citations)
