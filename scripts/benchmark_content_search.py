"""Time content-index search on a real pack, and say what machine the numbers came from.

    python3 scripts/benchmark_content_search.py /library/pack-full/index.sqlite3 \
        --output measurements/wp3-search-at-scale/search-at-scale.json

The measurement this exists for is on the whole Project Gutenberg archive: 49 million chunks
behind a 17 GB index, where the first query path took half a second for an ordinary question
and nearly two for a common word. A fixture cannot show that. So this harness runs against
whatever index it is pointed at, and records the index it used and the machine it ran on
beside every number, because a search timing without those two facts is not a measurement.

Cold and warm are reported separately and mean different things. **Warm** is the median of
repeated runs with the index's pages in the page cache, and is the cost of the query itself.
**Cold** is the first run, and on a 17 GB index over network storage it is mostly the disk.
`--drop-caches` makes cold honest by emptying the page cache before each query; it needs root
and Linux, and without it the first-run column is only cold for the first query that touches a
given term.

Standard library only, like everything else here.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from villagewell_content.store import ContentIndex  # noqa: E402

#: What an ordinary reader asks, plus the single terms the archive-scale measurement in
#: `measurements/wp3-gutenberg-full-archive/full-archive.md` reported, so a new run can be put
#: beside the old one term for term rather than compared across different questions.
DEFAULT_QUERIES = [
    # Single terms, from the first archive-scale measurement.
    "photosynthesis",
    "zoroastrianism",
    "quinine",
    "ship",
    # Short topical queries, from the same measurement.
    "steam engine piston",
    "malaria mosquito treatment",
    # Questions in the shape a reader actually types them, which is the case the first
    # measurement did not cover: ordinary words the stopword list does not remove.
    "how do you treat a snake bite",
    "what did sailors eat on long voyages",
    "why does bread rise when you bake it",
    "how is soap made from ash and fat",
    "what causes the tides in the sea",
    "how do bees make honey in the hive",
]


def drop_caches():
    """Empty the page cache so the next read comes off the disk. Linux and root only."""
    if platform.system() != "Linux":
        raise SystemExit("--drop-caches needs Linux; this is " + platform.system())
    subprocess.run(["sync"], check=True)
    try:
        with open("/proc/sys/vm/drop_caches", "w", encoding="ascii") as fh:
            fh.write("3\n")
    except OSError as exc:
        raise SystemExit("--drop-caches needs root: {0}".format(exc))


def machine():
    """The machine a number was taken on, recorded with the number rather than in prose."""
    facts = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpus": os.cpu_count(),
    }
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    facts["memory_gib"] = round(int(line.split()[1]) / (1024 * 1024), 1)
                    break
    except OSError:
        pass
    try:
        facts["load_1min"] = round(os.getloadavg()[0], 2)
    except OSError:
        pass
    return facts


def resident_mib():
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def time_query(index, query, limit, repeats, cold):
    """One query: the first run, then `repeats` warm ones. Returns the timings and the plan."""
    if cold:
        drop_caches()

    start = time.perf_counter()
    hits, plan = index.search_with_plan(query, limit=limit)
    first = time.perf_counter() - start

    warm = []
    for _ in range(repeats):
        start = time.perf_counter()
        hits, plan = index.search_with_plan(query, limit=limit)
        warm.append(time.perf_counter() - start)
    warm.sort()

    return {
        "query": query,
        "hits": len(hits),
        "first_seconds": round(first, 4),
        "warm_median_seconds": round(warm[len(warm) // 2], 4),
        "warm_max_seconds": round(warm[-1], 4),
        "kept": plan.get("kept"),
        "dropped": plan.get("dropped"),
        "answered_by": plan.get("answered_by"),
        "rungs_tried": len([r for r in plan.get("rungs", []) if "hits" in r]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("index", help="content index database to search")
    parser.add_argument("--pack-root", help="where the artifacts are, if not beside the index")
    parser.add_argument("--limit", type=int, default=5, help="hits per query")
    parser.add_argument("--repeats", type=int, default=5, help="warm runs per query")
    parser.add_argument("--queries", help="file of queries, one per line; default is the built-in set")
    parser.add_argument(
        "--drop-caches",
        action="store_true",
        help="empty the page cache before each query, so the first run is really cold",
    )
    parser.add_argument("--output", help="write the record here as JSON as well as to stdout")
    args = parser.parse_args(argv)

    if args.queries:
        queries = [
            line.strip()
            for line in Path(args.queries).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
    else:
        queries = list(DEFAULT_QUERIES)

    index_path = Path(args.index)
    started = time.perf_counter()
    open_start = time.perf_counter()
    index = ContentIndex(index_path, pack_root=args.pack_root)
    open_seconds = time.perf_counter() - open_start

    try:
        results = []
        for query in queries:
            record = time_query(index, query, args.limit, args.repeats, args.drop_caches)
            results.append(record)
            print(json.dumps(record), flush=True)

        warm = sorted(r["warm_median_seconds"] for r in results)
        report = {
            "index": {
                "path": str(index_path),
                "size_bytes": index_path.stat().st_size,
                "chunks": index.chunk_count,
                "pack": index.pack.get("id"),
                "built_at": index.built_at,
            },
            "machine": machine(),
            "settings": {
                "limit": args.limit,
                "repeats": args.repeats,
                "caches_dropped_per_query": args.drop_caches,
            },
            "open_seconds": round(open_seconds, 4),
            "resident_mib": resident_mib(),
            "queries": results,
            "warm_median_of_medians_seconds": round(warm[len(warm) // 2], 4),
            "warm_slowest_seconds": round(warm[-1], 4),
            "wall_seconds": round(time.perf_counter() - started, 1),
        }
    finally:
        index.close()

    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
