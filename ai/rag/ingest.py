"""
ShipRisk – RAG Ingestion Script
Chunks the 3 knowledge documents and loads embeddings into PostgreSQL/pgvector.
Run once after the pipeline:
    docker compose exec backend python /app/ai/rag/ingest.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "backend"))

import psycopg2
import psycopg2.extras
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

load_dotenv()

DOCS_DIR = Path(__file__).parent / "docs"
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 512))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 64))


def _db_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", 5432)),
        dbname=os.getenv("POSTGRES_DB", "shiprisk"),
        user=os.getenv("POSTGRES_USER", "shiprisk_user"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def _chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split text into overlapping word-based chunks."""
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        end = start + chunk_size
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


def _parse_sections(text: str, doc_name: str) -> list[dict]:
    """Split a markdown document into sections by ## heading."""
    sections = []
    current_section = None
    current_lines = []

    for line in text.split("\n"):
        if line.startswith("## "):
            if current_section and current_lines:
                sections.append({
                    "section": current_section,
                    "content": "\n".join(current_lines).strip(),
                })
            current_section = line.lstrip("# ").strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_section and current_lines:
        sections.append({
            "section": current_section,
            "content": "\n".join(current_lines).strip(),
        })

    return sections


def ingest():
    print("[ingest] Loading embedding model...")
    model = SentenceTransformer("nomic-ai/nomic-embed-text-v1", trust_remote_code=True)

    docs = list(DOCS_DIR.glob("*.md"))
    if not docs:
        print(f"[ingest] No documents found in {DOCS_DIR}")
        return

    conn = _db_conn()
    cur = conn.cursor()

    # Clear existing chunks
    cur.execute("DELETE FROM document_chunks")
    print("[ingest] Cleared existing document_chunks")

    total_chunks = 0

    for doc_path in docs:
        doc_name = doc_path.stem
        text = doc_path.read_text(encoding="utf-8")
        print(f"[ingest] Processing {doc_name} ({len(text)} chars)...")

        sections = _parse_sections(text, doc_name)
        if not sections:
            # Treat whole document as one section
            sections = [{"section": None, "content": text}]

        chunk_index = 0
        for section in sections:
            chunks = _chunk_text(section["content"], CHUNK_SIZE, CHUNK_OVERLAP)
            for chunk_text in chunks:
                if not chunk_text.strip():
                    continue
                embedding = model.encode(chunk_text, normalize_embeddings=True).tolist()
                cur.execute("""
                    INSERT INTO document_chunks
                        (doc_name, section, chunk_index, content, embedding, metadata)
                    VALUES (%s, %s, %s, %s, %s::vector, %s)
                """, (
                    doc_name,
                    section.get("section"),
                    chunk_index,
                    chunk_text,
                    embedding,
                    psycopg2.extras.Json({"source_file": doc_path.name}),
                ))
                chunk_index += 1
                total_chunks += 1

        print(f"[ingest]   {doc_name}: {chunk_index} chunks")

    conn.commit()
    cur.close()
    conn.close()
    print(f"[ingest] Done. {total_chunks} total chunks loaded into pgvector.")


if __name__ == "__main__":
    ingest()
