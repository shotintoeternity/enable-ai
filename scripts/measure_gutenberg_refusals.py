"""Count what the pack guards refuse across a Project Gutenberg mirror, and why.

The whole-archive build recorded a 23.2% refusal rate and a hand-grouped list of what the
leftover lines said (`measurements/wp3-gutenberg-full-archive/full-archive.md`). Getting that
number again after a stripper change should not cost a 117-minute pack build and 38 GB of
output: the refusal decision is made in `strip_boilerplate`, before any of that. This reads the
same mirror, makes the same decision, writes nothing but a report, and takes minutes.

It also answers the question a stripper change actually raises, which is not "how much more did
we keep" but "what did we take out to keep it". Every removal is measured, the largest block of
each kind is printed with the work it came from, and the still-refused leftovers are grouped by
shape so the next round has data instead of an impression.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_gutenberg_content_pack import (  # noqa: E402
    END_MARKER,
    GUTENBERG_MENTION,
    START_MARKER,
    PackBuildError,
    strip_boilerplate,
    strip_inner_boilerplate,
)

# The reason strings the guards raise, grouped into the categories the measurement reports.
# Anything that matches none of these is counted under its own message rather than silently
# folded into a bucket, because an unrecognised refusal is the interesting one.
REASONS = (
    ("start marker", "no start marker; the download stopped before the work"),
    ("end marker", "no end marker; the download stopped inside the work"),
    ("public-domain", "the header carries no public-domain statement"),
    ("still mentions", "still names Project Gutenberg after stripping"),
)


def classify(message):
    for needle, label in REASONS:
        if needle in message:
            return label
    return message


def _shape(line):
    """Group leftover lines by what they are rather than which book they are in."""
    line = re.sub(r"\s+", " ", line.strip())
    line = re.sub(r"\d+", "#", line)
    return line[:72]


def census(paths, read=None):
    read = read or (lambda path: path.read_text(encoding="utf-8", errors="replace"))
    report = {
        "works": 0,
        "accepted": 0,
        "refused": 0,
        "refusals": {},
        "removed": {},
        "largest_removed": {},
        "leftover_shapes": {},
    }
    for path in paths:
        report["works"] += 1
        removed = []
        text = read(path)
        try:
            strip_boilerplate(text, removed=removed)
        except PackBuildError as exc:
            report["refused"] += 1
            reason = classify(str(exc))
            report["refusals"][reason] = report["refusals"].get(reason, 0) + 1
            for line in leftover_lines(text):
                shape = _shape(line)
                report["leftover_shapes"][shape] = report["leftover_shapes"].get(shape, 0) + 1
        else:
            report["accepted"] += 1
        # Removals are counted whether or not the title was accepted afterwards: a rule that
        # fires on a title the guards then refuse for another reason has still edited a book.
        for variant, text in removed:
            report["removed"][variant] = report["removed"].get(variant, 0) + 1
            largest = report["largest_removed"].get(variant)
            if largest is None or len(text) > largest["bytes"]:
                report["largest_removed"][variant] = {
                    "work": path.name,
                    "bytes": len(text),
                    "lines": len(text.splitlines()),
                    "text": text,
                }
    return report


def leftover_lines(text):
    """Every line that still names Project Gutenberg after stripping, not just the first few.

    The guard's message carries three examples, which is the right amount for a build log and
    the wrong amount for a census. This redoes the same stripping and reads all of them.
    """
    start = START_MARKER.search(text)
    if start is None:
        return []
    end = END_MARKER.search(text, start.end())
    if end is None:
        return []
    body, _removed = strip_inner_boilerplate(text[start.end() : end.start()])
    return [line.strip() for line in body.splitlines() if GUTENBERG_MENTION.search(line)]


def find_works(mirror_root, limit=None):
    paths = sorted(Path(mirror_root).rglob("pg*.txt"))
    return paths[:limit] if limit else paths


def render(report, machine):
    lines = []
    works = report["works"] or 1
    lines.append("Works read: {0}".format(report["works"]))
    lines.append(
        "Accepted:   {0} ({1:.1f}%)".format(
            report["accepted"], 100.0 * report["accepted"] / works
        )
    )
    lines.append(
        "Refused:    {0} ({1:.1f}%)".format(report["refused"], 100.0 * report["refused"] / works)
    )
    if machine:
        lines.append("Machine:    {0}".format(machine))
    if report["refusals"]:
        lines.append("")
        lines.append("Why they were refused")
        for reason, count in sorted(report["refusals"].items(), key=lambda item: -item[1]):
            lines.append("  {0:>7}  {1}".format(count, reason))
    if report["removed"]:
        lines.append("")
        lines.append("Boilerplate removed, by rule")
        for variant, count in sorted(report["removed"].items(), key=lambda item: -item[1]):
            largest = report["largest_removed"][variant]
            lines.append(
                "  {0:>7}  {1} (largest {2} bytes over {3} lines, in {4})".format(
                    count, variant, largest["bytes"], largest["lines"], largest["work"]
                )
            )
    if report["leftover_shapes"]:
        lines.append("")
        lines.append("What the refused titles still say, most common first")
        shapes = sorted(report["leftover_shapes"].items(), key=lambda item: -item[1])
        for shape, count in shapes[:20]:
            lines.append("  {0:>7}  {1}".format(count, shape))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="measure-gutenberg-refusals",
        description="Count what the pack guards refuse across a Gutenberg mirror, and why.",
    )
    parser.add_argument("--mirror-root", required=True, help="a local Gutenberg rsync mirror")
    parser.add_argument("--limit", type=int, default=None, help="read only the first N works")
    parser.add_argument("--json", dest="json_out", default=None, help="write the report here")
    parser.add_argument(
        "--machine",
        default="",
        help="the machine this was run on, recorded in the report; a measurement that does "
        "not name its machine is not a measurement",
    )
    args = parser.parse_args(argv)

    paths = find_works(args.mirror_root, args.limit)
    if not paths:
        parser.error("no pg*.txt under {0}".format(args.mirror_root))

    report = census(paths)
    report["mirror_root"] = str(args.mirror_root)
    report["machine"] = args.machine
    print(render(report, args.machine))

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("\nWrote {0}".format(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
