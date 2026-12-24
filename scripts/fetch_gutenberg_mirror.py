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
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_content.catalogue import Catalogue  # noqa: E402

# ibiblio rather than aleph, measured on 12 August 2026: the same 39 files in 1.1 s against
# 45.6 s, and a whole-archive fetch in 208 s against a projected three hours. Both serve
# byte-identical files -- sha256 compared on three works including a 4 MB one -- and ibiblio
# carried works published two days before the measurement, so it is neither stale nor different,
# just faster. See MEASUREMENTS.md#the-mirror-is-the-fetch.
DEFAULT_MIRROR = "ftp.ibiblio.org::gutenberg-epub"
FALLBACK_MIRROR = "aleph.gutenberg.org::gutenberg-epub"
DEFAULT_JOBS = 4
MIRROR_TEXT_PATH = "{id}/pg{id}.txt"
# Works the mirror said it does not have. Remembered next to the mirror so a resumed fetch does
# not ask for them again: over seventy-seven thousand works, retrying the permanent absences on
# every run is a long wait for a known answer.
#
# Only what the mirror said, and nothing else. A work that was not transferred because a
# connection timed out is missing for a reason that will not still be true tomorrow, and writing
# it here would mean never asking for it again -- a library silently short by however many files
# were in flight when a link dropped, with nothing in the manifest to show it. This was not a
# hypothetical: a fetch on 12 August 2026 recorded 12,911 works as absent when the mirror had
# only named 291, because one rsync process hit an io timeout and five more exited early.
ABSENT_FILE = "no-plain-text.txt"

# rsync's own words for "I do not have that file", which is the only thing allowed to put a work
# on the absent list:
#   rsync: [sender] link_stat "/40/pg40.txt" (in gutenberg-epub) failed: No such file or directory (2)
REPORTED_MISSING = re.compile(
    r'link_stat "/?(\d+)/pg\d+\.txt"[^\n]*No such file or directory'
)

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
    """Fetch `ids` and report both what arrived and what the mirror said about what did not.

    The second half is the important one. rsync's exit status cannot tell "that file does not
    exist" apart from "the connection died", but its stderr can, and the difference decides
    whether a work is never asked for again or retried on the next run.
    """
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
    # stderr to a file per process rather than to a pipe: these runs produce tens of thousands
    # of lines, and a pipe nobody reads until wait() returns fills and deadlocks the rsync.
    logs = [tempfile.NamedTemporaryFile("w+", suffix=".err", delete=False) for _ in processes]
    running = [
        subprocess.Popen(command, stderr=log) for command, log in zip(processes, logs)
    ]
    failures = sum(1 for process in running if process.wait() != 0)

    reported_absent = set()
    for log in logs:
        log.close()
        text = Path(log.name).read_text(encoding="utf-8", errors="replace")
        reported_absent.update(int(match) for match in REPORTED_MISSING.findall(text))
        # Still say it out loud: the log is where a fetch is diagnosed from.
        sys.stderr.write(text)
        Path(log.name).unlink(missing_ok=True)
    for name in handles:
        Path(name).unlink(missing_ok=True)
    return {
        "seconds": time.time() - started,
        "commands": len(processes),
        "failures": failures,
        "reported_absent": reported_absent,
    }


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
    still_missing = set(missing(ids, args.destination, skip_absent=False))
    # Only what the mirror named. Everything else that did not arrive is a work this run failed
    # to transfer, and the next run has to ask for it again.
    write_absent(args.destination, read_absent(args.destination) | result["reported_absent"])
    present = len(ids) - len(still_missing)
    not_transferred = still_missing - result["reported_absent"]
    print(
        "{0} of {1} works present after {2:.0f}s".format(present, len(ids), result["seconds"])
    )
    # A mirror does not carry a plain text edition for every work, so a gap it names is expected
    # and is reported rather than treated as a failure.
    print(
        "{0} works the mirror does not have; {1} not transferred".format(
            len(result["reported_absent"]), len(not_transferred)
        )
    )
    if not_transferred:
        # Loudly, and with a non-zero status: a fetch that lost a connection looks exactly like
        # a complete one from the outside, and this is the only thing that says otherwise.
        #
        # The test is what did not arrive and was not explained, not rsync's exit status. rsync
        # exits 23 whenever it was asked for a file the mirror does not have, which on this
        # archive is every run -- 286 works have no plain-text edition. Treating that as failure
        # would cry wolf on every complete fetch.
        print(
            "{0} works did not transfer and the mirror did not say why"
            " ({1} of {2} rsync processes exited non-zero). They are not on the absent list,"
            " so running the same command again will ask for them.".format(
                len(not_transferred), result["failures"], result["commands"]
            ),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
