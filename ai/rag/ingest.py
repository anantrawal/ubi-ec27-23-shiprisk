"""
ShipRisk – RAG Ingestion Script
Uses Ollama for embeddings (nomic-embed-text already pulled).
Stores embeddings as JSON text in PostgreSQL.
"""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "backend"))

import httpx
import psycopg2
from dotenv import load_dotenv
load_dotenv()

DOCS_DIR = Path(__file__).parent / "docs"
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 400))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 50))
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")


def _db_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        port=int(os.getenv("POSTGRES_PORT", 5432)),
        dbname=os.getenv("POSTGRES_DB", "shiprisk"),
        user=os.getenv("POSTGRES_USER", "shiprisk_user"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def _get_embedding(text: str) -> list:
    r = httpx.post(
        f"{OLLAMA_BASE_URL}/api/embeddings",
        json={"model": OLLAMA_EMBED_MODEL, "prompt": text},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["embedding"]


def _ensure_table(cur):
    """Create document_chunks table without pgvector if it doesn't exist."""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS document_chunks (
            id          SERIAL PRIMARY KEY,
            doc_name    VARCHAR(255) NOT NULL,
            section     VARCHAR(255),
            chunk_index INTEGER NOT NULL,
            content     TEXT NOT NULL,
            embedding   TEXT,
            metadata    TEXT,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc ON document_chunks(doc_name)")


def _chunk_text(text: str) -> list:
    words = text.split()
    chunks, start = [], 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + CHUNK_SIZE]))
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return [c for c in chunks if c.strip()]


def _parse_sections(text: str) -> list:
    sections, current_section, current_lines = [], None, []
    for line in text.split("\n"):
        if line.startswith("## ") or line.startswith("### "):
            if current_section and current_lines:
                sections.append({"section": current_section, "content": "\n".join(current_lines).strip()})
            current_section = line.lstrip("# ").strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_section and current_lines:
        sections.append({"section": current_section, "content": "\n".join(current_lines).strip()})
    return sections or [{"section": None, "content": text}]


def ingest():
    print(f"[ingest] Using Ollama: {OLLAMA_EMBED_MODEL} at {OLLAMA_BASE_URL}")
    docs = list(DOCS_DIR.glob("*.md"))
    if not docs:
        print(f"[ingest] No .md files in {DOCS_DIR}")
        return

    conn = _db_conn()
    cur = conn.cursor()
    _ensure_table(cur)
    cur.execute("DELETE FROM document_chunks")
    print("[ingest] Cleared existing chunks")

    total = 0
    for doc_path in docs:
        doc_name = doc_path.stem
        text = doc_path.read_text(encoding="utf-8")
        print(f"[ingest] Processing {doc_name}...")
        sections = _parse_sections(text)
        chunk_index = 0
        for section in sections:
            for chunk in _chunk_text(section["content"]):
                embedding = _get_embedding(chunk)
                cur.execute(
                    "INSERT INTO document_chunks (doc_name, section, chunk_index, content, embedding, metadata) VALUES (%s,%s,%s,%s,%s,%s)",
                    (doc_name, section.get("section"), chunk_index, chunk,
                     json.dumps(embedding), json.dumps({"source": doc_path.name}))
                )
                chunk_index += 1
                total += 1
        print(f"[ingest]   {doc_name}: {chunk_index} chunks")

    conn.commit()
    cur.close()
    conn.close()
    print(f"[ingest] Done. {total} chunks stored.")


if __name__ == "__main__":
    ingest()
