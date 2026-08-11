from __future__ import annotations

import json
from pathlib import Path

import pytest

from enable_ai_content import CONTENT_INDEX_SCHEMA, RETRIEVAL_RESPONSE_SCHEMA
from enable_ai_content.index import ContentPackError, build_index, retrieval_response, write_json

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"


def test_build_index_chunks_markdown_sections_with_line_citations():
    index = build_index(PACK, built_at="test")

    assert index["schema"] == CONTENT_INDEX_SCHEMA
    assert index["pack"]["id"] == "demo-public-domain"
    assert [chunk["section"] for chunk in index["chunks"]] == [
        "Example Public Domain Reader",
        "Clean Water",
        "Fever Checklist",
        "Garden Notes",
        "Community Health Notes",
        "Oral Rehydration",
        "Mosquito Control",
        "Long Clinic Queue Notes",
        "Long Clinic Queue Notes",
    ]

    fever = index["chunks"][2]
    assert fever["artifact_path"] == "content/example-public-domain-reader.md"
    assert fever["line_start"] == 9
    assert fever["line_end"] == 13
    assert fever["term_counts"]["fever"] == 2
    assert "whether" not in fever["term_counts"]


def test_long_sections_are_split_into_overlapping_line_windows():
    index = build_index(PACK, built_at="test")
    queue_chunks = [
        chunk for chunk in index["chunks"] if chunk["section"] == "Long Clinic Queue Notes"
    ]

    assert len(queue_chunks) == 2
    assert queue_chunks[0]["line_start"] == 17
    assert queue_chunks[0]["line_end"] == 27
    assert queue_chunks[0]["chunk"]["section_window"] == 1
    assert queue_chunks[1]["line_start"] == 26
    assert queue_chunks[1]["line_end"] == 33
    assert queue_chunks[1]["chunk"]["section_window"] == 2
    assert queue_chunks[1]["line_start"] <= queue_chunks[0]["line_end"]


def test_stopwords_are_ignored_when_indexing_and_searching():
    index = build_index(PACK, built_at="test")

    assert retrieval_response(index, "the and should whether how what", limit=3)["hits"] == []


def test_retrieval_response_returns_openable_citations():
    index = build_index(PACK, built_at="test")

    response = retrieval_response(index, "headache rash", limit=2)

    assert response["schema"] == RETRIEVAL_RESPONSE_SCHEMA
    assert response["pack"] == {"id": "demo-public-domain", "version": "0.1.0"}
    assert len(response["hits"]) == 1
    hit = response["hits"][0]
    assert hit["citation"] == {
        "id": "C1",
        "title": "Example Public Domain Reader",
        "section": "Fever Checklist",
        "path": "content/example-public-domain-reader.md",
        "line_start": 9,
        "line_end": 13,
        "open": "content/example-public-domain-reader.md#L9-L13",
    }
    assert "danger sign" in hit["text"]


def test_retrieval_searches_the_second_fixture():
    index = build_index(PACK, built_at="test")

    response = retrieval_response(
        index, "clinic queue routine registration private names", limit=2
    )

    assert [hit["chunk_id"] for hit in response["hits"]] == [
        "community-health-notes:1:4",
        "community-health-notes:1:5",
    ]
    assert response["hits"][0]["citation"] == {
        "id": "C1",
        "title": "Community Health Notes",
        "section": "Long Clinic Queue Notes",
        "path": "content/community-health-notes.md",
        "line_start": 17,
        "line_end": 27,
        "open": "content/community-health-notes.md#L17-L27",
    }


def test_committed_demo_index_matches_builder_output(tmp_path):
    expected = json.loads((PACK / "index.json").read_text(encoding="utf-8"))
    output = tmp_path / "index.json"

    write_json(build_index(PACK, built_at="2026-08-07T00:00:00+00:00"), output)

    assert json.loads(output.read_text(encoding="utf-8")) == expected


def test_index_rejects_manifest_hash_mismatch(tmp_path):
    pack = tmp_path / "pack"
    content_dir = pack / "content"
    content_dir.mkdir(parents=True)
    (content_dir / "reader.md").write_text("# Reader\n\nchanged\n", encoding="utf-8")
    manifest = {
        "schema": "enable-ai/content-pack-manifest/1",
        "pack": {
            "id": "bad",
            "name": "Bad",
            "version": "0.1.0",
            "description": "bad",
            "languages": ["en"],
            "jurisdictions": ["GLOBAL"],
            "created_at": "2026-08-07",
        },
        "contents": [
            {
                "id": "reader",
                "title": "Reader",
                "kind": "ebook",
                "languages": ["en"],
                "upstream": {
                    "name": "fixture",
                    "source_url": "https://example.org/reader.md",
                    "retrieved_at": "2026-08-07",
                },
                "licence": {
                    "expression": "Public-Domain",
                    "name": "Public domain",
                    "url": "https://example.org/licence",
                    "checked_at": "2026-08-07",
                    "redistributable": True,
                    "field_of_use_restriction": False,
                    "requires_account_or_clickthrough": False,
                    "default_image_allowed": True,
                },
                "artifacts": [
                    {
                        "path": "content/reader.md",
                        "media_type": "text/markdown",
                        "size_bytes": 18,
                        "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
                    }
                ],
            }
        ],
    }
    (pack / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ContentPackError, match="sha256 mismatch"):
        build_index(pack)


def test_term_weights_are_computed_once_per_term_not_once_per_chunk(monkeypatch):
    """The scoring loop must not recompute a term's index-wide weight for every chunk.

    Each `_idf` call walks the whole index. Called from inside the per-chunk loop the search
    is quadratic in chunk count, which is invisible on a two-file fixture and took 67 seconds
    on the first real Project Gutenberg pack. The scores are the same either way, so only the
    call count can catch a regression.
    """
    from enable_ai_content import index as index_module

    built = build_index(PACK, built_at="2026-08-07T00:00:00+00:00")
    assert len(built["chunks"]) > 3

    calls = []
    real_idf = index_module._idf

    def counting_idf(index, term):
        calls.append(term)
        return real_idf(index, term)

    monkeypatch.setattr(index_module, "_idf", counting_idf)
    index_module.search(built, "fever headache rash")

    assert sorted(calls) == ["fever", "headache", "rash"]
