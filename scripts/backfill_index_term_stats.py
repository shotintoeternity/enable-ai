"""Upgrade a content index from version 2 to version 3, in place.

    python3 scripts/backfill_index_term_stats.py /library/pack-full/index.sqlite3

Version 3 differs from version 2 by one table: how many chunks each common term appears in.
The query planner cannot work without it -- see `docs/RETRIEVAL.md` -- and it is derived
entirely from the index that is already there, so an index does not have to be rebuilt to
gain it. On the whole Project Gutenberg archive that is the difference between one pass over
the term index and 117 minutes of rebuilding.

The pass reads FTS5's vocabulary, which means reading the term index end to end. It writes a
table measured in megabytes next to an index measured in gigabytes.

The schema version and the statistics are committed together. An index that this script has
not finished with is still a version 2 index, and still refused, rather than a version 3 index
with no statistics in it -- which would plan every query as though every word were rare.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from villagewell_content import CONTENT_INDEX_SCHEMA  # noqa: E402
from villagewell_content.store import write_term_stats  # noqa: E402

PREVIOUS_SCHEMA = "enable-ai/content-index/2"

TERM_STAT_SQL = """
CREATE TABLE IF NOT EXISTS term_stat (
    term   TEXT PRIMARY KEY,
    chunks INTEGER NOT NULL
);
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("index", help="the index database to upgrade in place")
    parser.add_argument(
        "--force",
        action="store_true",
        help="recompute the statistics even if the index is already version 3",
    )
    parser.add_argument("--output", help="write the record of this run here as JSON")
    args = parser.parse_args(argv)

    path = Path(args.index)
    if not path.is_file():
        raise SystemExit("no index at {0}".format(path))

    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    try:
        meta = {
            row["key"]: row["value"]
            for row in connection.execute("SELECT key, value FROM meta").fetchall()
        }
    except sqlite3.DatabaseError as exc:
        raise SystemExit("{0} is not a content index: {1}".format(path, exc))

    schema = meta.get("schema")
    if schema == CONTENT_INDEX_SCHEMA and not args.force:
        print("{0} is already {1}; nothing to do".format(path, schema))
        return 0
    if schema not in (PREVIOUS_SCHEMA, CONTENT_INDEX_SCHEMA):
        raise SystemExit(
            "{0} is {1}; this upgrades {2} to {3}".format(
                path, schema, PREVIOUS_SCHEMA, CONTENT_INDEX_SCHEMA
            )
        )

    chunks = int(meta.get("chunks", 0))
    if chunks <= 0:
        raise SystemExit("{0} records no chunk count; refusing to guess the floor".format(path))

    started = time.perf_counter()
    connection.executescript(TERM_STAT_SQL)
    floor, written = write_term_stats(connection, chunks)
    connection.execute(
        "INSERT INTO meta (key, value) VALUES ('term_stat_floor', ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(floor),),
    )
    connection.execute(
        "UPDATE meta SET value = ? WHERE key = 'schema'", (CONTENT_INDEX_SCHEMA,)
    )
    connection.commit()
    seconds = time.perf_counter() - started

    commonest = connection.execute(
        "SELECT term, chunks FROM term_stat ORDER BY chunks DESC LIMIT 25"
    ).fetchall()
    connection.close()

    record = {
        "index": str(path),
        "schema": CONTENT_INDEX_SCHEMA,
        "chunks": chunks,
        "term_stat_floor": floor,
        "common_terms": written,
        "seconds": round(seconds, 1),
        "index_size_bytes": path.stat().st_size,
        "commonest_terms": [
            {"term": row["term"], "chunks": row["chunks"], "share": round(row["chunks"] / chunks, 4)}
            for row in commonest
        ],
    }
    text = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
