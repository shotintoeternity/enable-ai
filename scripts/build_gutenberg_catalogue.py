"""Fetch Project Gutenberg's published catalogue and build the hub's directory from it.

The catalogue is the one part of Project Gutenberg a hub can carry in full. Every work
Gutenberg has, with its title, author, language and subjects, is 21 MB of CSV -- against tens
of gigabytes for the texts themselves. A hub that holds it can tell a reader that a book
exists, what it is called and who wrote it, even when it does not have the book.

This uses the catalogue feed, which is the route Gutenberg's own robot-access policy points
automated users at. It is one request, not seventy-nine thousand.
"""

from __future__ import annotations

import argparse
import gzip
import shutil
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_content.catalogue import build_catalogue  # noqa: E402
from villagewell_content.index import write_json  # noqa: E402

CATALOGUE_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
POLICY_URL = "https://www.gutenberg.org/policy/robot_access.html"
USER_AGENT = "enable-ai-catalogue-builder/0.1 (offline library project)"


def fetch_catalogue(url, destination, opener=None):
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with opener(request, timeout=300) as response:
        payload = response.read()
    archive = destination.with_suffix(destination.suffix + ".gz")
    archive.write_bytes(payload)
    with gzip.open(archive, "rb") as compressed:
        with open(destination, "wb") as plain:
            shutil.copyfileobj(compressed, plain)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="build-gutenberg-catalogue",
        description="Build the hub's searchable directory of every Project Gutenberg work.",
    )
    parser.add_argument("--output", required=True, help="where to write the catalogue database")
    parser.add_argument(
        "--cache-dir",
        default=".build/gutenberg-cache",
        help="where to keep the fetched CSV, so a rebuild needs no network",
    )
    parser.add_argument("--retrieved-at", help="override the fetch date for a repeatable build")
    parser.add_argument("--record", help="where to write the build record JSON")
    args = parser.parse_args(argv)

    csv_path = Path(args.cache_dir) / "pg_catalog.csv"
    started = time.time()
    if csv_path.is_file():
        fetched = False
    else:
        fetch_catalogue(CATALOGUE_URL, csv_path)
        fetched = True
    fetch_seconds = time.time() - started

    built = time.time()
    result = build_catalogue(
        csv_path,
        args.output,
        CATALOGUE_URL,
        args.retrieved_at or date.today().isoformat(),
    )
    build_seconds = time.time() - built

    record = {
        "schema": "enable-ai/content-catalogue-build-record/1",
        "source_url": CATALOGUE_URL,
        "policy_url": POLICY_URL,
        "retrieved_at": args.retrieved_at or date.today().isoformat(),
        "measurements": {
            "works": result["works"],
            "csv_bytes": csv_path.stat().st_size,
            "catalogue_bytes": Path(args.output).stat().st_size,
            "fetched_over_network": fetched,
            "fetch_seconds": round(fetch_seconds, 1),
            "build_seconds": round(build_seconds, 1),
        },
    }
    if args.record:
        write_json(record, Path(args.record))

    print(
        "catalogue: {works} works, {csv:.1f} MB of CSV into a {db:.1f} MB directory".format(
            works=result["works"],
            csv=record["measurements"]["csv_bytes"] / 1048576.0,
            db=record["measurements"]["catalogue_bytes"] / 1048576.0,
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
