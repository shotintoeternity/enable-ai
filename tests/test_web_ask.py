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

from villagewell_content.index import build_index
from villagewell_web import ask as ask_module
from villagewell_web.ask import MAX_REMEMBERED, AnswerDesk, open_indexes
from villagewell_web import pages
from villagewell_web.pages import ask_page
from villagewell_web.server import HubInterface, hub_config
from villagewell_web.words import WORDS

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
    from villagewell_web.library import load_packs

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
            assert WORDS["en"]["{0}_none".format(kind)] in body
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
        assert WORDS["en"]["not_searchable"] in interface.respond(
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


def test_a_citation_in_the_grounded_answer_links_to_the_passage_it_claims():
    # The marker is where a reader doubts the answer, so it is where the source has to be
    # one tap away rather than a scroll and a hunt.
    record = _record_with_hits(None)
    record["library_status"] = "ready"
    record["library_answer"] = "Treated by rest [C1]."

    page = pages.ask_page(hub_config(), record)

    assert '<a class="cite" href="#C1">[C1]</a>' in page
    assert '<li id="C1">' in page


def test_a_citation_in_the_unsourced_answer_is_never_a_link():
    """The label over this answer says no book here says it, and that has to be true of the
    markup and not only of the sentence.

    This is the direct pass. It is asked with no passages in front of it, so there is nothing
    it could legitimately cite; `direct_request_body` tells the model not to invent citations,
    which is an instruction rather than a guarantee. A model that writes `[C1]` anyway would
    otherwise get a working link to a passage directly under the label denying it. Plain text
    reads as the model's mistake; a live link would read as the hub's claim.
    """
    record = _record_with_hits("Treated by rest [C1].")
    record["library_status"] = "skipped"

    page = pages.ask_page(hub_config(), record)

    assert '<a class="cite" href="#C1">' not in page
    assert "[C1]" in page
    # The passages themselves are never hidden -- only the claim to have quoted them.
    assert '<li id="C1">' in page


def test_a_citation_the_hub_never_retrieved_is_not_made_a_link():
    # Models invent citation ids. A link to an anchor that is not on the page takes a reader
    # nowhere and looks like the page is broken; plain text at least reads as a mistake.
    page = pages.ask_page(hub_config(), _record_with_hits("Treated by rest [C9]."))

    assert 'href="#C9"' not in page
    assert "[C9]" in page


def test_citations_are_linked_while_the_grounded_answer_is_still_being_written():
    record = _record_with_hits(None, status="working")
    record["library_status"] = "ready"
    record["library_answer"] = "Treated by rest [C1] and"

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
        assert WORDS["en"]["uncovered"] in page
        assert "Keep the limb still." in page
        # The passages are still shown, as the closest thing the hub has.
        assert WORDS["en"]["closest"] in page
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


def test_a_passage_does_not_repeat_the_section_name_printed_above_it():
    """The citation prints the section it came from in the line above the quote, and a passage
    that starts at the top of that section starts with its heading -- so a reader was shown
    *Clean Water* and then *Clean Water* again, on every citation on every answer page."""
    raw = "## Clean Water\n\nA household should store water\nin a covered container."

    assert pages.passage_text(raw, "Clean Water") == (
        "A household should store water in a covered container."
    )
    # Case and surrounding space are not the difference between the same words and different
    # ones.
    assert pages.passage_text(raw, "  clean water ") .startswith("A household")


def test_a_heading_that_says_something_the_label_does_not_is_kept():
    """This is a deduplication, not an edit. Anything the line above does not already say is
    the passage telling the reader something, and it stays."""
    raw = "## Clean Water\n\nBody."

    # A different section, no section at all, or a heading further down: all kept.
    assert "Clean Water" in pages.passage_text(raw, "Chapter I")
    assert "Clean Water" in pages.passage_text(raw, None)
    assert "Clean Water" in pages.passage_text("Intro.\n\n## Clean Water\n\nBody.", "Clean Water")
    # A plain paragraph that happens to read like the section name was never a heading.
    assert pages.passage_text("Clean Water\n\nBody.", "Clean Water").startswith("Clean Water")


def test_a_passage_that_is_only_its_heading_is_not_emptied():
    """A citation with an empty quote under it reads as a hub that has broken. Saying the
    section name twice is the better of the two."""
    assert pages.passage_text("## Clean Water", "Clean Water") == "Clean Water"


def test_the_section_name_appears_once_on_a_rendered_answer_page():
    record = _record_with_hits(None)
    record["hits"][0]["text"] = "## Chapter I\n\nKeep the limb still."
    record["library_status"] = "ready"
    record["library_answer"] = "Keep it still [C1]."

    page = pages.ask_page(hub_config(), record)

    assert page.count("Chapter I") == 1
    assert "Keep the limb still." in page


# -- follow-up questions ---------------------------------------------------------------
#
# A conversation on this hardware is a question about the prompt rather than about the
# plumbing. Every turn is re-read from scratch at the machine's prompt rate, so what is
# carried, what is left out and what is dropped when a thread gets long are the decisions
# worth pinning down here. See docs/WEB_INTERFACE.md and measurements/wp5-follow-up/.


def _bodies(store):
    """A stand-in for `stream_endpoint` that keeps the request bodies it was given."""

    def stream(base_url, body, timeout=None):
        store.append(body)
        yield "An answer."

    return stream


def _grounded(store, text="From the books [C1]."):
    def call(base_url, body, timeout=None):
        store.append(body)
        return {"choices": [{"message": {"content": text}}]}, 0.1

    return call


def _answered(desk, question, after=None, on=None):
    record = desk.ask(question, after=after, on=on)
    return _settle_library(desk, record["key"])


def test_a_follow_up_carries_the_earlier_turn_into_the_model(packs, monkeypatch):
    """The whole feature in one test: the second question is asked with the first behind it."""
    direct = []
    monkeypatch.setattr(ask_module, "stream_endpoint", _bodies(direct))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(desk, "fever headache rash")
        second = _answered(desk, "what about for a child", after=first["key"], on="model")

        assert second["key"] != first["key"]
        assert second["following"] == "model"
        assert [turn["question"] for turn in second["thread"]] == ["fever headache rash"]

        roles = [message["role"] for message in direct[-1]["messages"]]
        assert roles == ["system", "user", "assistant", "user"]
        assert direct[-1]["messages"][1]["content"] == "fever headache rash"
        assert direct[-1]["messages"][2]["content"] == "An answer."
        assert direct[-1]["messages"][3]["content"] == "what about for a child"
    finally:
        desk.close()


def test_a_follow_up_does_not_go_near_the_books(packs, monkeypatch):
    """The books are searched for a question a reader asked, and for nothing else.

    Before 17 August 2026 a follow-up was answered by searching the whole conversation --
    "how do you treat a snake bite" plus "what about for a child" -- which is the hub inventing
    search terms on a reader's behalf and never showing them. That is a search feature hiding
    inside an answer, and it was taken out at the owner's direction.
    """
    grounded = []
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("An answer."))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded(grounded))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(desk, "fever headache rash")
        second = _answered(desk, "what about for a child", after=first["key"], on="model")

        assert first["hits"], "a first question still searches the library"
        assert len(grounded) == 1, "the first question ran a grounded pass and the follow-up did not"

        assert second["retrieval_query"] is None
        assert second["hits"] == []
        assert second["library_status"] == "skipped"
        # The page says where the answer came from with the label it puts on every unsourced
        # answer, and says nothing else about it: there is no books section to explain away.
        page = ask_page(hub_config(), second)
        assert WORDS["en"]["from_model"] in page
        assert WORDS["en"]["from_books"] not in page
    finally:
        desk.close()


