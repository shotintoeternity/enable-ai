"""What `/search` costs on the machine it is run on, over a real index.

The row this measures exists because the only way to touch the hub's full-text index used to be
to ask a question, which meant waiting on a model. So the number that matters is the whole
request a reader waits for -- the page, not the query -- and it has to be taken over a real
index, because the thing that makes searching expensive at archive scale is the size of the
posting lists the planner walks.

Three things are recorded per question, and each answers something a fixture cannot:

- **The whole page**, rendered as the server renders it. A reader waits for markup and passage
  text read back off disk, not for a SELECT.
- **The retrieval alone**, so the page's own cost can be separated from the index's.
- **The plan**: which words were searched for, which were dropped as ordinary English before
  the planner ran, which the planner set aside as too common in this library, and which rung
  answered. This is what the page shows a reader, so it is what a measurement has to check is
  true of a real library rather than of a nine-chunk fixture.

Ten results are compared against the three a model's prompt gets, because they are not the same
query: the planner widens whenever a rung returns fewer than the limit, so asking for ten walks
further down the rungs than asking for three.

Nothing here is a fixture and nothing here needs a model. It records the machine it ran on.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_web.ask import SEARCH_RESULTS, AnswerDesk, open_indexes  # noqa: E402
from villagewell_web.library import load_packs  # noqa: E402
from villagewell_web.server import HubInterface, hub_config  # noqa: E402

#: The reader questions `measurements/wp3-search-at-scale/` was timed against, so the two
#: measurements can be read side by side, plus two typed as a reader searching would type them
#: rather than as a reader asking would -- words, not a sentence.
QUESTIONS = (
    "how do you treat a snake bite",
    "how do I make drinking water safe to drink",
    "what should be done for a broken arm",
    "how is soap made from ash and fat",
    "why does bread rise",
    "what are the signs of malaria",
    "snake bite treatment",
    "splint broken arm",
)


def machine_facts():
    facts = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "processors": None,
        "memory_kb": None,
    }
    try:
        facts["processors"] = int(subprocess.check_output(["nproc"]).decode().strip())
    except Exception:  # noqa: BLE001
        pass
    try:
        meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
        facts["memory_kb"] = int(meminfo.split("\n")[0].split()[1])
    except Exception:  # noqa: BLE001
        pass
    return facts


def library_facts(library_root, packs):
    index_bytes = 0
    for pack in packs:
        index = pack["root"] / "index.sqlite3"
        if index.is_file():
            index_bytes += index.stat().st_size
    return {
        "library_root": str(library_root),
        "packs": [pack.get("id") for pack in packs],
        "titles": sum(len(pack.get("titles") or []) for pack in packs),
        "index_bytes": index_bytes,
    }


def plan_facts(account):
    """The plan as the page shows it, not as the planner holds it."""
    packs = []
    for entry in account.get("packs") or []:
        plan = entry["plan"]
        answered = plan.get("answered_by") or {}
        rungs = plan.get("rungs") or []
        packs.append(
            {
                "pack": entry["pack"].get("id"),
                "searched_for": list(answered.get("terms") or []),
                "operator": answered.get("operator"),
                "set_aside_as_common": list(plan.get("dropped") or []),
                "rungs_tried": [
                    {
                        "operator": rung["operator"],
                        "terms": rung["terms"],
                        "hits": rung.get("hits"),
                    }
                    for rung in rungs
                    if "hits" in rung
                ],
                "strict_rung_hits": rungs[0].get("hits") if rungs else None,
            }
        )
    return {
        "typed": account.get("typed"),
        "not_searched_for": account.get("everyday"),
        "packs": packs,
    }


def timed(call, repeat):
    """One warm run reported, and the spread over `repeat` of them.

    The first call is thrown away deliberately: it opens files and warms the page cache, and
    every reader after the first one on a running hub gets the warm path. What a cold hub costs
    is a different measurement and is taken in `measurements/wp3-search-at-scale/`.
    """
    call()
    times = []
    for _ in range(repeat):
        started = time.monotonic()
        result = call()
        times.append(time.monotonic() - started)
    return result, {
        "seconds": round(statistics.median(times), 4),
        "fastest_seconds": round(min(times), 4),
        "slowest_seconds": round(max(times), 4),
        "runs": repeat,
    }


def measure(interface, desk, question, repeat):
    page, page_timing = timed(
        lambda: interface.respond("/search", {"q": [question]}), repeat
    )
    found, retrieval_timing = timed(lambda: desk.look_up(question), repeat)
    hits, account = found
    prompt_hits, prompt_timing = timed(lambda: desk.find(question), repeat)

    return {
        "question": question,
        "page": dict(page_timing, bytes=len(page.body), status=page.status),
        "retrieval": dict(retrieval_timing, passages=len(hits)),
        # What the same words cost when they are being retrieved for a model instead: fewer
        # results, and a plan that stops at a higher rung.
        "for_a_model": dict(prompt_timing, passages=len(prompt_hits)),
        "plan": plan_facts(account),
        "titles": [hit["citation"]["title"] for hit in hits],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument(
        "--question", action="append", dest="questions",
        help="Ask this instead of the standard set. Repeatable.",
    )
    args = parser.parse_args(argv)

    packs = load_packs(args.library_root)
    hub = hub_config()
    interface = HubInterface(hub, args.library_root, endpoint=None)
    desk = interface.desk
    if not desk.searchable:
        raise SystemExit("nothing under {0} carries an index".format(args.library_root))

    questions = args.questions or list(QUESTIONS)
    started = time.time()
    results = [measure(interface, desk, question, args.repeat) for question in questions]

    record = {
        "measurement": "wp5-search-page",
        "taken_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(started)),
        "machine": machine_facts(),
        "library": library_facts(args.library_root, packs),
        "results_per_search": SEARCH_RESULTS,
        "results_for_a_model": desk.limit,
        "questions": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    for result in results:
        print(
            "{0:>8.1f} ms page  {1:>8.1f} ms retrieval  {2:>2} passages  {3}".format(
                result["page"]["seconds"] * 1000,
                result["retrieval"]["seconds"] * 1000,
                result["retrieval"]["passages"],
                result["question"],
            )
        )
    print("written: {0}".format(args.output))
    desk.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
