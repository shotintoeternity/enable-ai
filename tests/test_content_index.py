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
    ]

    fever = index["chunks"][2]
    assert fever["artifact_path"] == "content/example-public-domain-reader.md"
    assert fever["line_start"] == 9
    assert fever["line_end"] == 13
    assert fever["term_counts"]["fever"] == 2


def test_retrieval_response_returns_openable_citations():
    index = build_index(PACK, built_at="test")

    response = retrieval_response(index, "fever headache rash", limit=2)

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