def test_a_forgotten_follow_up_is_a_new_question_and_does_search(packs, monkeypatch):
    # The rule is about follow-ups, not about the words. A question the hub answers as a new
    # one is a new one, and a new one is what the books are for.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("An answer."))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("fever headache rash", after="0123456789abcdef", on="model")

        assert record["forgotten"] is True
        assert record["retrieval_query"] == "fever headache rash"
        assert record["hits"]
    finally:
        desk.close()


def test_reloading_a_follow_up_does_not_start_a_second_answer(packs, monkeypatch):
    # The scriptless path reloads this page every four seconds and the scripted one polls it
    # every second. A thread that re-asked the model on each of those would be unusable.
    direct = []
    monkeypatch.setattr(ask_module, "stream_endpoint", _bodies(direct))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(desk, "fever headache rash")
        second = _answered(desk, "what about for a child", after=first["key"], on="model")
        for _ in range(5):
            again = desk.ask("What About For A Child ", after=first["key"], on="model")

        assert again["key"] == second["key"]
        assert len(direct) == 2
    finally:
        desk.close()


def test_the_same_words_in_two_conversations_are_two_records(packs, monkeypatch):
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("An answer."))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(desk, "fever headache rash")
        following_model = desk.ask("what about for a child", after=first["key"], on="model")
        following_books = desk.ask("what about for a child", after=first["key"], on="books")
        fresh = desk.ask("what about for a child")

        keys = {following_model["key"], following_books["key"], fresh["key"]}
        assert len(keys) == 3, "the turn a question follows is part of what it is"
    finally:
        desk.close()


