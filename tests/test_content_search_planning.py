"""How a query is planned before it is run, which is what makes a whole archive searchable.

The behaviour under test here cannot be seen at fixture scale, because it exists to stop a
query costing what it costs at archive scale: on 49 million chunks, matching any of the words
in `how do you treat a snake bite` took 21 seconds warm and minutes cold, while requiring all
of them took one. The measurement is in `measurements/wp3-search-at-scale/`.

So the tests that need archive scale build a real index and then tell it it is large --
rewriting the chunk count and the term statistics a whole archive would have produced. That is
enough, because the planner reads exactly those two things and nothing else about size.
"""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from villagewell_content import CONTENT_INDEX_SCHEMA
from villagewell_content.index import build_index
from villagewell_content.store import (
    COMMON_TERM_FLOOR_CHUNKS,
    ContentIndex,
    ContentIndexError,
    write_term_stats,
)

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"

SPEC = importlib.util.spec_from_file_location(
    "backfill_index_term_stats", ROOT / "scripts/backfill_index_term_stats.py"
)
backfill = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(backfill)

#: What the whole Project Gutenberg archive measured. `do` and `you` are the words a reader
#: builds a sentence out of; `snake` and `bite` are what they are asking about.
ARCHIVE_CHUNKS = 49031013
ARCHIVE_TERMS = {
    "do": 14000000,
    "you": 12000000,
    "treat": 400000,
    "snake": 60000,
    "bite": 90000,
}


def _index(tmp_path, name="index.sqlite3"):
    path = tmp_path / name
    build_index(PACK, path, built_at="2026-08-12T00:00:00+00:00")
    return path


def _make_it_look_like_an_archive(path, chunks=ARCHIVE_CHUNKS, terms=ARCHIVE_TERMS):
    """Give a real index the chunk count and term statistics of a whole archive."""
    connection = sqlite3.connect(str(path))
    connection.execute("UPDATE meta SET value = ? WHERE key = 'chunks'", (str(chunks),))
    connection.execute("DELETE FROM term_stat")
    connection.executemany(
        "INSERT INTO term_stat (term, chunks) VALUES (?, ?)", sorted(terms.items())
    )
    connection.commit()
    connection.close()


def test_term_statistics_are_written_when_the_index_is_built(tmp_path):
    with ContentIndex(_index(tmp_path), pack_root=PACK) as index:
        counts = dict(
            index.connection.execute("SELECT term, chunks FROM term_stat").fetchall()
        )

    # The demo pack has nine chunks, so the floor is one and every indexed term is recorded.
    assert counts["water"] == 5
    assert counts["fever"] == 3
    assert "the" not in counts, "a stopword is not indexed, so it has no statistics either"


def test_only_terms_above_the_floor_are_recorded(tmp_path):
    """The table stays small because most terms in a library appear a handful of times."""
    path = _index(tmp_path)
    connection = sqlite3.connect(str(path))
    # A floor of a third of nine chunks: three. `water` (5) and `fever` (3) clear it.
    floor, written = write_term_stats(connection, chunks=9, floor_share=1 / 3.0)
    connection.commit()
    counts = dict(connection.execute("SELECT term, chunks FROM term_stat").fetchall())
    connection.close()

    assert floor == 3
    assert written == len(counts)
    assert counts["water"] == 5
    assert counts["fever"] == 3
    assert "harvest" not in counts
    assert all(count >= 3 for count in counts.values())


def test_a_term_with_no_row_is_read_as_rarer_than_the_floor(tmp_path):
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path)

    with ContentIndex(path, pack_root=PACK) as index:
        counts = index.term_chunks(["snake", "unrecorded"])

    floor = int(index.meta["term_stat_floor"])
    assert counts["snake"] == 60000
    assert counts["unrecorded"] == floor - 1


def test_the_words_a_reader_built_a_sentence_from_are_dropped(tmp_path):
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path)

    with ContentIndex(path, pack_root=PACK) as index:
        plan = index.plan("how do you treat a snake bite")

    assert plan["dropped"] == ["you", "do"], "commonest first"
    assert plan["kept"] == ["snake", "bite", "treat"], "rarest first"
    # This is the whole point: the query that took 21 seconds is never issued.
    for rung in plan["rungs"]:
        assert "do" not in rung["terms"]
        assert "you" not in rung["terms"]


def test_the_ladder_gives_up_one_word_at_a_time_and_ends_with_any_of_them(tmp_path):
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path)

    with ContentIndex(path, pack_root=PACK) as index:
        plan = index.plan("how do you treat a snake bite")

    assert [(rung["operator"], rung["terms"]) for rung in plan["rungs"]] == [
        ("AND", ["snake", "bite", "treat"]),
        ("AND", ["snake", "bite"]),
        ("AND", ["snake"]),
        ("OR", ["snake", "bite", "treat"]),
    ]


