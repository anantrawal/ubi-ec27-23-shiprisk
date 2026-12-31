"""
ShipRisk - RAG evaluation (AC-04 citations, AC-12 unanswerable questions).

Run inside the backend container:
    docker compose exec -T backend python /app/ai/rag/eval_rag.py
    docker compose exec -T backend python /app/ai/rag/eval_rag.py --retrieval-only   # fast, no LLM
    docker compose exec -T backend python /app/ai/rag/eval_rag.py --holdout          # 10 questions not used for tuning

Writes ai/rag/eval_results.json (the folder is mounted, so it appears in the repo).
"""

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, "/app")                          # backend code inside the container
sys.path.insert(0, str(HERE.parents[1] / "backend"))  # or straight from the repo

from services.rag_service import NOT_FOUND_RESPONSE, SIMILARITY_THRESHOLD, _retrieve, ask_rag  # noqa: E402

DECLINE_MARKERS = (
    "could not find", "not found", "no information", "not mention", "not contain",
    "not provided", "not specified", "not available", "cannot answer", "can't answer",
    "unable to", "does not say", "do not say", "not covered", "no relevant",
)


def declined(answer: str) -> bool:
    a = (answer or "").lower()
    return answer.strip() == NOT_FOUND_RESPONSE or any(m in a for m in DECLINE_MARKERS)


def main():
    retrieval_only = "--retrieval-only" in sys.argv
    holdout = "--holdout" in sys.argv
    questions = json.loads((HERE / ("eval_set_holdout.json" if holdout else "eval_set.json")).read_text())
    rows = []
    print(f"similarity threshold = {SIMILARITY_THRESHOLD} | mode = {'retrieval only' if retrieval_only else 'full'}\n")

    for q in questions:
        top = _retrieve(q["question"], top_k=4)
        sim = top[0]["similarity"] if top else 0.0
        if retrieval_only:
            answer, cited_docs, secs = "", sorted({c["doc_name"] for c in top}), 0.0
        else:
            t0 = time.time()
            res = ask_rag(q["question"])
            secs = time.time() - t0
            answer, cited_docs = res.answer, sorted({c.doc_name for c in res.citations})

        row = {"id": q["id"], "question": q["question"], "unanswerable": q["unanswerable"],
               "top_similarity": round(sim, 3), "cited_docs": cited_docs,
               "seconds": round(secs, 1), "answer": answer}
        if q["unanswerable"]:
            row["declined"] = declined(answer) if not retrieval_only else sim < SIMILARITY_THRESHOLD
            row["pass"] = row["declined"]
        else:
            row["retrieval_hit"] = q["source"] in {c["doc_name"] for c in top}   # independent of the model
            row["wrongly_declined"] = not retrieval_only and declined(answer)
            row["has_citation"] = len(cited_docs) > 0
            row["keyword_hit"] = any(k.lower() in answer.lower() for k in q["expected_contains"]) if not retrieval_only else None
            row["pass"] = row["retrieval_hit"] and row["has_citation"] and (retrieval_only or row["keyword_hit"])
        rows.append(row)
        flag = "PASS" if row["pass"] else "FAIL"
        kind = "unanswerable" if q["unanswerable"] else "answerable  "
        print(f'{flag}  {q["id"]} {kind} sim={sim:.3f}  {q["question"][:62]}')
        if not row["pass"]:
            print(f"      answer: {answer[:200]!r}")

    ans = [r for r in rows if not r["unanswerable"]]
    una = [r for r in rows if r["unanswerable"]]
    summary = {
        "questions": len(rows), "answerable": len(ans), "unanswerable": len(una),
        "retrieval_hit_rate": round(sum(r["retrieval_hit"] for r in ans) / len(ans), 3),
        "answers_given": sum(not r["wrongly_declined"] for r in ans),
        "answers_given_with_citation": sum(r["has_citation"] and not r["wrongly_declined"] for r in ans),
        "answer_keyword_rate": None if retrieval_only else round(sum(bool(r["keyword_hit"]) for r in ans) / len(ans), 3),
        "unanswerable_declined_rate": round(sum(r["declined"] for r in una) / len(una), 3),
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "mode": "retrieval-only" if retrieval_only else "full",
    }
    print("\nSUMMARY")
    print(json.dumps(summary, indent=2))
    sims_a = sorted(r["top_similarity"] for r in ans)
    sims_u = sorted(r["top_similarity"] for r in una)
    print(f"\nanswerable   top similarity: min {sims_a[0]}  max {sims_a[-1]}")
    print(f"unanswerable top similarity: min {sims_u[0]}  max {sims_u[-1]}   (threshold must sit between these)")
    out = HERE / ("eval_results" + ("_holdout" if holdout else "") + ("_retrieval" if retrieval_only else "") + ".json")
    out.write_text(json.dumps({"summary": summary, "results": rows}, indent=2))
    print(f"\nsaved {out.name}")


if __name__ == "__main__":
    main()
