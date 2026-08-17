"""What a follow-up question costs over a first one, on the machine it is run on.

A conversation on this hardware is a question about the prompt. Every turn resends its history
and every character of it is read into the model again before the next word appears, so the
number that decides whether follow-ups are usable on a hub is not the plumbing's overhead --
it is the prompt-eval time on turn two, and whether `llama-server` still has the conversation's
prefix in its KV cache when it arrives.

This asks a first question and then a follow-up to it, through the same `AnswerDesk` the
interface uses, and records what each of the two answers cost. It then asks the endpoint
directly with the same prompts and `cache_prompt` off, which is what attributes a wait to
prompt processing rather than to generation: the desk streams, and a streamed response carries
no timings.

A third question is asked as a control -- the follow-up's own words with no thread behind them
-- because "a follow-up is slower" is only interesting against what those words cost alone.

Nothing here is a fixture. It needs a real library with a real index and a real model endpoint,
and it records the machine it ran on.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from enable_ai_content.answer import direct_request_body, request_body  # noqa: E402
from enable_ai_web.ask import AnswerDesk, MAX_HISTORY_CHARS, open_indexes  # noqa: E402
from enable_ai_web.library import load_packs  # noqa: E402


def settle(desk, key, timeout=900):
    """Wait for both passes, and report when each of them landed."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        record = desk.get(key)
        if record and record["status"] != "working":
            if record.get("library_status") != "working":
                return record
        time.sleep(0.1)
    raise SystemExit("the answer never settled")


def turn(desk, question, after=None, on=None):
    """Ask one question and wait for both answers.

    Returns what goes in the record and the record itself: the passages are wanted later, with
    their text, and their text is exactly what should not be written into a measurement file.
    """
    asked = time.monotonic()
    record = desk.ask(question, after=after, on=on)
    passages = time.monotonic() - asked
    settled = settle(desk, record["key"])
    summary = {
        "question": question,
        "key": settled["key"],
        "url": settled["url"],
        "following": settled["following"],
        "thread_questions": [item["question"] for item in settled["thread"]],
        "thread_chars": sum(
            len(item["question"]) + len(item["answer"]) for item in settled["thread"]
        ),
        "retrieval_query": settled["retrieval_query"],
        "retrieval_seconds": round(passages, 3),
        "hits": [
            {
                "id": hit["citation"]["id"],
                "title": hit["citation"]["title"],
                "lines": [hit["citation"]["line_start"], hit["citation"]["line_end"]],
                "score": round(hit["score"], 3),
            }
            for hit in settled["hits"]
        ],
        # What the reader watches for: the first word of the model's own answer.
        "first_word_seconds": (
            round(settled["first_token_seconds"], 3)
            if settled.get("first_token_seconds")
            else None
        ),
        "answer_seconds": (
            round(settled["wall_seconds"], 3) if settled.get("wall_seconds") else None
        ),
        "answer_chars": len(settled.get("answer") or ""),
        "answer": settled.get("answer"),
        "library_status": settled.get("library_status"),
        "library_seconds": (
            round(settled["library_seconds"], 3) if settled.get("library_seconds") else None
        ),
        "library_answer": settled.get("library_answer"),
        "status": settled["status"],
    }
    return summary, settled


