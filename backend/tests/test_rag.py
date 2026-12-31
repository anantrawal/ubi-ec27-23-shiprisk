"""Unit tests for the RAG service (no database or language model needed)."""

import pytest

from services import rag_service as rag


@pytest.fixture
def ask(monkeypatch):
    """Ask a question with a fixed similarity and a fixed model reply."""
    def _ask(similarity, reply=None):
        def model(prompt):
            assert reply is not None, "the model must not be called"
            return reply
        chunk = {"doc_name": "mitigation_playbook", "section": "1. Port Congestion",
                 "chunk_index": 0, "content": "Re-route via an alternate port.", "similarity": similarity}
        monkeypatch.setattr(rag, "_retrieve", lambda question, top_k=None, doc_name=None: [chunk])
        monkeypatch.setattr(rag, "_call_ollama", model)
        return rag.ask_rag("any question")
    return _ask


def test_supported_question_is_answered_with_a_citation(ask):
    result = ask(0.75, "Re-route via an alternate port.")
    assert result.answer == "Re-route via an alternate port."
    assert result.citations[0].section == "1. Port Congestion"


def test_question_outside_the_corpus_is_declined_without_the_model(ask):
    result = ask(0.5)
    assert result.answer == rag.NOT_FOUND_RESPONSE
    assert result.citations == []


def test_model_refusal_becomes_the_standard_answer(ask):
    result = ask(0.75, "NOT_FOUND")
    assert result.answer == rag.NOT_FOUND_RESPONSE
    assert result.citations == []


def test_trace_shows_the_search_and_the_answer(ask):
    result = ask(0.75, "Re-route via an alternate port.")
    assert [s["tool_calls"][0] for s in result.trace] == ["search_documents", "answer_from_sources"]


def test_document_filter_reaches_the_search(monkeypatch):
    seen = {}

    def fake_retrieve(question, top_k=None, doc_name=None):
        seen["doc_name"] = doc_name
        return []
    monkeypatch.setattr(rag, "_retrieve", fake_retrieve)
    result = rag.ask_rag("any question", "carrier_contracts")
    assert seen["doc_name"] == "carrier_contracts"
    assert result.answer == rag.NOT_FOUND_RESPONSE


def test_cosine_similarity():
    assert rag._cosine_similarity([1, 0], [2, 0]) == pytest.approx(1)
    assert rag._cosine_similarity([1, 0], [0, 1]) == 0
    assert rag._cosine_similarity([0, 0], [1, 1]) == 0