def test_a_thread_outlives_the_turn_it_was_built_from(packs, monkeypatch):
    # Records are evicted oldest-first, and the oldest record in a long conversation is that
    # conversation's own first turn. The history is copied into the follow-up when it is asked,
    # so losing the parent cannot cut the thread out from under a reader still reading it.
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("An answer."))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(desk, "fever headache rash")
        second = _answered(desk, "what about for a child", after=first["key"], on="model")

        with desk._lock:
            del desk._records[first["key"]]

        again = desk.ask("what about for a child", after=first["key"], on="model")
        assert again["key"] == second["key"]
        assert [turn["question"] for turn in again["thread"]] == ["fever headache rash"]
        assert "fever headache rash" in ask_page(hub_config(), again)
    finally:
        desk.close()


def test_a_follow_up_to_something_the_hub_has_forgotten_is_answered_and_says_so(
    packs, monkeypatch
):
    monkeypatch.setattr(ask_module, "stream_endpoint", _streams("An answer."))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    desk = AnswerDesk(open_indexes(packs), endpoint="http://127.0.0.1:8081")
    try:
        record = desk.ask("what about for a child", after="0123456789abcdef", on="model")

        assert record["forgotten"] is True
        assert record["thread"] == []
        # Answered rather than refused: a hub that has forgotten the earlier turn has not
        # forgotten how to answer a question.
        assert record["status"] in {"working", "ready"}
        assert "no longer has the answer you were following" in ask_page(hub_config(), record)
    finally:
        desk.close()


def test_a_conversation_is_trimmed_oldest_first_and_keeps_the_newest_turn_whole():
    # The limit is on the wait, not on the context window: every turn is re-read at the
    # machine's prompt rate before the next word appears.
    thread = [
        {"question": "q1", "answer": "a" * 3000},
        {"question": "q2", "answer": "b" * 3000},
    ]

    kept = ask_module.trim_thread(thread)
    assert [turn["question"] for turn in kept] == ["q2"]

    # A single turn over budget on its own is still kept. A follow-up with the thing it is
    # following removed from it is not a follow-up.
    assert ask_module.trim_thread([{"question": "q", "answer": "c" * 9000}])


