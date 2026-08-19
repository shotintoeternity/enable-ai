"""Searching the books, with the reader holding the words.

The hub carries a full-text index over the whole archive and, until this page existed, the only
way to touch it was to ask a question: the hub chose the search terms, never showed them, and
made the reader wait on a model to find out what they had matched. The tests below are about
the two things that fixes -- there is no model in this path at all, and the terms are on the
page -- rather than about the retrieval underneath, which `test_content_index.py` already
covers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from enable_ai_content.index import build_index
from enable_ai_web import ask as ask_module
from enable_ai_web.ask import SEARCH_RESULTS, AnswerDesk, open_indexes
from enable_ai_web.pages import library_page, search_page
from enable_ai_web.server import HubInterface, hub_config

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "library"
    pack = root / "demo-public-domain"
    pack.mkdir(parents=True)
    for item in PACK.iterdir():
        if item.is_dir():
            target = pack / item.name
            target.mkdir()
            for child in item.iterdir():
                target.joinpath(child.name).write_bytes(child.read_bytes())
        else:
            pack.joinpath(item.name).write_bytes(item.read_bytes())
    build_index(pack, pack / "index.sqlite3", built_at="2026-08-12T00:00:00+00:00")
    return root


@pytest.fixture
def interface(library):
    return HubInterface(hub_config(), library, endpoint="http://127.0.0.1:8081")


def _page(interface, words):
    response = interface.respond("/search", {"q": [words]})
    assert response.status == 200
    return response.body.decode("utf-8")


def test_searching_finds_passages_with_the_books_they_came_from(interface):
    page = _page(interface, "headache rash")

    assert "Fever Checklist" in page
    assert "Example Public Domain Reader" in page
    # The citation link is the one already built for an answer: the book, opened at the lines
    # the passage was read from.
    assert (
        '/library/demo-public-domain/example-public-domain-reader?lines=L9-L13#L9' in page
    )


def test_no_model_is_ever_asked_anything(interface, monkeypatch):
    """The point of the page. A search must not depend on, or wait for, a model."""

    def refuse(*args, **kwargs):
        raise AssertionError("the search page asked a model something")

    monkeypatch.setattr(ask_module, "call_endpoint", refuse)
    monkeypatch.setattr(ask_module, "stream_endpoint", refuse)

    assert "Fever Checklist" in _page(interface, "headache rash")


def test_a_hub_with_no_model_can_still_be_searched(library):
    interface = HubInterface(hub_config(), library, endpoint=None)

    page = _page(interface, "headache rash")

    assert "Fever Checklist" in page
    assert "No model is attached" not in page


def test_the_words_the_hub_searched_for_are_on_the_page(interface):
    page = _page(interface, "headache rash")

    assert "Searched for" in page
    assert '<span class="term">headache</span>' in page
    assert '<span class="term">rash</span>' in page


def test_the_everyday_words_that_were_dropped_are_named(interface):
    """A reader who cannot see that `how` was never searched for cannot correct their words."""
    page = _page(interface, "how do I treat a headache and rash")

    assert "Not searched for" in page
    for word in ("how", "and"):
        assert '<span class="term">{0}</span>'.format(word) in page


def test_a_question_made_only_of_everyday_words_says_so(interface):
    page = _page(interface, "the and of a")

    assert "There was nothing in that to search for." in page


def test_the_words_come_back_in_the_box_to_be_corrected(interface):
    page = _page(interface, "headache rash")

    assert 'value="headache rash"' in page
    assert 'action="/search"' in page


def test_an_empty_search_explains_itself_and_finds_nothing(interface):
    page = _page(interface, "")

    assert "searches the text inside the books" in page
    assert "<ol class=\"sources\">" not in page


def test_a_search_with_no_passages_suggests_what_to_do(interface):
    page = _page(interface, "quantum zebra")

    assert "No passage in the books on this hub has those words" in page


def test_an_unsearchable_hub_says_so_rather_than_failing(tmp_path):
    """A pack that has been copied but not indexed is a normal state, not an error."""
    root = tmp_path / "library"
    pack = root / "demo-public-domain"
    (pack / "content").mkdir(parents=True)
    pack.joinpath("manifest.json").write_bytes(PACK.joinpath("manifest.json").read_bytes())
    for child in PACK.joinpath("content").iterdir():
        pack.joinpath("content", child.name).write_bytes(child.read_bytes())
    interface = HubInterface(hub_config(), root)

    page = _page(interface, "headache rash")

    assert "Nothing on this hub is searchable yet" in page


def test_a_reader_is_shown_more_passages_than_a_model_is(interface):
    """Three is what fits in a prompt; a page that showed three would read as broken."""
    assert SEARCH_RESULTS == 10
    assert interface.desk.limit == 3


def test_the_search_widening_to_any_word_is_said_rather_than_hidden(interface):
    """Requiring every word is the first rung, and giving up on it changes what the results
    mean. A reader shown the widened set as though it were the strict one concludes the
    library is worse than it is."""
    page = _page(interface, "quantum zebra")

    assert "so this also shows passages with any one" in page


def test_the_library_page_carries_the_box(interface):
    page = library_page(interface.hub, interface.packs(), searchable=True)

    assert 'action="/search"' in page


def test_the_library_page_offers_no_box_it_cannot_answer(interface):
    page = library_page(interface.hub, interface.packs(), searchable=False)

    assert 'action="/search"' not in page


def test_the_answer_page_offers_the_same_words_searched_plainly(interface):
    response = interface.respond("/ask", {"q": ["fever headache rash"]})

    assert "/search?q=fever%20headache%20rash" in response.body.decode("utf-8")


def test_search_is_one_of_the_paths_the_hub_says_it_serves(interface):
    """The external-origin check and the page walks only see what this list names."""
    assert "/search" in interface.served_paths()


def test_the_plan_is_reported_per_pack_and_said_once_when_they_agree(library):
    desk = AnswerDesk(open_indexes([]), endpoint=None)
    try:
        hits, account = desk.look_up("headache rash")
        assert hits == []
        assert account["packs"] == []
    finally:
        desk.close()

    from enable_ai_web.library import load_packs

    desk = AnswerDesk(open_indexes(load_packs(library)), endpoint=None)
    try:
        hits, account = desk.look_up("headache rash")
        assert len(account["packs"]) == 1
        plan = account["packs"][0]["plan"]
        assert plan["answered_by"]["terms"]
        assert account["typed"] == ["headache", "rash"]
        page = search_page(hub_config(), "headache rash", hits, account)
        assert page.count("Searched for") == 1
    finally:
        desk.close()
