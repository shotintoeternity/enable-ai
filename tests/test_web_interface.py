from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from villagewell_web.library import document_blocks, load_packs, pack_summary, parse_line_span
from villagewell_web.pages import EXAMPLE_QUESTIONS
from villagewell_web.server import PROBE_RESPONSES, HubInterface, hub_config
from villagewell_web.words import WORDS

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "examples/content-packs"
SPEC = importlib.util.spec_from_file_location(
    "validate_no_external_origins", ROOT / "scripts/validate_no_external_origins.py"
)
external_origins = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(external_origins)


@pytest.fixture()
def interface():
    return HubInterface(hub_config(network_name="EXAMPLE-HUB"), LIBRARY)


def _body(response):
    return response.body.decode("utf-8")


def test_the_welcome_page_says_only_its_name_about_itself(interface):
    response = interface.respond("/", {}, host="enable-ai-hub.local", client="10.0.0.2")
    body = _body(response)

    assert response.status == 200
    # The hub's name is in the <title> and beside the mark at the top, and nowhere else.
    assert body.count("The Village Well") == 2

    # Everything the page used to say about itself is gone, at the owner's direction: the
    # network warning, how to come back, the interface version, and the footer that carried
    # the promise about where the bytes come from. docs/WEB_INTERFACE.md records what each was
    # for, so that putting one back is a decision rather than a rediscovery.
    for gone in (
        "No internet on this network",
        "into any browser to come back",
        "Served entirely by this hub",
        "interface 0.1.0",
        "<footer>",
    ):
        assert gone not in body


def test_the_front_page_opens_with_the_question_box(interface):
    # The page is for asking. Anything that arrives above the box is something a reader has to
    # get past before they can do the thing the hub is for.
    body = _body(interface.respond("/", {}, client="10.0.0.2"))

    assert "<h1><label for=\"q\">What do you want to know?</label></h1>" in body
    box = body.index('<form class="ask hero"')
    # The shelves follow the box as picture tiles, and only shelves the hub can open.
    tiles = body.index('<nav class="tiles"')
    assert box < tiles
    for shelf in ("/library", "/film", "/music"):
        assert tiles < body.index('<a href="{0}">'.format(shelf))
    # Only the language pill is above it.
    assert body.index('<form class="pick"') < body.index('<main id="main" class="home">') < box
    # The catalogue is offered nowhere on the page and nowhere in the nav.
    assert "/catalogue" not in body


def test_the_front_page_offers_questions_a_reader_can_tap(interface):
    # A blank box tells a reader who has used a search engine what to do and tells one who has
    # not nothing at all. Each of these is a link that fills the box in and asks.
    body = _body(interface.respond("/", {}, client="10.0.0.2"))

    for question in EXAMPLE_QUESTIONS:
        assert question in body

    for question in EXAMPLE_QUESTIONS:
        asked = interface.respond("/ask", {"q": [question]}, client="10.0.0.2")
        assert asked.status == 200
        assert question in _body(asked)


def test_the_front_page_does_not_open_the_keyboard_over_those_questions(interface):
    # Autofocus would raise the phone's keyboard across the bottom of the screen, which is
    # where the tappable questions are. The reader who most needs them is the one who would
    # lose them.
    body = _body(interface.respond("/", {}, client="10.0.0.2"))

    assert "autofocus" not in body


def test_pages_carry_a_policy_that_forbids_other_origins(interface):
    response = interface.respond("/", {}, client="10.0.0.2")

    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_probe_redirects_to_the_portal_until_the_reader_has_seen_the_page(interface):
    for path in PROBE_RESPONSES:
        response = interface.respond(path, {}, host="connectivitycheck.gstatic.com", client="10.0.0.3")
        assert response.status == 302
        assert response.headers["Location"] == interface.portal_url


def test_probe_reports_success_once_the_reader_has_seen_the_page(interface):
    interface.respond("/", {}, client="10.0.0.4")

    android = interface.respond("/generate_204", {}, client="10.0.0.4")
    apple = interface.respond("/hotspot-detect.html", {}, client="10.0.0.5")

    assert android.status == 204
    # A different device has not seen the page, so its own probe still opens the portal.
    assert apple.status == 302


def test_apple_probe_answers_with_the_body_it_looks_for(interface):
    interface.respond("/", {}, client="10.0.0.6")

    response = interface.respond("/hotspot-detect.html", {}, client="10.0.0.6")

    assert response.status == 200
    assert b"<TITLE>Success</TITLE>" in response.body


