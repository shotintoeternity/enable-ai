from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEFINITION = ROOT / "content-packs/gutenberg-starter.json"
SCHEMA = ROOT / "schemas/content-pack-manifest.schema.json"
SPEC = importlib.util.spec_from_file_location(
    "build_gutenberg_content_pack", ROOT / "scripts/build_gutenberg_content_pack.py"
)
builder = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(builder)


HEADER = """The Project Gutenberg eBook of A Small Book

This eBook is for the use of anyone anywhere in the United States and
most other parts of the world at no cost and with almost no restrictions
whatsoever.

Title: A Small Book

Author: A. Writer

Release date: June 27, 2008 [eBook #999]

Language: English

*** START OF THE PROJECT GUTENBERG EBOOK A SMALL BOOK ***
"""

FOOTER = """
*** END OF THE PROJECT GUTENBERG EBOOK A SMALL BOOK ***

This and all associated files are distributed under the Project Gutenberg License.
"""

BODY = """
A SMALL BOOK

By A. Writer

Contents

CHAPTER I

CHAPTER II

CHAPTER I

The first chapter opens here, and runs
across two lines of prose.


CHAPTER II

The second chapter is shorter.
"""


def _ebook(header=HEADER, body=BODY, footer=FOOTER):
    return header + body + footer


def _entry(**overrides):
    entry = {
        "id": "a-small-book",
        "gutenberg_id": 999,
        "expect_title": "A Small Book",
        "topics": ["fixture"],
    }
    entry.update(overrides)
    return entry


def test_the_work_is_separated_from_the_boilerplate():
    body, header = builder.strip_boilerplate(_ebook())

    assert "Project Gutenberg" not in body
    assert "The first chapter opens here" in body
    assert "Project Gutenberg" in header


def test_a_truncated_download_is_refused():
    # A body with no end marker is what a download that stopped early looks like, and it is
    # indistinguishable from a short book unless the marker is required.
    truncated = HEADER + BODY

    with pytest.raises(builder.PackBuildError) as caught:
        builder.strip_boilerplate(truncated)

    assert "incomplete" in str(caught.value)


def test_a_title_without_the_public_domain_statement_is_refused():
    header = HEADER.replace("anyone anywhere in the United States", "permission of the author")

    with pytest.raises(builder.PackBuildError) as caught:
        builder.strip_boilerplate(_ebook(header=header))

    assert "public-domain" in str(caught.value)


def test_a_work_that_still_names_project_gutenberg_is_refused():
    # The licence record in the manifest describes a text with the boilerplate gone. Some
    # older Gutenberg editions carry a preface inside the work itself, and for those the
    # record would not be true.
    body = BODY + "\nPreface to the Project Gutenberg Etext\n"

    with pytest.raises(builder.PackBuildError) as caught:
        builder.strip_boilerplate(_ebook(body=body))

    assert "licence record would not be true" in str(caught.value)


def test_the_wrong_book_is_refused():
    with pytest.raises(builder.PackBuildError) as caught:
        builder.build_title(_entry(expect_title="A Different Book"), _ebook(), "2026-08-11")

    assert "A Small Book" in str(caught.value)


def test_titles_are_compared_without_arguing_about_apostrophes():
    assert builder._normalise_title("Three hundred Aesop’s fables") == builder._normalise_title(
        "Three hundred Aesop's fables"
    )


def test_chapter_headings_become_sections_and_contents_entries_become_a_list():
    body, _ = builder.strip_boilerplate(_ebook())

    markdown, chapters, contents = builder.normalise_to_markdown(body, "A Small Book", "A. Writer")
    lines = markdown.splitlines()

    assert lines[0] == "# A Small Book"
    # The two contents entries are a list, because the reader view joins consecutive plain
    # lines into one paragraph and a table of contents would arrive as a run-on sentence.
    assert "- CHAPTER I" in lines
    assert "- CHAPTER II" in lines
    # The two real chapters, the ones followed by prose, are sections retrieval can cite.
    assert "## CHAPTER I" in lines
    assert "## CHAPTER II" in lines
    # Three, not two: the book's own title page carries its title as an all-capitals line
    # followed by the author, so it is a heading by the same rule and becomes a section. That
    # is what these editions actually look like, and a section for the title page is harmless.
    assert "## A SMALL BOOK" in lines
    assert chapters == 3
    assert contents == 2