def timings(endpoint, body, timeout=900):
    """One non-streamed call, for the numbers a streamed one cannot report.

    `cache_prompt` is off on purpose. The point of this call is to attribute a wait to reading
    the prompt in, and a cached prefix would report a prompt that cost nothing because it had
    already been paid for by the run above.
    """
    payload = dict(body, stream=False, cache_prompt=False)
    request = urllib.request.Request(
        "{0}/v1/chat/completions".format(endpoint.rstrip("/")),
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        answer = json.load(response)
    wall = time.monotonic() - started
    reported = answer.get("timings") or {}
    return {
        "wall_seconds": round(wall, 3),
        "prompt_tokens": reported.get("prompt_n"),
        "prompt_seconds": (
            round(reported["prompt_ms"] / 1000.0, 3) if reported.get("prompt_ms") else None
        ),
        "prompt_per_second": (
            round(reported["prompt_per_second"], 2)
            if reported.get("prompt_per_second")
            else None
        ),
        "generated_tokens": reported.get("predicted_n"),
        "generated_seconds": (
            round(reported["predicted_ms"] / 1000.0, 3)
            if reported.get("predicted_ms")
            else None
        ),
        "generated_per_second": (
            round(reported["predicted_per_second"], 2)
            if reported.get("predicted_per_second")
            else None
        ),
    }


def endpoint_facts(endpoint):
    """What the model service says about itself: the model loaded, and how many slots."""
    facts = {}
    for path, keys in (
        ("/props", ("model_path", "default_generation_settings", "total_slots")),
        ("/v1/models", ("data",)),
    ):
        try:
            with urllib.request.urlopen(
                "{0}{1}".format(endpoint.rstrip("/"), path), timeout=30
            ) as response:
                payload = json.load(response)
        except Exception as exc:  # noqa: BLE001 -- a missing endpoint is not a failed run
            facts[path] = "unavailable: {0}".format(exc)
            continue
        if path == "/props":
            settings = payload.get("default_generation_settings") or {}
            facts["model_path"] = payload.get("model_path")
            facts["total_slots"] = payload.get("total_slots")
            facts["n_ctx_per_slot"] = settings.get("n_ctx")
        else:
            facts["models"] = [item.get("id") for item in payload.get("data") or []]
    return facts


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def machine_facts(model_file=None):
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
    if model_file:
        facts["model_file"] = str(model_file)
        facts["model_sha256"] = file_hash(model_file)
    return facts


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="measure-follow-up-wait",
        description="What a follow-up question costs over a first one.",
    )
    parser.add_argument("--library-root", required=True)
    parser.add_argument("--endpoint", required=True, help="the OpenAI-compatible model service")
    parser.add_argument("--question", required=True)
    parser.add_argument("--follow-up", required=True)
    parser.add_argument("--on", default="model", choices=("model", "books"))
    parser.add_argument("--model", default="qwen3-4b-q4_k_m")
    parser.add_argument("--model-file", default=None, help="hashed into the record")
    parser.add_argument(
        "--server-command",
        default=None,
        help=(
            "how the model service was started, recorded verbatim. A measurement has to name "
            "the command line, and nothing this process can see reports it: the service may "
            "be on another machine."
        ),
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)

    packs = load_packs(Path(args.library_root))
    desk = AnswerDesk(open_indexes(packs), endpoint=args.endpoint, model=args.model)
    try:
        first, first_record = turn(desk, args.question)
        second, _ = turn(desk, args.follow_up, after=first["key"], on=args.on)
        # The control: the same words, asked of a hub that remembers nothing.
        alone, _ = turn(desk, args.follow_up)

        history = [
            {"question": first["question"], "answer": first["answer"]},
        ]
        attribution = {
            "first_question": timings(
                args.endpoint, direct_request_body(args.question, args.model)
            ),
            "follow_up_with_thread": timings(
                args.endpoint,
                direct_request_body(args.follow_up, args.model, history=history),
            ),
            "follow_up_alone": timings(
                args.endpoint, direct_request_body(args.follow_up, args.model)
            ),
            # With the passages really in it. An empty context block would report a prompt of
            # seventy tokens for a pass that costs seven hundred, which is the one number on
            # this page somebody would quote.
            "grounded_first_question": timings(
                args.endpoint,
                request_body(
                    args.question,
                    {"query": first["retrieval_query"], "hits": first_record["hits"]},
                    args.model,
                ),
            ),
            "grounded_follow_up": timings(
                args.endpoint,
                request_body(
                    args.follow_up,
                    {"query": second["retrieval_query"], "hits": first_record["hits"]},
                    args.model,
                    prior_questions=second["thread_questions"],
                ),
            ),
        }
    finally:
        desk.close()

    record = {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": machine_facts(args.model_file),
        "endpoint": dict(endpoint_facts(args.endpoint), command_line=args.server_command),
        "library_root": args.library_root,
        "packs": [
            {"id": pack.get("id"), "titles": len(pack.get("titles") or [])} for pack in packs
        ],
        "max_history_chars": MAX_HISTORY_CHARS,
        "turns": {"first": first, "follow_up": second, "follow_up_alone": alone},
        "prompt_attribution": attribution,
    }
    Path(args.output).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    print("first question:    first word {0}s, answer {1}s, citations {2}s".format(
        first["first_word_seconds"], first["answer_seconds"], first["library_seconds"]
    ))
    print("follow-up:         first word {0}s, answer {1}s, citations {2}s".format(
        second["first_word_seconds"], second["answer_seconds"], second["library_seconds"]
    ))
    print("the same words alone: first word {0}s".format(alone["first_word_seconds"]))
    print("wrote {0}".format(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