def test_captive_portal_api_answers_the_rfc_8908_shape(interface):
    response = interface.respond("/captive-portal", {}, client="10.0.0.7")
    payload = json.loads(_body(response))

    assert response.content_type == "application/captive+json"
    assert payload["captive"] is True
    assert payload["user-portal-url"] == interface.portal_url

    interface.respond("/", {}, client="10.0.0.7")
    settled = json.loads(_body(interface.respond("/captive-portal", {}, client="10.0.0.7")))
    assert settled["captive"] is False


def test_a_request_for_somewhere_else_is_sent_to_the_front_page(interface):
    response = interface.respond("/news/today", {}, host="www.example.com", client="10.0.0.8")

    assert response.status == 302
    assert response.headers["Location"] == interface.portal_url


def test_an_unknown_page_on_the_hub_is_a_real_not_found(interface):
    response = interface.respond("/nowhere", {}, host="enable-ai-hub.local", client="10.0.0.9")

    assert response.status == 404
    assert "Nothing at that address" in _body(response)


def test_portal_arrival_warns_that_the_sign_in_window_closes(interface):
    plain = _body(interface.respond("/", {}, client="10.0.0.10"))
    from_portal = _body(interface.respond("/", {"from": ["portal"]}, client="10.0.0.11"))

    assert "sign-in window" not in plain
    assert "sign-in window" in from_portal


def test_library_page_lists_every_title_in_every_pack(interface):
    body = _body(interface.respond("/library", {}, client="10.0.0.12"))

    assert "Demo Public Domain Pack" in body
    assert "Community Health Notes" in body
    assert "/library/demo-public-domain/community-health-notes" in body


def test_title_page_shows_provenance_and_licence_for_the_thing_being_read(interface):
    body = _body(
        interface.respond("/library/demo-public-domain/community-health-notes", {}, client="10.0.0.13")
    )

    assert "Where this came from" in body
    assert "Example public-domain source" in body
    assert "Public domain" in body
    assert "2026-08-07" in body
    # The upstream address is recorded, and is never a link a reader can follow off the hub.
    assert "https://example.org/community-health-notes.txt" in body
    assert 'href="https://example.org' not in body


def test_title_page_marks_the_lines_a_citation_pointed_at(interface):
    body = _body(
        interface.respond(
            "/library/demo-public-domain/community-health-notes",
            {"lines": ["L19-L23"]},
            client="10.0.0.14",
        )
    )

    assert 'id="cited"' in body
    assert "block cited" in body


def test_title_page_does_not_repeat_the_title_as_the_first_line(interface):
    body = _body(
        interface.respond("/library/demo-public-domain/community-health-notes", {}, client="10.0.0.15")
    )

    assert body.count("Community Health Notes") == 2  # the <title> and the <h1>


def test_missing_title_is_not_found(interface):
    response = interface.respond("/library/demo-public-domain/not-a-title", {}, client="10.0.0.16")

    assert response.status == 404


def test_stylesheet_and_icon_are_served_by_the_hub(interface):
    css = interface.respond("/style.css", {}, client="10.0.0.17")
    icon = interface.respond("/icon.svg", {}, client="10.0.0.17")

    assert css.status == 200
    assert css.content_type.startswith("text/css")
    assert icon.status == 200
    assert icon.content_type.startswith("image/svg+xml")


def test_asset_paths_cannot_escape_the_assets_directory(interface):
    response = interface.respond("/../server.py", {}, client="10.0.0.18")

    assert response.status == 404


def test_parse_line_span_accepts_the_citation_anchor_format():
    assert parse_line_span("#L9-L13") == (9, 13)
    assert parse_line_span("L9") == (9, 9)
    assert parse_line_span("19-23") == (19, 23)
    assert parse_line_span("") is None
    assert parse_line_span("L13-L9") is None
    assert parse_line_span("chapter-two") is None


def test_document_blocks_keep_the_line_numbers_citations_are_written_against():
    lines = ["# Title", "", "First paragraph line", "and its second line", "", "- one", "- two"]

    blocks = document_blocks(lines)

    assert [(block["kind"], block["line_start"], block["line_end"]) for block in blocks] == [
        ("heading", 1, 1),
        ("paragraph", 3, 4),
        ("list", 6, 7),
    ]
    assert blocks[1]["text"] == "First paragraph line and its second line"
    assert blocks[2]["items"] == ["one", "two"]


