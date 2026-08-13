from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "measure_gutenberg_refusals", ROOT / "scripts/measure_gutenberg_refusals.py"
)
census = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(census)

HEADER = """The Project Gutenberg eBook of A Small Book

This eBook is for the use of anyone anywhere in the United States and
most other parts of the world at no cost and with almost no restrictions
whatsoever.

Title: A Small Book

*** START OF THE PROJECT GUTENBERG EBOOK A SMALL BOOK ***
"""

END = "\n*** END OF THE PROJECT GUTENBERG EBOOK A SMALL BOOK ***\n"


def _ebook(body):
    return HEADER + body + END


WORKS = {
    # Nothing to do: accepted, and no rule fires.
    "pg1.txt": _ebook("\nThe first chapter opens here.\n"),
    # A closing line: accepted only because it is removed.
    "pg2.txt": _ebook("\nThe first chapter opens here.\n\nEnd of Project Gutenberg's Book\n"),
    # A mention in the middle of the work: refused, as it should be.
    "pg3.txt": _ebook("\nThe Project Gutenberg Etext of this was made in 1971.\n"),
    # A download that stopped before the end marker.
    "pg4.txt": HEADER + "\nThe first chapter opens here.\n",
}


def _census():
    return census.census(
        [Path(name) for name in sorted(WORKS)], read=lambda path: WORKS[path.name]
    )


def test_the_census_counts_what_was_accepted_and_what_was_refused():
    report = _census()

    assert report["works"] == 4
    assert report["accepted"] == 2
    assert report["refused"] == 2
    assert report["refusals"] == {
        "still names Project Gutenberg after stripping": 1,
        "no end marker; the download stopped inside the work": 1,
    }


def test_the_census_counts_every_removal_and_measures_the_largest():
    # The number the refusal rate does not show: what came out of the books that were kept.
    report = _census()

    assert report["removed"] == {"closing line": 1}
    largest = report["largest_removed"]["closing line"]
    assert largest["work"] == "pg2.txt"
    assert largest["lines"] == 1
    assert largest["text"] == "End of Project Gutenberg's Book"


def test_the_census_groups_what_the_refused_titles_still_say():
    # Grouped by shape, with the numbers folded away, so ten thousand refusals read as a
    # handful of variants to fix rather than ten thousand lines to scroll.
    report = _census()

    assert report["leftover_shapes"] == {"The Project Gutenberg Etext of this was made in #.": 1}


def test_the_report_is_written_where_it_is_asked_for(tmp_path):
    mirror = tmp_path / "mirror" / "1"
    mirror.mkdir(parents=True)
    (mirror / "pg1.txt").write_text(WORKS["pg1.txt"], encoding="utf-8")
    out = tmp_path / "report.json"

    census.main(
        [
            "--mirror-root",
            str(tmp_path / "mirror"),
            "--json",
            str(out),
            "--machine",
            "a test, not a machine",
        ]
    )

    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["works"] == 1
    assert report["accepted"] == 1
    # A measurement that does not say where it was taken is not a measurement.
    assert report["machine"] == "a test, not a machine"
