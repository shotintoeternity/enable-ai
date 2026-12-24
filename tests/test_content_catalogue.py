from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from villagewell_content.catalogue import (
    CATALOGUE_SCHEMA,
    Catalogue,
    CatalogueError,
    _author,
    build_catalogue,
    gutenberg_id,
    held_ids,
)

ROWS = """Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves
45,Text,1908-01-01,Anne of Green Gables,en,"Montgomery, L. M. (Lucy Maud), 1874-1942","Orphans -- Fiction; Prince Edward Island",PR,Children
11,Text,1865-01-01,Alice's Adventures in Wonderland,en,"Carroll, Lewis, 1832-1898","Fantasy fiction; Children's stories",PR,Children
2600,Text,1869-01-01,War and Peace,en,"Tolstoy, Leo, graf, 1828-1910","Historical fiction; Russia -- History",PG,
135,Text,1862-01-01,Les Misérables,fr,"Hugo, Victor, 1802-1885",Fiction,PQ,
9999,Sound,2020-01-01,A Recording,en,"Nobody, A.",Audio,,
,Text,2020-01-01,No Identifier,en,"Nobody, A.",Nothing,,
"""


@pytest.fixture(scope="module")
def catalogue(tmp_path_factory):
    directory = tmp_path_factory.mktemp("catalogue")
    csv_path = directory / "pg_catalog.csv"
    csv_path.write_text(ROWS, encoding="utf-8")
    output = directory / "catalogue.sqlite3"
    build_catalogue(csv_path, output, "https://example.invalid/pg_catalog.csv.gz", "2026-08-11")
    with Catalogue(output) as opened:
        yield opened


def test_every_work_in_the_feed_is_listed(catalogue):
    assert catalogue.works == 5
    assert catalogue.retrieved_at == "2026-08-11"
    assert catalogue.meta["schema"] == CATALOGUE_SCHEMA


def test_a_row_without_an_identifier_is_skipped(catalogue):
    titles = [
        row["title"]
        for row in catalogue.connection.execute("SELECT title FROM work").fetchall()
    ]

    assert "No Identifier" not in titles


def test_search_finds_a_work_by_title_author_or_subject(catalogue):
    by_title, _ = catalogue.search("green gables")
    by_author, _ = catalogue.search("carroll")
    by_subject, _ = catalogue.search("orphans")

    assert (by_title, by_author, by_subject) == (1, 1, 1)


def test_every_term_has_to_appear(catalogue):
    """Otherwise a two-word search returns everything that matched either word."""
    both, _ = catalogue.search("anne gables")
    neither, _ = catalogue.search("anne submarine")

    assert both == 1
    assert neither == 0


def test_a_query_of_fts_operators_is_read_as_words(catalogue):
    """`and`, `not` and `near` are FTS5 operators and also things people type."""
    total, _ = catalogue.search("war and peace")

    assert total == 1


def test_results_are_paginated(catalogue):
    first_total, first = catalogue.search("fiction", limit=2, offset=0)
    _second_total, second = catalogue.search("fiction", limit=2, offset=2)

    assert first_total >= 3
    assert len(first) == 2
    assert {row["id"] for row in first}.isdisjoint({row["id"] for row in second})


def test_searching_by_language(catalogue):
    total, rows = catalogue.search("fiction", language="fr")

    assert total == 1
    assert rows[0]["language"] == "fr"


def test_the_catalogue_is_not_a_copy_of_the_books(catalogue):
    """It lists what exists. It is not, and must not become, the corpus."""
    tables = {
        row[0]
        for row in catalogue.connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }

    assert "work" in tables
    columns = {
        row["name"]
        for row in catalogue.connection.execute("PRAGMA table_info(work)").fetchall()
    }
    assert "text" not in columns
    assert "body" not in columns


def test_authors_are_written_the_way_a_reader_says_them():
    assert _author("Montgomery, L. M. (Lucy Maud), 1874-1942") == "L. M. (Lucy Maud) Montgomery"
    assert _author("Tolstoy, Leo, graf, 1828-1910").endswith("Tolstoy")
    assert _author("") == ""


def test_a_gutenberg_address_gives_up_its_ebook_number():
    assert gutenberg_id("https://www.gutenberg.org/cache/epub/45/pg45.txt") == 45
    assert gutenberg_id("https://www.gutenberg.org/ebooks/2600") == 2600
    assert gutenberg_id("https://example.org/not-gutenberg.txt") is None
    assert gutenberg_id(None) is None


def test_the_hub_knows_which_catalogue_works_it_holds():
    packs = [
        {
            "id": "gutenberg-starter",
            "titles": [
                {
                    "id": "anne-of-green-gables",
                    "upstream": {
                        "source_url": "https://www.gutenberg.org/cache/epub/45/pg45.txt"
                    },
                },
                {"id": "local-note", "upstream": {"source_url": "https://example.org/note.md"}},
            ],
        }
    ]

    held = held_ids(packs)

    # Derived from the manifests rather than from a second list that could disagree.
    assert held == {45: ("gutenberg-starter", "anne-of-green-gables")}


def test_a_catalogue_from_an_older_build_is_refused(tmp_path):
    path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(str(path))
    connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("INSERT INTO meta VALUES ('schema', 'enable-ai/content-catalogue/0')")
    connection.commit()
    connection.close()

    with pytest.raises(CatalogueError):
        Catalogue(path)


def test_a_missing_catalogue_is_an_error_not_a_crash(tmp_path):
    with pytest.raises(CatalogueError, match="no catalogue"):
        Catalogue(tmp_path / "absent.sqlite3")


def test_the_catalogue_survives_two_readers_at_once(catalogue):
    """A hub serves requests from a thread pool, and a classroom is not one reader.

    A single shared SQLite connection cannot be used from more than one thread. When the
    catalogue held one, the second concurrent search raised and took the serving thread with
    it -- seven of eight parallel requests failed outright against a running hub.
    """
    import threading

    results = []
    errors = []

    def search():
        try:
            total, _rows = catalogue.search("fiction")
            results.append(total)
        except Exception as exc:  # noqa: BLE001 - the point is that nothing escapes
            errors.append(exc)

    threads = [threading.Thread(target=search) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert len(results) == 8
    assert len(set(results)) == 1


def test_a_reader_cannot_write_to_the_catalogue(catalogue):
    with pytest.raises(sqlite3.OperationalError):
        catalogue.connection.execute("DELETE FROM work")
