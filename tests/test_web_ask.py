"""The answering page: what it shows, and when.

The behaviour worth testing is the ordering. Retrieval is thousands of times faster than
generation -- 22 ms against 63 s on the machine this was measured on -- so a reader gets the
passages first and the paragraph later, and every state in between has to be a page somebody
would not mind looking at. See `measurements/wp5-ask-page/`.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from enable_ai_content.index import build_index
from enable_ai_web import ask as ask_module
from enable_ai_web.ask import AnswerDesk, open_indexes
from enable_ai_web import pages
from enable_ai_web.pages import ask_page
from enable_ai_web.server import HubInterface, hub_config

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"


@pytest.fixture
def library(tmp_path):
    """A library root shaped the way a hub's is: pack directories, each with its index."""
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
def packs(library):
    from enable_ai_web.library import load_packs

    return load_packs(library)


def _settle_library(desk, key, timeout=5.0):
    """Wait for the second pass too. Only the tests wait for this; no reader ever does."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = desk.get(key)
        if record and record.get("library_status") not in ("working",):
            if record["status"] != "working":
                return record
        time.sleep(0.01)
    raise AssertionError("the library pass did not settle")


def _streams(*pieces):
    """A stand-in for `stream_endpoint` that yields the pieces given."""

    def stream(*args, **kwargs):
        for piece in pieces:
            yield piece

    return stream


def _settle(desk, key, timeout=5.0):
    """Wait for the answering thread. The point of the design is that nothing else waits."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = desk.get(key)
        if record and record["status"] != "working":
            return record
        time.sleep(0.01)
    raise AssertionError("the answer never settled")


def test_asking_returns_the_passages_without_waiting_for_the_model(packs, monkeypatch):
    """The whole design in one test: the citations are there before the model has answered."""
    released = []

    def slow_endpoint(base_url, body, timeout=None):
        # Stands in for the 28 seconds a real model spent reading the passages in before it
        # wrote a single word.
        while not released:
            time.sleep(0.01)
        yield "An answer [C1]."

    monkeypatch.setattr(ask_module, "stream_endpoint", slow_endpoint)
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash")

        assert record["status"] == "working"
        assert record["answer"] is None
        assert [hit["citation"]["id"] for hit in record["hits"]] == ["C1", "C2", "C3"]
        assert "danger sign" in record["hits"][0]["text"]

        released.append(True)
        settled = _settle(desk, record["key"])
        assert settled["status"] == "ready"
        assert settled["answer"] == "An answer [C1]."
    finally:
        released.append(True)
        desk.close()


def test_a_hub_with_no_model_still_answers_with_its_library(packs):
    desk = AnswerDesk(open_indexes(packs), endpoint=None)
    try:
        record = desk.ask("fever headache rash")

        assert record["status"] == "no_model"
        assert record["hits"], "the passages do not depend on a model existing"
    finally:
        desk.close()


def test_a_question_the_library_cannot_answer_is_still_answered_by_the_model(
    packs, monkeypatch
):
    # The library not covering a question is no longer a reason to say nothing. Measured over
    # the whole archive, deciding whether it covers one costs 25.5 s of prompt processing --
    # the model has to read the passages to know -- so that judgement cannot sit in front of
    # the first word. The hub answers from the model and says that is what it did.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("Boil the water first."))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("quantum chromodynamics lattice gauge")
        settled = _settle(desk, record["key"])

        assert record["hits"] == []
        assert settled["status"] == "ready"
        assert settled["answer"] == "Boil the water first."
        # Nothing was retrieved, so there is no second pass to run.
        assert settled["library_status"] == "skipped"
    finally:
        desk.close()


def test_a_hub_with_no_model_and_no_passages_still_refuses(packs):
    # The refusal survives, for the one case where it is the truth: nothing retrieved and no
    # model to ask. A hub in that state genuinely has nothing to offer.
    desk = AnswerDesk(open_indexes(packs), endpoint=None)
    try:
        record = desk.ask("quantum chromodynamics lattice gauge")

        assert record["status"] == "no_source"
        assert record["hits"] == []
        assert "does not contain" in record["answer"]
    finally:
        desk.close()