def test_pack_summary_counts_what_is_on_the_hub_and_names_the_languages():
    summary = pack_summary(load_packs(LIBRARY))

    # Two packs since 24 August 2026: the books and the media fixture. `titles` counts what
    # the hub holds rather than what one shelf shows, because the number answers "how much is
    # on this hub" and a recording is on it.
    assert summary["packs"] == 2
    assert summary["titles"] == 4
    assert summary["languages"] == ["English"]


def test_an_empty_library_says_so_rather_than_failing(tmp_path):
    interface = HubInterface(hub_config(), tmp_path)

    body = _body(interface.respond("/library", {}, client="10.0.0.19"))

    assert WORDS["en"]["empty_hub"] in body


def test_nothing_the_hub_serves_reaches_for_the_internet():
    result = external_origins.check_interface(LIBRARY)

    assert result["findings"] == []
    assert "/style.css" in result["checked"]
    assert "/library/demo-public-domain/community-health-notes" in result["checked"]


def test_a_page_carrying_a_conversation_reaches_for_nothing_either():
    """The one page the walk above cannot reach, checked directly.

    `check_interface` asks the interface for every path it serves with no model attached, so
    it never sees a finished answer and never sees the follow-up boxes under one. That is the
    page a reader spends the longest on, so it is checked here from a rendered record instead.
    """
    from villagewell_web import pages

    record = {
        "key": "abc123",
        "question": "what about for a child",
        "hits": [],
        "answer": "Give small sips of water.",
        "partial": "",
        "status": "ready",
        "wall_seconds": 12.0,
        "library_status": "ready",
        "library_answer": "Give small sips of water.",
        "thread": [
            {
                "question": "how do you treat a fever",
                "answer": "Rest and fluids.",
                "on": "model",
                "url": "/ask?q=how+do+you+treat+a+fever",
            }
        ],
        "following": "model",
    }

    page = pages.ask_page(hub_config(), record)
    findings = external_origins.check_document("/ask", page, "text/html")

    assert findings == []
    assert WORDS["en"]["follow_up"] in page


def test_the_external_origin_check_fails_on_a_pasted_font_tag(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "style.css").write_text(
        "@import url('https://fonts.example/inter.css');\n", encoding="utf-8"
    )

    result = external_origins.check_interface(LIBRARY, assets=assets)

    assert [finding["reference"] for finding in result["findings"]] == [
        "https://fonts.example/inter.css"
    ]


def test_the_external_origin_check_reads_addresses_in_attributes_not_in_text():
    findings = external_origins.check_document(
        "page",
        '<p>https://example.org/where-this-came-from</p>'
        '<img src="https://example.org/logo.png">',
        "text/html",
    )

    assert [finding["reference"] for finding in findings] == ["https://example.org/logo.png"]


def _catalogue_library(tmp_path):
    """A library root with a small catalogue in it, shaped the way a hub's would be."""
    from villagewell_content.catalogue import build_catalogue

    csv_path = tmp_path / "pg_catalog.csv"
    csv_path.write_text(
        "Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves\n"
        '45,Text,1908-01-01,Anne of Green Gables,en,"Montgomery, L. M., 1874-1942",Orphans,PR,\n'
        '2600,Text,1869-01-01,War and Peace,en,"Tolstoy, Leo, 1828-1910",Russia,PG,\n',
        encoding="utf-8",
    )
    build_catalogue(
        csv_path, tmp_path / "gutenberg-catalogue.sqlite3", "https://example.invalid/x", "2026-08-11"
    )
    return tmp_path


def test_the_catalogue_lists_works_the_hub_does_not_have(tmp_path):
    interface = HubInterface(hub_config(), _catalogue_library(tmp_path))

    body = _body(interface.respond("/catalogue", {"q": ["war and peace"]}, client="10.0.1.1"))

    assert "War and Peace" in body
    assert "Not on this hub" in body