def test_a_question_made_only_of_common_words_keeps_its_rarest(tmp_path):
    """Never plan a query down to nothing. The cost of this case is the index's honest limit."""
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path, terms={"do": 14000000, "you": 12000000})

    with ContentIndex(path, pack_root=PACK) as index:
        plan = index.plan("do you")

    assert plan["kept"] == ["you", "do"]
    assert plan["dropped"] == []


def test_a_one_word_query_keeps_its_word_however_common_it_is(tmp_path):
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path, terms={"ship": 3000000})

    with ContentIndex(path, pack_root=PACK) as index:
        plan = index.plan("ship")

    assert plan["kept"] == ["ship"]
    assert [(rung["operator"], rung["terms"]) for rung in plan["rungs"]] == [("AND", ["ship"])]


def test_a_word_repeated_in_the_question_is_planned_once(tmp_path):
    path = _index(tmp_path)
    _make_it_look_like_an_archive(path)

    with ContentIndex(path, pack_root=PACK) as index:
        plan = index.plan("snake snake bite")

    assert plan["terms"] == ["snake", "bite"]


def test_nothing_is_dropped_from_a_pack_small_enough_that_nothing_is_expensive(tmp_path):
    """A share of a tiny index would read `fever` as a common word and drop it.

    What makes a word worth dropping is a posting list long enough to cost something, which is
    an absolute quantity. On the demo pack `fever` is in a third of the chunks and is still the
    word the reader came for.
    """
    with ContentIndex(_index(tmp_path), pack_root=PACK) as index:
        plan = index.plan("fever headache rash")

        assert plan["dropped"] == []
        assert set(plan["kept"]) == {"fever", "headache", "rash"}
        assert index.chunk_count < COMMON_TERM_FLOOR_CHUNKS
        assert len(index.search("fever headache rash", limit=3)) == 3


def test_the_narrowest_rung_that_fills_the_limit_answers(tmp_path):
    with ContentIndex(_index(tmp_path), pack_root=PACK) as index:
        _hits, plan = index.search_with_plan("clean water", limit=3)

    assert plan["answered_by"]["operator"] == "AND"
    assert plan["answered_by"]["terms"] == ["clean", "water"]
    assert plan["answered_by"]["hits"] == 3


def test_the_ladder_relaxes_when_requiring_every_word_finds_too_little(tmp_path):
    """`headache` and `rash` share one chunk, so requiring both cannot fill a limit of three."""
    with ContentIndex(_index(tmp_path), pack_root=PACK) as index:
        hits, plan = index.search_with_plan("fever headache rash", limit=3)

    tried = [rung for rung in plan["rungs"] if "hits" in rung]
    assert len(tried) > 1
    assert tried[0]["operator"] == "AND"
    assert plan["answered_by"]["operator"] == "OR"
    assert len(hits) == 3


def test_a_query_of_only_stopwords_still_returns_nothing(tmp_path):
    with ContentIndex(_index(tmp_path), pack_root=PACK) as index:
        hits, plan = index.search_with_plan("the and should whether", limit=3)

    assert hits == []
    assert plan["rungs"] == []


def _make_it_version_2(path):
    """An index as the previous version built it: no term statistics, older schema."""
    connection = sqlite3.connect(str(path))
    connection.execute("DROP TABLE term_stat")
    connection.execute("DELETE FROM meta WHERE key = 'term_stat_floor'")
    connection.execute(
        "UPDATE meta SET value = 'enable-ai/content-index/2' WHERE key = 'schema'"
    )
    connection.commit()
    connection.close()


def test_a_version_2_index_is_refused_and_says_how_to_upgrade_it(tmp_path):
    path = _index(tmp_path)
    _make_it_version_2(path)

    with pytest.raises(ContentIndexError) as raised:
        ContentIndex(path, pack_root=PACK)

    message = str(raised.value)
    assert "content-index/2" in message
    assert "backfill_index_term_stats.py" in message


def test_the_backfill_upgrades_a_version_2_index_in_place(tmp_path, capsys):
    path = _index(tmp_path)
    before = {
        tuple(row)
        for row in sqlite3.connect(str(path)).execute(
            "SELECT chunk_key, line_start, line_end FROM chunk"
        )
    }
    _make_it_version_2(path)

    assert backfill.main([str(path)]) == 0
    capsys.readouterr()

    with ContentIndex(path, pack_root=PACK) as index:
        assert index.meta["schema"] == CONTENT_INDEX_SCHEMA
        assert index.term_chunks(["water"])["water"] == 5
        assert len(index.search("clean water", limit=3)) == 3
        after = {
            tuple(row)
            for row in index.connection.execute(
                "SELECT chunk_key, line_start, line_end FROM chunk"
            )
        }

    assert after == before, "an upgrade adds statistics and moves no citation"


def test_the_backfill_refuses_an_index_it_does_not_understand(tmp_path):
    path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(str(path))
    connection.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("INSERT INTO meta VALUES ('schema', 'enable-ai/content-index/1')")
    connection.commit()
    connection.close()

    with pytest.raises(SystemExit, match="content-index/1"):
        backfill.main([str(path)])
