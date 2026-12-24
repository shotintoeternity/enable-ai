"""Refuse a page that has grown past what a reader was measured to get through.

Every page in this interface was argued for on its own merits, and every one of those arguments
was good. The interface still got bigger, because nothing was ever counted across all of them
at once and nobody was ever told *no*. This is the thing that tells them no.

It is a guard rather than a note in a document, for the reason the rest of this repository
prefers guards: a paragraph asking the next person to keep the front page short is read once
and a check that fails is read every time. `scripts/validate_no_external_origins.py` is the
same idea about a different failure.

**The ceilings below are measurements, not opinions.** Each is what its page cost on the day it
was last measured, rounded up to the next five. Nothing is padded and nothing is aspirational:
a ceiling with slack in it is slack that gets spent. Raising one is allowed, and it is meant to
be a decision somebody makes and records in `docs/WEB_INTERFACE.md` rather than a number
somebody nudges to make a check go quiet.

What is checked, per page:

- **Interface words in English** -- the hub's own text, which a reader must get through before
  reaching what they came for. Not the answer, not the passages, not a book: cutting those
  would not be simplification.
- **Interface words in the most expensive language the hub offers.** Both are needed; see
  `CEILINGS`.
- **Choices** -- links, buttons and boxes a reader must decide between. A `<select>` counts
  once and its options for nothing: a collapsed one shows a single value until it is opened.
- **That nothing on the page is still English** after a reader picks another language, which is
  decided by rendering it twice and comparing rather than by anybody keeping a list.

`measure_reader_path.py` holds the counting and explains it, including why Chinese is counted
by character and therefore runs about a third higher than the same page in English.

This runs over the fixture packs, needs no model and touches no network, so it belongs in
`make lint`-shaped work rather than on the build machine.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure_reader_path import (  # noqa: E402
    LANGUAGES,
    QUESTION,
    count,
    pages,
    read,
    untranslated,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_web.server import HubInterface, hub_config  # noqa: E402

#: What each page may cost, as `(English words, worst-language words, choices)`.
#:
#: Measured on 19 August 2026 over `examples/content-packs`; the run is in
#: `measurements/wp5-reader-path/after.json` and the reasoning is in
#: `docs/WEB_INTERFACE.md`. The word ceilings are the measured counts rounded up to the next
#: five. The choice counts are not rounded: they are small enough integers that rounding one
#: would be inventing headroom.
#:
#: **There are two word ceilings and there have to be two.** A single ceiling set on the worst
#: language does not hold, and that was found by trying it: Chinese is counted by character and
#: runs about a third above the same page in English, so a ceiling generous enough for the
#: Chinese front page let twenty-one English words be added to it without complaint. Growth
#: starts in the English string and every translation follows it there, so English is the
#: number that catches it early -- and the worst-language number is still needed, because a
#: translation that runs away on its own is a page somebody reads too.
CEILINGS = {
    # Raised on 19 August 2026 when the interface went from twelve languages to fifty-eight.
    # Two reasons, both recorded rather than absorbed:
    #
    #  1. **The worst language changed.** These ceilings were set when the most expensive of
    #     twelve was Chinese. The most expensive of fifty-eight is Japanese, which is denser
    #     still, and CJK is counted by character. No page got wordier; the pool it is measured
    #     against got harder. The English column is the one that catches real growth, and it
    #     did not move except where noted below.
    #  2. **The answer pages carry `cannot_write`.** The interface is offered in far more
    #     languages than this hub's model writes well in, and where it cannot, the page says
    #     so. That is a sentence, on every answer page, in every language not measured. It is
    #     the cost of keeping a smaller promise honestly instead of a bigger one badly.
    #
    #                   English  worst  choices
    # Every page gained the language picker on 19 August 2026 -- two words and one choice --
    # because it had been on the front page alone, so a reader who landed on an answer in a
    # language they could not read had to go back and start over. With fifty-eight languages
    # that is the difference between the interface being translated and the translation being
    # reachable, and it is worth two words on every page.
    "front":               ( 65,  120,   15),
    "front-portal":        ( 90,  150,   15),
    "ask-waiting":         ( 20,   55,    9),
    "ask-part-written":    ( 25,   70,    9),
    # Still well below where these sat before the answer page went to one follow-up box.
    "ask-answered":        ( 70,  130,   15),
    "ask-uncovered":       ( 65,  120,   14),
    "ask-no-model":        ( 30,   40,   12),
    "ask-threaded":        (100,  185,   17),
    "ask-failed":          ( 30,   70,   12),
    "ask-interrupted":     ( 70,  125,   14),
    "ask-refused":         ( 45,   70,    9),
    "library":             ( 25,   35,   12),
    "reading":             ( 45,   70,   11),
    # The two shelves that are not books, measured on 24 August 2026 when they stopped being a
    # hard-coded English page saying the hub had none. The run is in
    # `measurements/wp5-reader-path/shelves.json` and what it found is in `reader-path.md`
    # beside it. **Both are the cheapest pages on the
    # hub**, and that is the point of them rather than an accident: a shelf is a heading, a
    # list of things, and the navigation. There is nothing to explain, and a page that explains
    # a list of songs to somebody who came looking for songs is a page charging them for the
    # privilege.
    #
    # Each shelf is budgeted twice because it is two pages. **The empty one costs more than the
    # full one** -- 22 English words against 14 -- because saying *there is no music on this
    # hub yet* takes a sentence and listing what is here takes none. That is the right way
    # round: the hub that has nothing owes the reader an explanation and the hub that has
    # something owes them the things.
    "music":               ( 15,   25,    9),
    "music-empty":         ( 25,   35,    8),
    "film":                ( 15,   25,    9),
    "film-empty":          ( 25,   35,    8),
    # A recording and a film get the same page a book gets, so they cost about what `reading`
    # costs: the provenance and licence records are the same obligation whatever the artifact
    # is. They come in slightly under it because a media title has no back link -- its shelf is
    # one tap away in the navigation on every page, and a second route to it is a choice the
    # reader gains nothing from.
    "listening":           ( 45,   75,   10),
    "watching":            ( 45,   75,   10),
    "not-found":           ( 40,   55,    9),
    # `/search` is the page for a reader who wants to hold the words themselves. It was
    # measured at ( 70,  75,  15) while it was still written in English underneath a translated
    # navigation; translating it on 23 August 2026 raised the worst-language number and nothing
    # else, because Chinese is counted by character and the English page did not move.
    "search":              ( 70,  100,   15),
    # Its other three states, none of which anything rendered until the same day. They are the
    # weak point this check has always had -- a string is only guarded on a page some state
    # renders -- and they were English in every language the whole time nobody looked.
    "search-empty":        ( 75,   90,   11),
    "search-nothing":      ( 70,  105,   10),
    "search-unindexed":    ( 45,   60,    9),
}

#: Pages whose words a reader gets in the language they picked.
#:
#: **This is every page now.** `/search` was the one exception, written down here rather than
#: tolerated quietly, from 19 to 23 August 2026: it is the page for a reader who wants to hold
#: the words themselves rather than the one every reader lands on, so it was left until last.
#: Nothing is left.
MUST_BE_TRANSLATED = tuple(CEILINGS)


def check(interface, question=QUESTION):
    """Every page, in every language, against its ceiling. Returns a list of findings."""
    findings = []
    for name, _note, render in pages(interface, question):
        ceiling = CEILINGS.get(name)
        if ceiling is None:
            findings.append(
                "{0}: no ceiling recorded. A page nobody budgeted is how the interface grew "
                "last time -- measure it and add it to CEILINGS.".format(name)
            )
            continue

        english_ceiling, worst_ceiling, choices_ceiling = ceiling
        counters = {
            language["code"]: read(render(language["code"])) for language in LANGUAGES
        }
        counted = {code: count(counter) for code, counter in counters.items()}

        if counted["en"]["interface_words"] > english_ceiling:
            findings.append(
                "{0}: {1} interface words in English, over the ceiling of {2}. Either cut the "
                "page or record why it costs more.".format(
                    name, counted["en"]["interface_words"], english_ceiling
                )
            )

        worst = max(counted, key=lambda code: counted[code]["interface_words"])
        if counted[worst]["interface_words"] > worst_ceiling:
            findings.append(
                "{0}: {1} interface words in {2}, over the ceiling of {3} for the most "
                "expensive language.".format(
                    name, counted[worst]["interface_words"], worst, worst_ceiling
                )
            )

        busiest = max(counted, key=lambda code: counted[code]["choices"])
        if counted[busiest]["choices"] > choices_ceiling:
            findings.append(
                "{0}: {1} things to choose between in {2}, over the ceiling of {3}.".format(
                    name, counted[busiest]["choices"], busiest, choices_ceiling
                )
            )

        if name in MUST_BE_TRANSLATED:
            still_english = untranslated(counters["en"], counters["sw"])
            if still_english:
                findings.append(
                    "{0}: {1} of the hub's own sentences are identical in English and "
                    "Kiswahili, so they are still written into the markup instead of "
                    "words.py: {2}".format(
                        name,
                        len(still_english),
                        "; ".join(repr(run) for run in still_english[:5]),
                    )
                )
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--library-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "examples/content-packs",
    )
    parser.add_argument("--question", default=QUESTION)
    args = parser.parse_args(argv)

    interface = HubInterface(hub_config(), args.library_root, endpoint=None)
    findings = check(interface, args.question)

    if findings:
        for finding in findings:
            print(finding, file=sys.stderr)
        print(
            "\n{0} page(s) over budget. The budget and its reasoning are in "
            "docs/WEB_INTERFACE.md.".format(len(findings)),
            file=sys.stderr,
        )
        return 1

    print(
        "within budget: {0} pages, {1} languages each, every word a reader must read "
        "counted.".format(len(CEILINGS), len(LANGUAGES))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