def test_the_follow_up_box_appears_once_the_answer_is_written():
    # Not only once the books are searched too, which takes minutes (asked for on
    # 23 December 2026). `ask.js` holds the page still while someone types in it.
    hub = hub_config()
    record = _record_with_hits("Rest and water.", status="working")
    record["answer"] = ""
    assert WORDS["en"]["follow_up"] not in pages.ask_page(hub, record)

    record = _record_with_hits("Rest and water.", status="ready")
    record["library_status"] = "working"
    assert WORDS["en"]["follow_up"] in pages.ask_page(hub, record)

    record["library_status"] = "ready"
    record["library_answer"] = "Rest and water [C1]."
    page = pages.ask_page(hub, record)

    # **One box**, continuing one conversation. There were two -- one under each answer --
    # which made a fork out of every reply, and the books one offered something the hub does
    # not do: a follow-up never searches the books.
    assert page.count('class="ask followup"') == 1
    assert WORDS["en"]["follow_up"] in page
    assert '<input type="hidden" name="after" value="k">' in page
    assert '<input type="hidden" name="on" value="model">' in page
    assert 'name="on" value="books"' not in page
    # And the hub says what it does with a conversation, where one is about to be started.
    assert WORDS["en"]["keeping"].format(MAX_REMEMBERED) in page


def test_the_page_says_which_of_the_two_answers_a_follow_up_continues():
    record = _record_with_hits("A newer answer.", status="ready")
    record["library_status"] = "skipped"
    record["thread"] = [
        {
            "question": "how do you treat a snake bite",
            "answer": "Keep the limb still.",
            "on": "books",
            "url": "/ask?q=how+do+you+treat+a+snake+bite",
        }
    ]
    record["following"] = "books"

    page = pages.ask_page(hub_config(), record)

    assert WORDS["en"]["earlier"] in page
    assert WORDS["en"]["followed_books"] in page
    assert "Keep the limb still." in page
    # The earlier turn is a page of its own, and going back to it is one tap.
    assert 'href="/ask?q=how+do+you+treat+a+snake+bite"' in page


def test_an_earlier_answer_is_escaped_like_any_other_model_output():
    record = _record_with_hits("Fine.", status="ready")
    record["library_status"] = "skipped"
    record["thread"] = [
        {"question": "<b>q</b>", "answer": "<script>alert(1)</script>", "on": "model"}
    ]

    page = pages.ask_page(hub_config(), record)

    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_a_thread_is_a_url_that_both_the_page_and_the_poller_resolve(library, monkeypatch):
    # The scripted reader polls the fragment while the unscripted one reloads the page. If
    # those two resolved to different records, a conversation would vanish the moment a
    # browser ran a script -- and the model would be asked twice.
    direct = []
    monkeypatch.setattr(ask_module, "stream_endpoint", _bodies(direct))
    monkeypatch.setattr(ask_module, "call_endpoint", _grounded([]))
    interface = HubInterface(hub_config(), library, endpoint="http://127.0.0.1:8081")
    try:
        first = _answered(interface.desk, "fever headache rash")
        query = {"q": ["what about for a child"], "after": [first["key"]], "on": ["model"]}

        page = interface.respond("/ask", query).body.decode()
        fragment = json.loads(interface.respond("/ask.json", query).body.decode())

        assert "Earlier in this conversation" in page
        assert fragment["status"] in {"working", "ready"}
        assert len(direct) == 2, "the page and the poller are the same question"

        # And the address a follow-up form produces is the one that record answers to.
        record = interface.desk.get(
            ask_module.question_key("what about for a child", after=first["key"], on="model")
        )
        assert record["url"] == ask_module.ask_url(
            "what about for a child", after=first["key"], on="model"
        )
        assert "after={0}".format(first["key"]) in record["url"]
    finally:
        interface.desk.close()


# -- what a model writes, rendered -----------------------------------------------------


