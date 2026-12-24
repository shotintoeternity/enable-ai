from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from villagewell_content import CONTENT_INDEX_SCHEMA, RETRIEVAL_RESPONSE_SCHEMA
from villagewell_content.index import ContentPackError, build_index
from villagewell_content.store import ContentIndex, ContentIndexError

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"


@pytest.fixture(scope="module")
def demo_index(tmp_path_factory):
    """The demo pack's index, built once.

    The index is build output and is not committed, for the same reason the packs themselves
    are not: it is derived from files the repository already has.
    """
    path = tmp_path_factory.mktemp("demo-index") / "index.sqlite3"
    build_index(PACK, path, built_at="2026-08-07T00:00:00+00:00")
    with ContentIndex(path, pack_root=PACK) as index:
        yield index


def _sections(index):
    return [
        row["section"]
        for row in index.connection.execute("SELECT section FROM chunk ORDER BY id").fetchall()
    ]


def test_build_index_chunks_markdown_sections_with_line_citations(demo_index):
    assert demo_index.meta["schema"] == CONTENT_INDEX_SCHEMA
    assert demo_index.pack["id"] == "demo-public-domain"
    assert _sections(demo_index) == [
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

    fever = demo_index.connection.execute(
        "SELECT c.*, d.artifact_path FROM chunk c JOIN document d ON d.id = c.document_id"
        " WHERE c.section = 'Fever Checklist'"
    ).fetchone()
    assert fever["artifact_path"] == "content/example-public-domain-reader.md"
    assert fever["line_start"] == 9
    assert fever["line_end"] == 13


def test_long_sections_are_split_into_overlapping_line_windows(demo_index):
    rows = demo_index.connection.execute(
        "SELECT line_start, line_end FROM chunk WHERE section = 'Long Clinic Queue Notes'"
        " ORDER BY id"
    ).fetchall()

    assert len(rows) == 2
    assert (rows[0]["line_start"], rows[0]["line_end"]) == (17, 27)
    assert (rows[1]["line_start"], rows[1]["line_end"]) == (26, 33)
    assert rows[1]["line_start"] <= rows[0]["line_end"]


def test_stopwords_are_ignored_when_indexing_and_searching(demo_index):
    assert demo_index.retrieval_response("the and should whether how what", limit=3)["hits"] == []


def test_retrieval_response_returns_openable_citations(demo_index):
    response = demo_index.retrieval_response("headache rash", limit=2)

    assert response["schema"] == RETRIEVAL_RESPONSE_SCHEMA
    assert response["pack"] == {"id": "demo-public-domain", "version": "0.1.0"}
    assert len(response["hits"]) == 1
    hit = response["hits"][0]
    assert hit["citation"] == {
        "id": "C1",
        "content_id": "example-public-domain-reader",
        "title": "Example Public Domain Reader",
        "section": "Fever Checklist",
        "path": "content/example-public-domain-reader.md",
        "line_start": 9,
        "line_end": 13,
        "open": "content/example-public-domain-reader.md#L9-L13",
    }
    assert "danger sign" in hit["text"]


def test_retrieval_searches_the_second_fixture(demo_index):
    response = demo_index.retrieval_response(
        "clinic queue routine registration private names", limit=2
    )

    assert [hit["chunk_id"] for hit in response["hits"]] == [
        "community-health-notes:1:4",
        "community-health-notes:1:5",
    ]
    assert response["hits"][0]["citation"]["open"] == "content/community-health-notes.md#L17-L27"


def test_the_passage_is_read_back_from_the_lines_the_citation_names(demo_index):
    """The citation and the passage are one fact rather than two copies that can disagree."""
    hit = demo_index.retrieval_response("headache rash", limit=1)["hits"][0]
    citation = hit["citation"]

    lines = (PACK / citation["path"]).read_text(encoding="utf-8").splitlines()
    span = lines[citation["line_start"] - 1 : citation["line_end"]]

    assert hit["text"] == "\n".join(line.rstrip() for line in span).strip()


def test_the_index_does_not_store_a_second_copy_of_the_corpus(demo_index):
    """The invariant that keeps an index smaller than the library it indexes.

    The first index stored each chunk's text beside its term counts, which made it 5.6 times
    the size of the corpus and meant a hub had to hold the whole library in memory to search
    it. The FTS5 table here is contentless: it keeps the term index and none of the text.
    """
    corpus = (PACK / "content/example-public-domain-reader.md").read_text(encoding="utf-8")
    distinctive = "danger sign"
    assert distinctive in corpus

    raw = Path(demo_index.path).read_bytes()

    assert distinctive.encode("utf-8") not in raw


def test_searching_reads_only_the_artifacts_it_cites(demo_index, monkeypatch):
    """A query must not cost a read of every book on the hub."""
    demo_index._lines.clear()
    reads = []
    original = demo_index._artifact_lines

    def counting(artifact_path):
        reads.append(artifact_path)
        return original(artifact_path)

    monkeypatch.setattr(demo_index, "_artifact_lines", counting)
    response = demo_index.retrieval_response("headache rash", limit=1)

    assert len(response["hits"]) == 1
    assert reads == ["content/example-public-domain-reader.md"]


def test_an_index_from_an_older_build_is_refused_rather_than_misread(tmp_path):
    path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(str(path))
    connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("INSERT INTO meta VALUES ('schema', 'enable-ai/content-index/1')")
    connection.commit()
    connection.close()

    with pytest.raises(ContentIndexError, match="content-index/1"):
        ContentIndex(path)


def test_building_the_same_pack_twice_gives_the_same_rows(tmp_path):
    first = tmp_path / "first.sqlite3"
    second = tmp_path / "second.sqlite3"
    build_index(PACK, first, built_at="2026-08-07T00:00:00+00:00")
    build_index(PACK, second, built_at="2026-08-07T00:00:00+00:00")

    def rows(path):
        with ContentIndex(path, pack_root=PACK) as index:
            return [
                tuple(row)
                for row in index.connection.execute(
                    "SELECT chunk_key, section, line_start, line_end FROM chunk ORDER BY id"
                ).fetchall()
            ]

    assert rows(first) == rows(second)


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
        build_index(pack, tmp_path / "index.sqlite3")
