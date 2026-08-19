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
- **Interface words in the most expensive of the twelve languages.** Both are needed; see
  `CEILINGS`.
- **Choices** -- links, buttons, boxes and dropdown options a reader must decide between.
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

from enable_ai_web.server import HubInterface, hub_config  # noqa: E402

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
    #                   English  worst  choices
    "front":               (80,   100,   26),
    # The front page as it arrives in a phone's sign-in window. It is allowed to be the most
    # expensive page on the hub that is not a conversation, because it is the only one that
    # has to explain a window that is about to close.
    "front-portal":       (105,   145,   26),
    "ask-waiting":         (25,    30,    9),
    "ask-part-written":    (30,    45,    9),
    # **Raised from (80, 115) on 19 August 2026**, and the reason is recorded rather than the
    # number nudged. The box under the grounded answer read *Ask more about the books*, which
    # offered a reader something this hub does not do: it cannot be asked about the books in
    # general, only about what they were just quoted as saying. *Ask more about what the books
    # say* costs two English words and is true.
    "ask-answered":        (85,   120,   17),
    "ask-uncovered":       (70,   100,   14),
    "ask-no-model":        (35,    45,   12),
    # The most expensive page a reader can reach: an answer, the books' answer, the passages,
    # the turn it follows, and the note that its parent has been forgotten. Every one of those
    # was argued for; this is the number that says what they cost together.
    "ask-threaded":       (115,   175,   19),
    "ask-failed":          (35,    45,   12),
    "ask-interrupted":     (50,    70,   12),
    # Nothing found and nothing to write with. The ninth answer state, and the one that
    # nothing rendered until 19 August -- so the sentence a reader gets when this hub has
    # no answer at all was English in twelve languages, and no check could see it.
    "ask-refused":         (50,    75,    9),
    "library":             (20,    30,   10),
    "reading":             (40,    65,    9),
    "not-found":           (40,    55,    7),
    # `/search` is the page for a reader who wants to hold the words themselves, and it is the
    # one page on this list still written in English underneath a translated navigation. Its
    # ceiling exists so it cannot grow while it waits its turn.
    "search":              (70,    70,   13),
}

#: Pages whose words a reader gets in the language they picked. Everything on the reader's own
#: path is here; `/search` is not, and that is written down rather than tolerated quietly.
MUST_BE_TRANSLATED = tuple(name for name in CEILINGS if name != "search")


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
