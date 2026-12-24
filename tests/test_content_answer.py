from __future__ import annotations

from pathlib import Path

from villagewell_content import GROUNDED_ANSWER_SCHEMA
from villagewell_content.answer import NO_SOURCE_FOUND_MESSAGE, grounded_answer, request_body
from villagewell_content.index import build_index, retrieval_response
from villagewell_content.store import ContentIndex

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    path = tmp_path_factory.mktemp("answer-index") / "index.sqlite3"
    build_index(PACK, path, built_at="2026-08-07T00:00:00+00:00")
    return ContentIndex(path, pack_root=PACK)


def test_quick_answer_request_includes_sources_and_disables_thinking(index):
    retrieval = retrieval_response(index, "fever headache rash", limit=1)

    body = request_body("What should I ask?", retrieval, "qwen3-4b-quick", mode="quick")

    assert body["model"] == "qwen3-4b-quick"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["max_tokens"] == 512
    assert "Cite every factual claim" in body["messages"][0]["content"]
    assert (
        "[C1] Example Public Domain Reader - Fever Checklist"
        in body["messages"][1]["content"]
    )
    assert "Fever Checklist" in body["messages"][1]["content"]


def test_think_answer_request_leaves_qwen_thinking_enabled(index):
    retrieval = retrieval_response(index, "fever headache rash", limit=1)

    body = request_body("What should I ask?", retrieval, "qwen3-4b-think", mode="think")

    assert "chat_template_kwargs" not in body
    assert body["max_tokens"] == 1024


def test_grounded_answer_dry_run_returns_request_and_citations(index):

    answer = grounded_answer(index, "fever headache rash", "qwen3-4b-quick", limit=1)

    assert answer["schema"] == GROUNDED_ANSWER_SCHEMA
    assert answer["status"] == "ready"
    assert answer["answer"] is None
    assert answer["model_response"] is None
    assert answer["citations"] == [
        {
            "id": "C1",
            "content_id": "example-public-domain-reader",
            "title": "Example Public Domain Reader",
            "section": "Fever Checklist",
            "path": "content/example-public-domain-reader.md",
            "line_start": 9,
            "line_end": 13,
            "open": "content/example-public-domain-reader.md#L9-L13",
        }
    ]


def test_grounded_answer_can_call_openai_compatible_endpoint(index, monkeypatch):

    def fake_call(endpoint, body):
        assert endpoint == "http://127.0.0.1:8081"
        assert body["model"] == "qwen3-4b-quick"
        return {
            "choices": [
                {
                    "message": {
                        "content": "Ask how many days the fever has lasted and check rash [C1]."
                    }
                }
            ]
        }, 1.25

    monkeypatch.setattr("villagewell_content.answer.call_endpoint", fake_call)

    answer = grounded_answer(
        index,
        "fever headache rash",
        "qwen3-4b-quick",
        limit=1,
        endpoint="http://127.0.0.1:8081",
    )

    assert answer["answer"] == "Ask how many days the fever has lasted and check rash [C1]."
    assert answer["wall_seconds"] == 1.25


def test_grounded_answer_refuses_generation_without_sources(index, monkeypatch):

    def fail_call(endpoint, body):
        raise AssertionError("endpoint should not be called without retrieved sources")

    monkeypatch.setattr("villagewell_content.answer.call_endpoint", fail_call)

    answer = grounded_answer(
        index,
        "satellite uplink maintenance",
        "qwen3-4b-quick",
        endpoint="http://127.0.0.1:8081",
    )

    assert answer["status"] == "no_source_found"
    assert answer["retrieval"]["hits"] == []
    assert answer["citations"] == []
    assert answer["request"] is None
    assert answer["answer"] == NO_SOURCE_FOUND_MESSAGE
    assert answer["model_response"] is None
    assert answer["wall_seconds"] is None