def test_a_models_markdown_is_rendered_rather_than_printed():
    # Models answer in Markdown: headings, bold runs and numbered steps. Printing that
    # verbatim shows a reader the model's transport instead of its answer.
    answer = (
        "### For a child\n\n"
        "The same principles apply, with **less pressure**:\n\n"
        "1. Keep the child still.\n"
        "2. Call for help.\n\n"
        "- Do not cut the wound\n"
        "- Do not apply ice\n\n"
        "Use `pressure immobilisation` if you are trained [C1]."
    )

    html = pages._paragraphs(answer, cited={"C1"})

    assert "<h3>For a child</h3>" in html
    assert "<strong>less pressure</strong>" in html
    assert html.count("<ol>") == 1 and html.count("<li>Keep the child still.</li>") == 1
    assert html.count("<ul>") == 1 and "<li>Do not apply ice</li>" in html
    assert "<code>pressure immobilisation</code>" in html
    assert '<a class="cite" href="#C1">[C1]</a>' in html
    # Nothing of the syntax survives into the reading column.
    assert "###" not in html and "**" not in html


def test_markdown_rendering_escapes_before_it_formats():
    html = pages._paragraphs("**<script>alert(1)</script>** and <b>x</b>")

    assert "<script>" not in html
    assert "<b>x</b>" not in html
    assert "&lt;script&gt;" in html
    # The bold run around the escaped text is still the page's own markup.
    assert "<strong>&lt;script&gt;" in html


def test_a_half_written_answer_does_not_turn_bold_halfway():
    # The page renders four times a second while the model types. An unclosed marker has to
    # stay text until its pair arrives, or the rest of the answer changes weight mid-word.
    html = pages._paragraphs("Keep the limb still. **Do not")

    assert "<strong>" not in html
    assert "**Do not" in html


def test_a_numbered_list_survives_the_blank_lines_a_model_puts_between_steps():
    # Models put a blank line between numbered steps as often as not. Treating that as the end
    # of the list would turn six steps into six lists of one.
    html = pages._paragraphs("1. First\n\n2. Second\n\n3. Third")

    assert html.count("<ol>") == 1
    assert html.count("<li>") == 3


def test_a_paragraph_after_a_list_is_a_paragraph_again():
    html = pages._paragraphs("- one\n- two\n\nThat is all.")

    assert html.index("</ul>") < html.index("<p>That is all.</p>")


def test_the_waiting_reload_is_only_for_readers_without_script():
    """A meta refresh is acted on when parsed, and removing the element afterwards does not
    cancel the navigation it scheduled. `ask.js` had been removing it and claiming otherwise,
    so every answer page hard-reloaded every four seconds with or without script, for as long
    as the grounded pass ran -- minutes, over the whole archive -- throwing away whatever the
    reader had typed each time.

    `<noscript>` is the fix, and it is the thing worth asserting: the tag existing is not the
    same as the tag being scoped to the readers it is for.
    """
    record = _record_with_hits(None, status="working")
    record["library_status"] = "working"

    page = pages.ask_page(hub_config(), record)

    assert '<noscript><meta http-equiv="refresh"' in page
    # And exactly one, so nothing outside the noscript is scheduling a reload.
    assert page.count('http-equiv="refresh"') == 1


def test_the_reload_backs_off_once_there_is_something_to_read():
    """Four seconds while there are no words yet costs a reader nothing. Once the answer is on
    the page and only the books' pass is outstanding, every reload is an interruption to
    somebody who is reading."""
    writing = _record_with_hits(None, status="working")
    writing["library_status"] = "working"
    assert 'content="4"' in pages.ask_page(hub_config(), writing)

    written = _record_with_hits("Boil it for one minute.", status="ready")
    written["library_status"] = "working"
    assert 'content="20"' in pages.ask_page(hub_config(), written)

    done = _record_with_hits("Boil it for one minute.", status="ready")
    done["library_status"] = "ready"
    done["library_answer"] = "Boil it [C1]."
    assert 'http-equiv="refresh"' not in pages.ask_page(hub_config(), done)
