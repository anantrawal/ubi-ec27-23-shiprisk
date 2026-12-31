"""
ShipRisk – RAG Service
Uses Ollama for embeddings, PostgreSQL for chunk storage.
Cosine similarity computed in Python for compatibility without pgvector.
Every answer includes source citations (AC-04).
Out-of-corpus questions receive a 'not found' response (AC-12).
"""

import json
import math
from typing import List

import httpx
import psycopg2
import psycopg2.extras

from core.config import settings
from models.schemas import ChatResponse, CitationOut


def _get_embedding(text: str) -> list:
    """Get embedding vector from Ollama."""
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/embeddings",
        json={"model": settings.OLLAMA_EMBED_MODEL, "prompt": text},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["embedding"]


def _cosine_similarity(a: list, b: list) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = math.sqrt(sum(x * x for x in a))
    mag_b = math.sqrt(sum(x * x for x in b))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def _db_conn():
    return psycopg2.connect(
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        dbname=settings.POSTGRES_DB,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
    )


def _retrieve(question: str, top_k: int = None, doc_name: str = None) -> List[dict]:
    """Best matching chunks. doc_name is a metadata filter: search one document only."""
    top_k = top_k or settings.TOP_K_RETRIEVAL
    query_embedding = _get_embedding(question)

    conn = _db_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("""
            SELECT id, doc_name, section, chunk_index, content, embedding
            FROM document_chunks
            WHERE %(doc)s::text IS NULL OR doc_name = %(doc)s
        """, {"doc": doc_name})
        rows = cur.fetchall()
    finally:
        cur.close()
        conn.close()

    if not rows:
        return []

    # Compute cosine similarity in Python
    scored = []
    for row in rows:
        try:
            emb = json.loads(row["embedding"]) if isinstance(row["embedding"], str) else row["embedding"]
            sim = _cosine_similarity(query_embedding, emb)
            scored.append({**dict(row), "similarity": sim})
        except Exception:
            continue

    scored.sort(key=lambda x: x["similarity"], reverse=True)
    return scored[:top_k]


def _call_ollama(prompt: str) -> str:
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/generate",
        json={
            "model": settings.OLLAMA_LLM_MODEL,
            "prompt": prompt,
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_predict": 350, "temperature": 0.2},
        },
        timeout=600,
    )
    response.raise_for_status()
    return response.json()["response"].strip()


NOT_FOUND_RESPONSE = (
    "I could not find relevant information in the available sources "
    "(mitigation playbook, carrier contracts, notification templates) "
    "to answer this question."
)

# Below this similarity the question is treated as outside the corpus. Set from the evaluation
# set: unanswerable questions scored at most 0.583, answerable ones at least 0.621.
SIMILARITY_THRESHOLD = 0.6
REFUSAL = "NOT_FOUND"      # what the model is told to reply when the sources lack the answer


def _best_match(chunks: List[dict]) -> str:
    if not chunks:
        return "no matching section"
    best = chunks[0]
    where = best["doc_name"] + (f" > {best['section']}" if best.get("section") else "")
    return f"best match {best['similarity']:.2f} (needs {SIMILARITY_THRESHOLD}): {where}"


def ask_rag(question: str, document: str = None) -> ChatResponse:
    """Answer from the documents, or decline. The trace lists each step taken."""
    trace = []

    def step(name: str, args: dict = None, result: str = "") -> None:
        trace.append({"step": len(trace) + 1, "tool_calls": [name], "args": args,
                      "results": [{"tool": name, "content": result}] if result else []})

    try:
        chunks = _retrieve(question, top_k=4, doc_name=document)
    except Exception as e:
        return ChatResponse(answer=f"RAG service error: {e}", citations=[])

    step("search_documents", {"document": document or "all", "top_k": 4}, _best_match(chunks))
    if not chunks or chunks[0]["similarity"] < SIMILARITY_THRESHOLD:
        step("decline", result="similarity too low; the language model was not called")
        return ChatResponse(answer=NOT_FOUND_RESPONSE, citations=[], trace=trace)

    context_parts = []
    citations = []
    for i, chunk in enumerate(chunks):
        context_parts.append(
            f"[Source {i+1}: {chunk['doc_name']}"
            + (f", {chunk['section']}" if chunk.get("section") else "")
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
Answer ONLY using the source documents below.
If the sources do not state the answer, reply with exactly {REFUSAL} and nothing else. Do not guess.
Always reference the source(s) you used.

Sources:
{context}

Question: {question}

Answer:"""

    try:
        answer = _call_ollama(prompt)
    except Exception as e:
        answer = f"[LLM unavailable: {e}] Based on retrieved sources: {context_parts[0][:300]}"

    if REFUSAL in answer[:40]:
        step("decline", result="the language model found no answer in the sources")
        return ChatResponse(answer=NOT_FOUND_RESPONSE, citations=[], trace=trace)
    step("answer_from_sources", result=f"{len(citations)} sources given to the language model")
    return ChatResponse(answer=answer, citations=citations, trace=trace)