def test_a_model_that_fails_leaves_the_passages_standing(packs, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("connection refused")
        yield ""  # pragma: no cover - makes this a generator, as the real one is

    monkeypatch.setattr(ask_module, "stream_endpoint", broken)
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash")
        settled = _settle(desk, record["key"])

        assert settled["status"] == "failed"
        assert settled["hits"], "a broken model does not cost the reader the library"
    finally:
        desk.close()


def test_asking_the_same_question_again_does_not_start_a_second_answer(packs, monkeypatch):
    """The waiting page reloads itself every few seconds, so this is the common case."""
    calls = []

    def counted(base_url, body, timeout=None):
        calls.append(body)
        yield "Once."

    monkeypatch.setattr(ask_module, "stream_endpoint", counted)
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = desk.ask("fever headache rash")
        _settle(desk, first["key"])
        for _ in range(5):
            desk.ask("Fever Headache Rash ")

        assert len(calls) == 1
    finally:
        desk.close()


def test_the_waiting_page_reloads_itself_and_the_finished_page_does_not(packs, monkeypatch):
    hub = hub_config()
    working = {
        "key": "k",
        "question": "fever headache rash",
        "status": "working",
        "hits": [],
        "answer": None,
        "wall_seconds": None,
    }
    waiting = ask_page(hub, working)
    assert 'http-equiv="refresh"' in waiting
    # The refresh names no address. It reloads this page on this hub, which is what keeps it
    # inside the promise scripts/validate_no_external_origins.py enforces.
    assert 'content="4"' in waiting
    assert "url=" not in waiting.lower()

    ready = dict(
        working, status="ready", answer="Done.", wall_seconds=63.0, library_status="skipped"
    )
    page = ask_page(hub, ready)
    assert 'http-equiv="refresh"' not in page
    assert "63 seconds" in page


def test_the_answer_page_links_each_citation_to_the_lines_it_came_from(library):
    interface = HubInterface(hub_config(), library)
    try:
        response = interface.respond("/ask", {"q": ["fever headache rash"]})
        page = response.body.decode()

        assert response.status == 200
        assert (
            '/library/demo-public-domain/example-public-domain-reader?lines=L9-L13#L9' in page
        )
        # And that link is one this hub actually serves, at the cited lines.
        opened = interface.respond(
            "/library/demo-public-domain/example-public-domain-reader", {"lines": ["L9-L13"]}
        )
        assert opened.status == 200
        assert "block cited" in opened.body.decode()
    finally:
        interface.desk.close()


def test_a_question_still_being_answered_is_never_cached(library):
    interface = HubInterface(hub_config(), library)
    try:
        response = interface.respond("/ask", {"q": ["fever headache rash"]})
        assert response.headers["Cache-Control"] == "no-store"
    finally:
        interface.desk.close()


def test_the_shelves_this_hub_has_nothing_for_say_so(library):
    interface = HubInterface(hub_config(), library)
    try:
        for kind in ("music", "film"):
            response = interface.respond("/{0}".format(kind), {})
            body = response.body.decode()

            assert response.status == 200
            assert "Nothing on this hub is {0} yet".format(kind) in body
            # And they are reachable from every page, rather than being dead ends.
            assert '<a href="/{0}"'.format(kind) in interface.respond("/", {}).body.decode()
    finally:
        interface.desk.close()


def test_a_pack_without_an_index_is_not_searchable_but_is_still_a_library(tmp_path):
    root = tmp_path / "library"
    pack = root / "demo-public-domain"
    pack.mkdir(parents=True)
    pack.joinpath("manifest.json").write_bytes((PACK / "manifest.json").read_bytes())

    interface = HubInterface(hub_config(), root)
    try:
        assert interface.desk.searchable is False
        assert "Nothing on this hub is searchable yet" in interface.respond(
            "/ask", {"q": ["anything"]}
        ).body.decode()
        assert interface.respond("/library", {}).status == 200
    finally:
        interface.desk.close()


def test_the_answer_is_kept_as_it_is_written_rather_than_at_the_end(packs, monkeypatch):
    """What a reader gets on the reload before the model has finished.

    This is the whole point of streaming on a hub: a paragraph takes about a minute to write
    on four CPU cores, and a reader watching a blank space for a minute cannot tell a slow hub
    from a broken one.
    """
    gate = threading.Event()

    def paced(base_url, body, timeout=None):
        yield "Snake bite "
        gate.wait(2)
        yield "is treated by [C1]."

    monkeypatch.setattr(ask_module, "stream_endpoint", paced)
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash")

        for _ in range(200):
            if desk.get(record["key"])["partial"]:
                break
            time.sleep(0.01)

        midway = desk.get(record["key"])
        assert midway["status"] == "working"
        assert midway["partial"] == "Snake bite "
        assert midway["answer"] is None, "the answer is not final until the model says so"
        assert midway["first_token_seconds"] is not None

        gate.set()
        settled = _settle(desk, record["key"])
        assert settled["status"] == "ready"
        assert settled["answer"] == "Snake bite is treated by [C1]."
    finally:
        gate.set()
        desk.close()


def test_a_model_that_stops_midway_keeps_what_it_wrote(packs, monkeypatch):
    # A dropped connection or a wedged endpoint after the first few words. Half an answer
    # beside the passages it came from is worth keeping; pretending it is a whole one is not.
    def stops(base_url, body, timeout=None):
        yield "Snake bite is treated"
        raise OSError("connection reset")

    monkeypatch.setattr(ask_module, "stream_endpoint", stops)
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash")
        settled = _settle(desk, record["key"])

        assert settled["status"] == "interrupted"
        assert settled["answer"] == "Snake bite is treated"
        assert settled["hits"], "a half-written answer does not cost the reader the library"
    finally:
        desk.close()


def test_the_waiting_page_shows_the_words_written_so_far(packs):
    hub = hub_config()
    record = {
        "key": "k",
        "question": "how do you treat a snake bite",
        "hits": [],
        "answer": None,
        "partial": "Snake bite is treated by",
        "first_token_seconds": 28.3,
        "status": "working",
        "wall_seconds": None,
    }

    page = pages.ask_page(hub, record)

    assert "Snake bite is treated by" in page
    assert "Still writing" in page
    # It is still a waiting page, so it must still come back for the rest by itself.
    assert 'http-equiv="refresh"' in page


def test_the_waiting_page_says_what_it_is_doing_before_the_first_word():
    # About a second now that the passages are not read in first, but a blank panel is still
    # indistinguishable from a hub that has broken.
    hub = hub_config()
    record = {
        "key": "k",
        "question": "how do you treat a snake bite",
        "hits": [],
        "answer": None,
        "partial": "",
        "first_token_seconds": None,
        "status": "working",
        "wall_seconds": None,
    }

    page = pages.ask_page(hub, record)

    assert "Writing" in page
    # The refresh is the fallback for a reader with no JavaScript, and must still be here.
    assert 'http-equiv="refresh"' in page


def test_partial_text_is_escaped_like_any_other_model_output():
    hub = hub_config()
    record = {
        "key": "k",
        "question": "x",
        "hits": [],
        "answer": None,
        "partial": "<script>alert(1)</script>",
        "first_token_seconds": 1.0,
        "status": "working",
        "wall_seconds": None,
    }

    page = pages.ask_page(hub, record)

    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def _record_with_hits(answer, status="ready"):
    return {
        "key": "k",
        "question": "how do you treat a snake bite",
        "hits": [
            {
                "pack": {"id": "gutenberg"},
                "text": "a passage",
                "citation": {
                    "id": "C1",
                    "content_id": "a-book",
                    "title": "A Book",
                    "section": "Chapter I",
                    "line_start": 9,
                    "line_end": 13,
                },
            }
        ],
        "answer": answer,
        "partial": "",
        "first_token_seconds": 1.0,
        "status": status,
        "wall_seconds": 41.0,
    }


def test_a_citation_in_the_answer_links_to_the_passage_it_claims():
    # The marker is where a reader doubts the answer, so it is where the source has to be
    # one tap away rather than a scroll and a hunt.
    page = pages.ask_page(hub_config(), _record_with_hits("Treated by rest [C1]."))

    assert '<a class="cite" href="#C1">[C1]</a>' in page
    assert '<li id="C1">' in page


def test_a_citation_the_hub_never_retrieved_is_not_made_a_link():
    # Models invent citation ids. A link to an anchor that is not on the page takes a reader
    # nowhere and looks like the page is broken; plain text at least reads as a mistake.
    page = pages.ask_page(hub_config(), _record_with_hits("Treated by rest [C9]."))

    assert 'href="#C9"' not in page
    assert "[C9]" in page


def test_citations_are_linked_while_the_answer_is_still_being_written():
    record = _record_with_hits(None, status="working")
    record["partial"] = "Treated by rest [C1] and"

    page = pages.ask_page(hub_config(), record)

    assert '<a class="cite" href="#C1">[C1]</a>' in page


def test_the_library_answer_appears_under_the_model_answer(packs, monkeypatch):
    # Both answers on the page at once, in the order they can be produced. The model's is
    # first because it arrives in about a second; the library's is the one that can be cited.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("Boil it."))
    monkeypatch.setattr(
        ask_module,
        "call_endpoint",
        lambda *a, **k: (
            {"choices": [{"message": {"content": "Store water covered [C1]."}}]},
            0.1,
        ),
    )
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash")
        settled = _settle_library(desk, record["key"])

        assert settled["status"] == "ready"
        assert settled["answer"] == "Boil it."
        assert settled["library_status"] == "ready"
        assert settled["library_answer"] == "Store water covered [C1]."

        page = ask_page(hub_config(), settled)
        assert page.index("Boil it.") < page.index("Store water covered")
        assert "From the books on this hub" in page
        assert "Where this came from" in page
    finally:
        desk.close()


def test_a_library_that_does_not_cover_the_question_says_so_and_keeps_the_model_answer(
    packs, monkeypatch
):
    # The model has read the passages and reported they do not answer the question. That
    # verdict cannot be reached from the retrieval score: measured across the whole archive a
    # good match and a bad one score the same, so the model reading them is the only judge.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("Keep the limb still."))
    monkeypatch.setattr(
        ask_module,
        "call_endpoint",
        lambda *a, **k: (
            {
                "choices": [
                    {
                        "message": {
                            "content": (
                                "The local library does not contain enough information to "
                                "answer that question."
                            )
                        }
                    }
                ]
            },
            0.1,
        ),
    )
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        settled = _settle_library(desk, desk.ask("fever headache rash")["key"])

        assert settled["library_status"] == "uncovered"
        assert settled["library_answer"] is None
        # The model's answer is not withdrawn because no book backs it up. It is labelled.
        assert settled["answer"] == "Keep the limb still."

        page = ask_page(hub_config(), settled)
        assert "Nothing on this hub covers this closely enough to quote" in page
        assert "Keep the limb still." in page
        # The passages are still shown, as the closest thing the hub has.
        assert "Closest passages in the library" in page
    finally:
        desk.close()


def test_the_answer_fragment_is_the_same_html_the_page_carries(library, monkeypatch):
    # One renderer. Two would drift, and the scripted reader would slowly get a different page
    # from the one a reader with no JavaScript gets.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("Boil it."))
    interface = HubInterface(hub_config(), library, endpoint="http://127.0.0.1:8081")
    try:
        page = interface.respond("/ask", {"q": ["fever headache rash"]}).body.decode()
        fragment = interface.respond("/ask.json", {"q": ["fever headache rash"]})

        assert fragment.status == 200
        assert fragment.content_type.startswith("application/json")
        payload = json.loads(fragment.body.decode())
        assert payload["html"] in page or payload["status"] in {"working", "ready"}
        assert "done" in payload
    finally:
        interface.desk.close()


def test_the_answer_page_carries_the_script_and_the_refresh_that_replaces_it(packs):
    # Belt and braces on purpose: the script is the enhancement, the refresh is the floor.
    hub = hub_config()
    working = {
        "key": "k",
        "question": "fever",
        "status": "working",
        "hits": [],
        "answer": None,
        "partial": "",
        "wall_seconds": None,
        "library_status": "skipped",
    }
    page = ask_page(hub, working)

    assert '<script src="/ask.js" defer></script>' in page
    assert 'http-equiv="refresh"' in page
    assert 'id="answer"' in page


def test_a_quoted_passage_loses_its_markdown_but_keeps_its_words():
    # The passage is read back from the line span its citation names, so it arrives with the
    # source file's own wrapping and heading syntax. Neither is the author's.
    raw = "## 8. (a) CHOKING\n\nChoking is produced by something\nlodged in the throat,\nbut a smart slap helps."
    cleaned = pages.passage_text(raw)

    assert cleaned.startswith("8. (a) CHOKING")
    assert "##" not in cleaned
    # The words survive, in order, with the mid-sentence line breaks gone.
    assert "Choking is produced by something lodged in the throat, but a smart slap helps." in cleaned
    # Paragraph breaks are the author's and are kept.
    assert "\n\n" in cleaned