def test_the_catalogue_marks_what_can_be_read_now(tmp_path):
    library = _catalogue_library(tmp_path)
    pack = library / "demo"
    (pack / "content").mkdir(parents=True)
    (pack / "content" / "anne.md").write_text("# Anne\n\ntext\n", encoding="utf-8")
    (pack / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "enable-ai/content-pack-manifest/1",
                "pack": {
                    "id": "demo",
                    "name": "Demo",
                    "version": "1.0.0",
                    "description": "d",
                    "languages": ["en"],
                    "jurisdictions": ["US"],
                    "created_at": "2026-08-11",
                },
                "contents": [
                    {
                        "id": "anne",
                        "title": "Anne of Green Gables",
                        "kind": "ebook",
                        "languages": ["en"],
                        "upstream": {
                            "name": "Project Gutenberg",
                            "source_url": "https://www.gutenberg.org/cache/epub/45/pg45.txt",
                            "retrieved_at": "2026-08-11",
                        },
                        "licence": {
                            "expression": "Public-Domain",
                            "name": "Public domain",
                            "url": "https://example.org/l",
                            "checked_at": "2026-08-11",
                            "redistributable": True,
                            "field_of_use_restriction": False,
                            "requires_account_or_clickthrough": False,
                            "default_image_allowed": True,
                        },
                        "artifacts": [
                            {
                                "path": "content/anne.md",
                                "media_type": "text/markdown",
                                "size_bytes": 1,
                                "sha256": "0" * 64,
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    interface = HubInterface(hub_config(), library)

    body = _body(interface.respond("/catalogue", {"q": ["green gables"]}, client="10.0.1.2"))

    assert "On this hub" in body
    assert "/library/demo/anne" in body


def test_the_catalogue_search_is_a_plain_get_form(tmp_path):
    # Script is allowed on these pages now, but searching 79,134 works is still a form the
    # hub answers itself, so the results are bookmarkable and arrive complete.
    interface = HubInterface(hub_config(), _catalogue_library(tmp_path))

    body = _body(interface.respond("/catalogue", {}, client="10.0.1.3"))

    assert '<form class="find" method="get" action="/catalogue">' in body


def test_a_hub_with_no_catalogue_does_not_offer_one(tmp_path):
    interface = HubInterface(hub_config(), tmp_path)

    front = _body(interface.respond("/", {}, client="10.0.1.4"))
    catalogue = interface.respond("/catalogue", {}, client="10.0.1.4")

    assert "Search every book Gutenberg has" not in front
    assert catalogue.status == 404


def test_languages_are_named_and_ordered_by_the_name_a_reader_sees():
    from villagewell_web.library import language_names

    assert language_names(["de", "en", "es"]) == ["German", "English", "Spanish"]
    # An unknown code is still more useful than dropping the language entirely.
    assert language_names(["qqq"]) == ["qqq"]


def test_a_directory_the_hub_cannot_read_is_skipped_rather_than_fatal(tmp_path):
    """`/library` is a mounted filesystem on a hub, so it always has a root-owned lost+found.

    Stat-ing through a directory with no execute permission raises rather than returning
    False, which took down every page on the first real library this was pointed at.
    """
    library = tmp_path / "library"
    library.mkdir()
    unreadable = library / "lost+found"
    unreadable.mkdir(mode=0o000)
    try:
        assert load_packs(library) == []
    finally:
        unreadable.chmod(0o755)


def test_the_front_page_carries_no_counts_to_read(interface):
    # It used to say "59,585 titles in 1 collection - English" under the library, and
    # "79,134 works listed" under the catalogue. Both are gone: the page is for asking, and a
    # reader deciding whether to tap "Read books" is not deciding on a number.
    body = _body(interface.respond("/", {}, client="10.0.0.2"))

    assert "titles" not in body
    assert "collection" not in body


def test_every_translation_keeps_the_numbers_and_names_the_english_carries():
    # A dropped {0} turns "Written in 6 seconds" into "Written in seconds"; an extra one
    # crashes the page. Checked for all 58 languages, 23 December 2026.
    import re

    from villagewell_web.more_languages import CORE
    from villagewell_web.words import STRINGS

    def slots(text):
        # Some entries are not one sentence (plural forms, lists); only sentences have slots.
        return sorted(re.findall(r"\{\d*\}", text)) if isinstance(text, str) else None

    for key, by_language in STRINGS.items():
        english = slots(by_language["en"])
        if english is None:
            continue
        for code, text in by_language.items():
            assert slots(text) == english, (key, code)
        for code, core in CORE.items():
            if key in core:
                assert slots(core[key]) == english, (key, code)
