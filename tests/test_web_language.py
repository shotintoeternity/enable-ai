"""The language a reader picks, and how far it carries.

The dropdown translates **the interface**: the question the front page asks, the button under
the box, the four questions a reader can tap, and the shelves in the navigation. It does not
change what language a model answers in -- that is a change to a prompt and a measurement of
whether the model obeys it, and it is its own row in `TASKS.md`.

What is worth testing is not the translations themselves, which are a table, but the plumbing
around them: that a choice survives every way a reader can move through the interface, that a
page in Arabic is laid out right to left, and that a `lang` nobody recognises is answered with
English rather than with an error.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from villagewell_web.pages import EXAMPLE_QUESTIONS, welcome_page
from villagewell_web.server import HubInterface, hub_config
from villagewell_web.more_languages import CORE
from villagewell_web.words import (
    from_typed_text,
    DEFAULT_LANGUAGE,
    FULL_LANGUAGES,
    LANGUAGES,
    WORDS,
    Words,
)

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "examples/content-packs"


@pytest.fixture
def interface():
    return HubInterface(hub_config(), PACKS)


def _page(interface, path, **query):
    response = interface.respond(path, {key: [value] for key, value in query.items()})
    return response.body.decode("utf-8")


def test_the_front_page_is_english_until_somebody_says_otherwise(interface):
    page = _page(interface, "/")

    assert '<html lang="en" dir="ltr">' in page
    assert "What do you want to know?" in page
    # An English hub's addresses are exactly what they were before any of this existed.
    assert "?lang=" not in page
    assert "&amp;lang=" not in page


def test_the_dropdown_offers_every_language_in_its_own_script(interface):
    page = _page(interface, "/")

    for language in LANGUAGES:
        assert language["endonym"] in page
    # Never the English name of a language: a reader who cannot read the interface cannot read
    # "Arabic" either.
    assert "Arabic" not in page
    assert "Swahili" not in page


def test_picking_a_language_changes_the_words_the_page_asks_with(interface):
    page = _page(interface, "/", lang="sw")

    assert '<html lang="sw" dir="ltr">' in page
    assert "Unataka kujua nini?" in page
    assert "What do you want to know?" not in page


def test_the_shelves_are_translated_too(interface):
    page = _page(interface, "/", lang="es")

    for word in ("Libros", "Música", "Cine"):
        assert "{0}\n        </a>".format(word) in page


def test_a_right_to_left_language_lays_the_page_out_right_to_left(interface):
    page = _page(interface, "/", lang="ar")

    assert '<html lang="ar" dir="rtl">' in page
    assert "ماذا تريد أن تعرف؟" in page


def test_a_language_nobody_recognises_is_answered_in_english(interface):
    """`lang` is whatever arrived over the network. The only sane answer to a bad one is the
    page a reader would have got without it."""
    for bad in ("xx", "", "../../etc/passwd", "<script>", "EN-GB-oed"):
        page = _page(interface, "/", lang=bad)
        assert '<html lang="en" dir="ltr">' in page
        assert "What do you want to know?" in page


def test_the_choice_is_carried_by_every_link_on_the_page(interface):
    page = _page(interface, "/", lang="fr")

    for href in ("/library?lang=fr", "/music?lang=fr", "/film?lang=fr"):
        assert 'href="{0}"'.format(href) in page


def test_the_choice_survives_asking_a_question(interface):
    """A GET form replaces the whole query string, so the language has to be a field in it."""
    page = _page(interface, "/", lang="hi")

    assert '<input type="hidden" name="lang" value="hi">' in page


def test_the_choice_survives_a_page_that_is_not_translated_yet(interface):
    """`/search` is the one page a reader can reach whose own words are still English. The
    navigation, the document's language and the direction are every page's, and they have to
    follow the reader onto it anyway."""
    page = _page(interface, "/library", lang="ur")

    assert '<html lang="ur" dir="rtl">' in page
    assert 'href="/?lang=ur"' in page  # the home button
    assert 'value="ur"' in page  # the search box on that page keeps it too


def test_the_tappable_questions_are_translated_and_keep_the_language(interface):
    page = _page(interface, "/", lang="pt")

    assert "Por que o pão cresce?" in page
    assert "Why does bread rise?" not in page
    assert "&amp;lang=pt" in page


def test_the_answer_page_keeps_the_language_it_was_asked_in(interface):
    page = _page(interface, "/ask", q="fever headache rash", lang="ru")

    assert '<html lang="ru" dir="ltr">' in page
    assert 'href="/?lang=ru"' in page  # the home button


def test_the_dropdown_needs_no_javascript(interface):
    """A select that only works when a script submits it would be the one control on this hub
    a reader without scripting could not use."""
    page = _page(interface, "/", lang="id")

    picker = page[page.index('<form class="pick"') : page.index("</form>")]
    assert 'method="get"' in picker
    assert '<button type="submit">' in picker


def test_the_dropdown_is_on_every_page(interface):
    """It used to be on the front page alone, because a GET form on a page whose address
    carries a question would throw that question away -- unless it copied every parameter the
    page arrived with, which is four hidden fields and is now what it does.

    What that cost while nobody wrote them: a reader who landed on an answer in a language they
    could not read had to go back to the front page and start over. With fifty-eight languages
    that is the difference between the interface being translated and the translation being
    reachable."""
    for path in ("/", "/library", "/catalogue", "/music", "/nowhere", "/ask", "/search"):
        assert '<form class="pick"' in _page(interface, path), path


def test_changing_language_keeps_the_reader_where_they_are(interface):
    """A GET form replaces the whole query string. Without the hidden fields, changing language
    on an answer submits the reader back to an empty page and loses the question."""
    page = _page(
        interface, "/ask", q="how do I boil water", after="abc", on="model", lang="sw"
    )
    picker = page[page.index('<form class="pick"') : page.index("</form>")]

    assert 'action="/ask"' in picker
    assert '<input type="hidden" name="q" value="how do I boil water">' in picker
    assert '<input type="hidden" name="after" value="abc">' in picker
    assert '<input type="hidden" name="on" value="model">' in picker
    # The select is the field that carries the language; a hidden copy would fight it.
    assert 'name="lang" value=' not in picker


def test_every_fully_translated_language_has_every_string(interface):
    """A missing string falls back to English rather than to a blank, but a table that is
    missing one is a translation somebody forgot rather than one somebody decided against."""
    expected = set(WORDS[DEFAULT_LANGUAGE])
    for language in FULL_LANGUAGES:
        assert set(WORDS[language["code"]]) == expected, language["code"]
        assert len(WORDS[language["code"]]["questions"]) == len(EXAMPLE_QUESTIONS)


def test_every_other_language_carries_the_whole_core(interface):
    """The core is the words a reader touches. A language that carries it is usable; what it
    does not carry falls back to English, which is what the fallback was built for.

    The check that matters is that no core language is missing part of the core -- a half-done
    row is somebody's oversight, and it is the licence field labels behind a fold that are
    meant to be English, not the button under the question box."""
    core_keys = set()
    for table in CORE.values():
        core_keys |= set(table)
    # Every core key has to exist in English too, or it falls back to nothing.
    assert core_keys <= set(WORDS[DEFAULT_LANGUAGE])

    for code, table in CORE.items():
        assert set(table) == core_keys, code
        assert len(table["questions"]) == len(EXAMPLE_QUESTIONS), code


def test_the_interface_is_offered_in_far_more_languages_than_the_model_writes(interface):
    """The point of the two tiers. Reading the interface and having the model write prose are
    different promises, and the first is the one that decides whether somebody can use the hub
    at all."""
    writes_well = [l for l in LANGUAGES if l["answers"] == "measured"]

    assert len(LANGUAGES) > 40
    assert len(writes_well) < len(LANGUAGES) / 4


def test_a_missing_string_falls_back_to_english_rather_than_to_nothing(monkeypatch):
    """A reader can work around a word they cannot read. They cannot work around a button with
    nothing written on it."""
    monkeypatch.setitem(WORDS, "sw", {"heading": "Unataka kujua nini?"})

    page = welcome_page(hub_config(), words=Words("sw"))

    assert "Unataka kujua nini?" in page
    assert "Books" in page


def test_the_language_is_never_stored_on_the_reader_s_device(interface):
    """No cookie and no session: the same rule a conversation is held to here."""
    response = interface.respond("/", {"lang": ["ar"]}, client="10.0.0.5")

    assert "Set-Cookie" not in response.headers


def test_every_language_of_the_front_page_is_a_path_the_hub_says_it_serves(interface):
    """The external-origin check walks this list, so a language missing from it is a page
    nobody ever checks."""
    served = interface.served_paths()
    for language in LANGUAGES:
        if language["code"] == DEFAULT_LANGUAGE:
            continue
        assert "/?lang={0}".format(language["code"]) in served


# -- Every page a reader walks through, not only the front one ---------------------------
#
# The rows below are the ones that were false until 19 August 2026: a reader who picked
# Kiswahili got a Kiswahili front page, tapped a Kiswahili question, and landed on an English
# answer. The mechanism was never the problem -- the strings were in the markup instead of in
# the table -- so what is worth testing is that they are all out of the markup and that nothing
# puts one back.

SPEC = importlib.util.spec_from_file_location(
    "validate_reader_path", ROOT / "scripts/validate_reader_path.py"
)
reader_path = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reader_path
SPEC.loader.exec_module(reader_path)


def test_no_page_on_the_reader_s_path_is_still_written_in_english(interface):
    """The check that says this work is finished, and it is a diff rather than a list.

    Two renders of one page, English and Kiswahili: Kiswahili is written in the Latin alphabet
    and shares no vocabulary with English, so a sentence that comes out identical in both is a
    string still sitting in the markup. A hand-written list of what to translate is how a
    string gets missed; this cannot miss one.
    """
    for name, _note, render in reader_path.pages(interface, reader_path.QUESTION):
        if name not in reader_path.MUST_BE_TRANSLATED:
            continue
        left = reader_path.read(render("en"))
        right = reader_path.read(render("sw"))
        assert reader_path.untranslated(left, right) == [], name


def test_the_answer_page_speaks_the_language_it_was_asked_in(interface):
    page = _page(interface, "/ask", q="how do I make drinking water safe", lang="sw")

    assert '<html lang="sw" dir="ltr">' in page
    # No model is attached here, so there is no answer to follow up on and no box. What the
    # page does carry is the way out into the books, and it carries it in Kiswahili.
    assert WORDS["sw"]["look_in_books"] in page
    assert WORDS["en"]["look_in_books"] not in page


def test_the_fragment_the_script_swaps_in_is_in_the_reader_s_language(interface):
    """`ask.js` replaces the answer region once a second. A fragment that came back in English
    would put the page back into English one second after it loaded."""
    response = interface.respond(
        "/ask.json", {"q": ["how do I make drinking water safe"], "lang": ["sw"]}
    )
    payload = json.loads(response.body.decode("utf-8"))

    assert WORDS["sw"]["found_passages"] in payload["html"]
    assert WORDS["en"]["found_passages"] not in payload["html"]


def test_a_reader_is_never_asked_to_know_what_a_model_is(interface):
    """The word names a piece of machinery. What a reader has to understand is not that a
    machine wrote a paragraph -- it is which of the two answers a book on this hub backs up."""
    for name in ("from_model", "uncovered", "uncovered_rest", "no_model", "no_model_rest",
                 "no_source", "refusal_why", "failed", "failed_rest", "interrupted",
                 "follow_answer", "followed_answer", "followed_books"):
        assert "model" not in WORDS["en"][name].lower(), name


def test_the_two_things_a_turn_can_have_followed_never_read_the_same():
    """A thread turn's `<summary>` says which answer it continued, and an address bookmarked
    before the one-box change still carries `on=books`. Two summaries reading identically
    would tell a reader nothing."""
    for language in FULL_LANGUAGES:
        words = WORDS[language["code"]]
        assert words["followed_answer"] != words["followed_books"], language["code"]


def test_a_follow_up_names_the_answer_it_continues_and_not_the_thing_behind_it():
    """A follow-up continues an *answer*. The box that read *Ask more about what the books
    say* is gone with the fork it was half of -- a follow-up never goes near the books -- and
    what is left names the answer above it and nothing else. The English string is checked
    literally because it is the one every translation was written from."""
    assert WORDS["en"]["follow_answer"] == "Ask more about this answer"
    assert WORDS["en"]["followed_books"] == "Following what the books said"
    for language in FULL_LANGUAGES:
        assert WORDS[language["code"]]["follow_answer"], language["code"]


def test_what_the_hub_keeps_says_both_the_count_and_the_power_cycle():
    """A hub forgets a thread when it is switched off *and* after the last few questions from
    anybody. A sentence with only the second half is a comfort that is not true."""
    for language in FULL_LANGUAGES:
        assert "{0}" in WORDS[language["code"]]["keeping"], language["code"]


def test_every_page_a_reader_walks_through_is_inside_its_budget(interface):
    """The guard, run as a test as well as a make target, because a check nobody runs is a
    check that fails silently the week after it is written."""
    assert reader_path.check(interface) == []


def test_no_page_is_exempt_from_being_translated():
    """`/search` was exempt from 19 to 23 August 2026, written down rather than tolerated
    quietly, because it is the page for a reader who wants to hold the words themselves and it
    went last. It is translated now, and an exemption that comes back should have to be argued
    for here rather than added to a tuple."""
    assert set(reader_path.MUST_BE_TRANSLATED) == set(reader_path.CEILINGS)


# -- the answer's language, not just the interface's --------------------------------------

def test_the_model_is_told_which_language_to_answer_in():
    """Picking a language used to change the hub's words and nothing else, so a reader who
    asked in Kiswahili got a Kiswahili page around an English answer."""
    from villagewell_content.answer import direct_request_body, request_body

    retrieval = {"hits": []}
    for code, name in (("sw", "Swahili"), ("ar", "Arabic"), ("bn", "Bengali")):
        direct = direct_request_body("q", "m", language=code)["messages"][0]["content"]
        grounded = request_body("q", retrieval, "m", language=code)["messages"][0]["content"]
        assert name in direct, code
        assert name in grounded, code


def test_english_adds_no_instruction_because_it_is_what_the_prompts_were_measured_in():
    from villagewell_content.answer import direct_request_body

    plain = direct_request_body("q", "m")["messages"][0]["content"]
    english = direct_request_body("q", "m", language="en")["messages"][0]["content"]

    assert plain == english
    assert "Write your entire answer in" not in english


def test_two_readers_in_two_languages_do_not_share_one_answer():
    """A record holds a written answer and is handed to everyone who asks those words. Without
    the language in the key, whoever asked first decides what language everyone else gets."""
    from villagewell_web.ask import question_key

    assert question_key("how do I boil water", language="sw") != question_key(
        "how do I boil water", language="ar"
    )
    # English normalises to no language at all, so its keys are what they always were and a
    # bare desk.ask() shares a record with an English request rather than splitting from it.
    assert question_key("how do I boil water") == question_key(
        "how do I boil water", language="en"
    )


def test_the_library_refusal_survives_an_answer_that_is_not_in_english():
    """The trap this replaces: `uncovered` was detected by matching an English phrase the
    prompt asked for, so a model answering in Arabic translated its refusal too and *we have
    nothing on this* was shown to a reader as an answer the books support."""
    from villagewell_content.answer import INSUFFICIENT_SENTINEL, says_insufficient

    assert says_insufficient(INSUFFICIENT_SENTINEL)
    assert says_insufficient("INSUFFICIENT_SOURCES\n\nلا توجد معلومات كافية")
    # The sentence the prompt used to ask for still counts, for a model that ignores the token.
    assert says_insufficient("The local library does not contain enough information.")
    assert not says_insufficient("Boil the water for one minute.")


def _from_phone(interface, path, accept_language, **query):
    response = interface.respond(
        path, {key: [value] for key, value in query.items()}, accept_language=accept_language
    )
    return response.body.decode("utf-8")


def test_the_page_opens_in_the_language_the_phone_asks_for(interface):
    page = _from_phone(interface, "/", "sw-TZ,sw;q=0.9,en;q=0.8")

    assert '<html lang="sw"' in page
    assert 'href="/library?lang=sw"' in page


def test_a_phone_asking_for_nothing_on_offer_gets_english(interface):
    for header in (None, "", "*", "xx-YY,zz;q=0.5", "sw;q=0"):
        assert '<html lang="en"' in _from_phone(interface, "/", header), header


def test_the_phone_s_order_of_preference_is_followed(interface):
    assert '<html lang="fr"' in _from_phone(interface, "/", "en;q=0.4, fr;q=0.9, xx")


def test_a_reader_s_own_pick_beats_the_phone_and_sticks(interface):
    """The trap: English is the default, and links used to drop a default language. On a
    Swahili phone that would hand a reader who picked English straight back to Swahili."""
    page = _from_phone(interface, "/", "sw", lang="en")

    assert '<html lang="en"' in page
    assert 'href="/library?lang=en"' in page
    assert '<input type="hidden" name="lang" value="en">' in page


def test_without_a_phone_preference_english_addresses_are_unchanged(interface):
    page = _page(interface, "/", lang="en")

    assert 'href="/library"' in page
    assert "lang=en" not in page


def test_a_question_typed_in_a_script_only_one_language_uses_is_answered_in_it(interface):
    page = _from_phone(interface, "/ask", None, q="น้ำดื่มปลอดภัยไหม")

    assert '<html lang="th"' in page


def test_the_page_and_its_polling_script_agree_on_the_typed_language(interface):
    query = {"q": ["น้ำดื่มปลอดภัยไหม"]}

    assert interface.reading_language(query, "en", "/ask").code == "th"
    assert interface.reading_language(query, "en", "/ask.json").code == "th"


def test_a_script_several_languages_share_changes_nothing(interface):
    # Latin could be thirty of the offered languages and Arabic four, so neither is guessed.
    assert from_typed_text("como hago que el agua sea segura") is None
    assert from_typed_text("كيف أجعل الماء آمنا") is None
    assert from_typed_text("") is None


def test_a_picked_language_is_not_overridden_by_what_is_typed(interface):
    page = _from_phone(interface, "/ask", None, q="น้ำดื่มปลอดภัยไหม", lang="fr")

    assert '<html lang="fr"' in page