def test_the_author_is_not_written_into_the_artifact():
    body, _ = builder.strip_boilerplate(_ebook())

    markdown, _chapters, _contents = builder.normalise_to_markdown(
        body, "A Small Book", "A. Writer"
    )

    # The reader view shows the author from the manifest. Inline markdown here would be read
    # out literally, because the index parses headings and plain lines and nothing else.
    assert "_A. Writer_" not in markdown


def test_runs_of_blank_lines_are_collapsed():
    body, _ = builder.strip_boilerplate(_ebook())

    markdown, _chapters, _contents = builder.normalise_to_markdown(body, "A Small Book", None)

    assert "\n\n\n" not in markdown


def test_a_short_download_is_refused_even_when_the_request_succeeds():
    class _Response:
        headers = {"Content-Length": "5000"}

        def read(self):
            return b"far too short"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    with pytest.raises(builder.PackBuildError) as caught:
        builder.fetch_text(
            "https://example.invalid/pg999.txt",
            opener=lambda request, timeout=None: _Response(),
            retries=1,
            sleep=lambda seconds: None,
        )

    assert "declared 5000 bytes" in str(caught.value)


def test_build_pack_writes_a_manifest_the_schema_accepts(tmp_path):
    definition = {
        "schema": builder.DEFINITION_SCHEMA,
        "pack": {
            "id": "fixture-pack",
            "name": "Fixture Pack",
            "version": "1.0.0",
            "description": "Built from a fixture, with no network.",
            "languages": ["en"],
            "jurisdictions": ["US"],
        },
        "titles": [_entry(why="exercises the builder")],
    }
    definition_path = tmp_path / "definition.json"
    definition_path.write_text(json.dumps(definition), encoding="utf-8")

    record = builder.build_pack(
        definition_path,
        tmp_path / "pack",
        retrieved_at="2026-08-11",
        fetch=lambda url: _ebook(),
        sleep=lambda seconds: None,
    )

    manifest = json.loads((tmp_path / "pack" / "manifest.json").read_text(encoding="utf-8"))
    content = manifest["contents"][0]
    schema_item = json.loads(SCHEMA.read_text(encoding="utf-8"))["$defs"]["content_item"]

    assert manifest["schema"] == "enable-ai/content-pack-manifest/1"
    for field in schema_item["required"]:
        assert field in content
    for field in schema_item["properties"]["licence"]["required"]:
        assert field in content["licence"]
    assert content["author"] == "A. Writer"
    assert content["upstream"]["name"] == "Project Gutenberg"
    assert content["upstream"]["source_url"].endswith("/pg999.txt")
    assert content["licence"]["expression"] == "Public-Domain"
    assert content["licence"]["default_image_allowed"] is True
    assert record["measurements"]["titles"] == 1
    assert record["measurements"]["index_chunks"] >= 1
    assert (tmp_path / "pack" / "index.sqlite3").is_file()


def test_the_manifest_records_the_hash_of_the_file_it_shipped(tmp_path):
    content, encoded, _record = builder.build_title(_entry(), _ebook(), "2026-08-11")
    artifact = content["artifacts"][0]

    assert artifact["size_bytes"] == len(encoded)
    assert artifact["sha256"] == builder.sha256_bytes(encoded)
    assert artifact["media_type"] == "text/markdown"


def test_the_cache_serves_a_rebuild_without_asking_gutenberg_again(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return _ebook()

    cached = builder.cached_fetch(tmp_path / "cache", fetch=fetch)

    assert cached("https://example.invalid/pg999.txt") == _ebook()
    assert cached("https://example.invalid/pg999.txt") == _ebook()
    assert calls == ["https://example.invalid/pg999.txt"]


def test_the_committed_definition_names_a_reason_for_every_title():
    definition = json.loads(DEFINITION.read_text(encoding="utf-8"))

    assert definition["schema"] == builder.DEFINITION_SCHEMA
    assert definition["pack"]["jurisdictions"] == ["US"]
    ids = [title["id"] for title in definition["titles"]]
    assert len(ids) == len(set(ids))
    for title in definition["titles"]:
        assert title["why"].strip(), title["id"]
        assert title["expect_title"].strip(), title["id"]
        assert isinstance(title["gutenberg_id"], int)
