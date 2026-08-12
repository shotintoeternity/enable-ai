"""Fetch plain-text ebooks from a Project Gutenberg mirror, several at a time.

Three things were measured before this was written, and each of them ruled out an option that
sounded better than it is. The numbers are in
[`MEASUREMENTS.md`](../docs/MEASUREMENTS.md#what-it-costs-to-fetch-the-whole-archive).

- **Compression buys nothing.** `rsync -z` over these files came out the same as without it,
  because a transfer of 391 kB files is paced by per-file round trips rather than by bytes.
- **The prepared zips do not cover the archive.** Gutenberg's main collection has UTF-8 text
  zips for 29,281 of 77,599 works. A fetch built on them would silently skip the rest.
- **Parallelism is the lever that works**, because the thing being waited on is latency. Four
  rsync processes moved the same set in 18.2 s against 28.3 s for one.

So this splits the work list across a few rsync processes. `--jobs` is deliberately small by
default: these are volunteer-run mirrors, and the point is to stop wasting their round trips,
not to open as many connections as the machine will allow.

It also refuses to start a fetch the destination cannot hold. That guard exists because this
script filled a disk on 11 August 2026: it took a machine to 993 MB free and the index build
that followed died with *"database or disk is full"*. A fetch that stops before it starts is a
message; a fetch that stops halfway is 10.8 GB to delete and a build to run again.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from enable_ai_content.catalogue import Catalogue  # noqa: E402

DEFAULT_MIRROR = "aleph.gutenberg.org::gutenberg-epub"
DEFAULT_JOBS = 4
MIRROR_TEXT_PATH = "{id}/pg{id}.txt"
# Works the mirror has no plain-text edition of. Remembered next to the mirror so a resumed
# fetch does not ask for them again: over seventy-seven thousand works, retrying the permanent
# absences on every run is a long wait for a known answer.
ABSENT_FILE = "no-plain-text.txt"

# What a work costs on disk, and what building on it costs again. Both come from
# [`MEASUREMENTS.md`](../docs/MEASUREMENTS.md#what-it-costs-to-fetch-the-whole-archive).
#
# The average is derived from the filelist every mirror publishes: 77,599 plain-text ebooks in
# 30.4 GB. It is an average over a distribution that spans two orders of magnitude, and the
# lowest ids -- the ones a default `--limit` asks for first -- run well above it, so every
# number this guard prints is labelled an estimate.
AVERAGE_TEXT_BYTES = 392_000
# Indexing 2,954 books produced 1.1 GB of normalised text and 0.85 GB of index over roughly
# 1.15 GB of source text: 1.7×, rounded up to the 1.75× `CLAUDE.md` plans volumes against.
# Charged against everything at the destination, not only against this run's share, because
# that is what the pack and the index are built over.
BUILD_MULTIPLIER = 1.75


class NotEnoughRoom(Exception):
    """The destination cannot hold what was asked for, plus what will be built on it."""


def work_ids(catalogue_path, language, limit, offset=0):
    with Catalogue(catalogue_path) as catalogue:
        rows = catalogue.connection.execute(
            "SELECT id FROM work WHERE kind = 'Text'"
            + (" AND language = ?" if language else "")
            + " ORDER BY id LIMIT ? OFFSET ?",
            ([language] if language else []) + [limit, offset],
        ).fetchall()
    return [row["id"] for row in rows]


def read_absent(destination):
    path = Path(destination) / ABSENT_FILE
    if not path.is_file():
        return set()
    return {
        int(line) for line in path.read_text(encoding="utf-8").split() if line.strip().isdigit()
    }


def write_absent(destination, ids):
    path = Path(destination) / ABSENT_FILE
    path.write_text("".join("{0}\n".format(i) for i in sorted(ids)), encoding="utf-8")


def missing(ids, destination, skip_absent=True):
    """Only ask for what is not already here, so an interrupted fetch resumes."""
    destination = Path(destination)
    absent = read_absent(destination) if skip_absent else set()
    return [
        work_id
        for work_id in ids
        if work_id not in absent
        and not (destination / MIRROR_TEXT_PATH.format(id=work_id)).is_file()
    ]


def bytes_present(destination):
    """What the destination already holds, measured rather than estimated.

    A resumed fetch builds its pack and index over everything here, not only over what this
    run adds, so the earlier gigabytes are part of what the next build will need room for.
    """
    total = 0
    for path in Path(destination).rglob("*"):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return total


def bytes_free(destination):
    """Free space at the destination, which the fetch has not created yet on a first run, so
    ask the nearest parent that does exist."""
    path = Path(destination).resolve()
    while not path.exists() and path.parent != path:
        path = path.parent
    return shutil.disk_usage(str(path)).free


def room_needed(outstanding, present=0):
    fetch = outstanding * AVERAGE_TEXT_BYTES
    build = int(BUILD_MULTIPLIER * (present + fetch))
    return {
        "works": outstanding,
        "fetch_bytes": fetch,
        "present_bytes": present,
        "build_bytes": build,
        # The bytes already on disk are already spent; what has to be free is this run's text
        # and everything the build will write beside it.
        "required_bytes": fetch + build,
    }


def works_that_fit(free, present=0):
    """How many more works this disk has room for, on the same arithmetic."""
    spare = free - BUILD_MULTIPLIER * present
    return max(0, int(spare / (AVERAGE_TEXT_BYTES * (1 + BUILD_MULTIPLIER))))


def _size(count):
    if count < 1_000_000_000:
        return "{0:.0f} MB".format(count / 1_000_000)
    return "{0:.1f} GB".format(count / 1_000_000_000)


def refusal(estimate):
    return "\n".join(
        [
            "refusing to fetch: {0:,} works need an estimated {1} and {2} is free at {3}".format(
                estimate["works"],
                _size(estimate["required_bytes"]),
                _size(estimate["free_bytes"]),
                estimate["destination"],
            ),
            "  {0:>8}  the text itself, estimated at {1} kB per work".format(
                _size(estimate["fetch_bytes"]), AVERAGE_TEXT_BYTES // 1000
            ),
            "  {0:>8}  already at the destination, measured".format(
                _size(estimate["present_bytes"])
            ),
            "  {0:>8}  normalised text and index built over both, at {1}x".format(
                _size(estimate["build_bytes"]), BUILD_MULTIPLIER
            ),
            "This disk has room for about {0:,} works. Ask for fewer with --limit, or point"
            " --destination at a disk that has room.".format(
                works_that_fit(estimate["free_bytes"], estimate["present_bytes"])
            ),
        ]
    )


def check_room(outstanding, destination, free=None):
    """Refuse a fetch that will not fit, before a byte of it is asked for.

    This is a refusal and not a warning on purpose: the failure it prevents is not the fetch
    running out of space -- that is recoverable -- but the index build afterwards dying on a
    disk the fetch had already filled, with nothing left to build in.
    """
    estimate = room_needed(len(outstanding), bytes_present(destination))
    estimate["destination"] = str(destination)
    estimate["free_bytes"] = bytes_free(destination) if free is None else free
    if estimate["free_bytes"] < estimate["required_bytes"]:
        raise NotEnoughRoom(refusal(estimate))
    return estimate


def _chunks(ids, count):
    # Round-robin rather than contiguous blocks: file sizes vary by two orders of magnitude,
    # and a contiguous split hands one process all of a heavy stretch.
    buckets = [[] for _ in range(count)]
    for position, work_id in enumerate(ids):
        buckets[position % count].append(work_id)
    return [bucket for bucket in buckets if bucket]


def fetch(ids, destination, mirror=DEFAULT_MIRROR, jobs=DEFAULT_JOBS, runner=None):
    runner = runner or subprocess.run
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)

    processes = []
    handles = []
    for bucket in _chunks(ids, jobs):
        listing = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        listing.write("".join(MIRROR_TEXT_PATH.format(id=i) + "\n" for i in bucket))
        listing.close()
        handles.append(listing.name)
        processes.append(
            [
                "rsync",
                "-a",
                "--contimeout=30",
                "--timeout=120",
                "--files-from=" + listing.name,
                mirror,
                str(destination),
            ]
        )

    started = time.time()
    running = [subprocess.Popen(command) for command in processes]
    failures = sum(1 for process in running if process.wait() != 0)
    for name in handles:
        Path(name).unlink(missing_ok=True)
    return {"seconds": time.time() - started, "commands": len(processes), "failures": failures}


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="fetch-gutenberg-mirror",
        description="Fetch plain-text ebooks from a Project Gutenberg rsync mirror.",
    )
    parser.add_argument("--catalogue", required=True, help="catalogue database to select from")
    parser.add_argument("--destination", required=True, help="local mirror directory")
    parser.add_argument("--language", default="en", help="language to fetch, blank for all")
    parser.add_argument("--limit", type=int, default=1000, help="how many works to fetch")
    parser.add_argument("--offset", type=int, default=0, help="where in the catalogue to start")
    parser.add_argument("--mirror", default=DEFAULT_MIRROR, help="rsync module to fetch from")
    parser.add_argument(
        "--retry-absent",
        action="store_true",
        help="ask again for works previously found to have no plain-text edition",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=DEFAULT_JOBS,
        help="how many rsync processes to run at once; these are volunteer mirrors",
    )
    args = parser.parse_args(argv)

    ids = work_ids(args.catalogue, args.language or None, args.limit, offset=args.offset)
    outstanding = missing(ids, args.destination, skip_absent=not args.retry_absent)
    if not outstanding:
        known_absent = len(read_absent(args.destination) & set(ids))
        print(
            "nothing to fetch: {0} works present, {1} known to have no plain text".format(
                len(ids) - known_absent, known_absent
            )
        )
        return 0

    try:
        estimate = check_room(outstanding, args.destination)
    except NotEnoughRoom as refused:
        print(refused, file=sys.stderr)
        return 2

    print(
        "fetching {0} of {1} works into {2} with {3} rsync processes;"
        " an estimated {4} including what will be built on it, {5} free".format(
            len(outstanding),
            len(ids),
            args.destination,
            args.jobs,
            _size(estimate["required_bytes"]),
            _size(estimate["free_bytes"]),
        ),
        file=sys.stderr,
    )
    result = fetch(
        outstanding, args.destination, mirror=args.mirror, jobs=max(1, args.jobs)
    )
    still_missing = missing(ids, args.destination, skip_absent=False)
    write_absent(args.destination, read_absent(args.destination) | set(still_missing))
    present = len(ids) - len(still_missing)
    print(
        "{0} of {1} works present after {2:.0f}s".format(present, len(ids), result["seconds"])
    )
    # A mirror does not carry a plain text edition for every work, so a gap is expected and
    # is reported rather than treated as a failure.
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
