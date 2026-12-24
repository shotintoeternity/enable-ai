"""Run the WP2 endpoint benchmark and write self-contained JSONL rows.

Examples:

    python3 scripts/benchmark_endpoint.py --model qwen3-8b-q4_k_m --plan-only
    python3 scripts/benchmark_endpoint.py 8081 --model qwen3-8b-q4_k_m \
        --model-file models/Qwen3-8B-Q4_K_M.gguf \
        --server-command 'llama-server -m models/Qwen3-8B-Q4_K_M.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 99 --no-webui' \
        --output measurements/qwen3-8b-metal.jsonl

The endpoint must already be running. This script times it, records the selector's decision,
captures the model artifact and host state beside every row, and writes one JSON object per
benchmark case.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from villagewell_detect import benchmark


def _base_url(port_or_url):
    if port_or_url.startswith("http://") or port_or_url.startswith("https://"):
        return port_or_url.rstrip("/")
    return f"http://127.0.0.1:{port_or_url}"


def _selection(args):
    probe = benchmark.load_probe(args.from_file)
    return probe, benchmark.select_for_probe(probe, force_backend=args.backend)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="benchmark-endpoint",
        description="Benchmark a running local OpenAI-compatible endpoint.",
    )
    parser.add_argument(
        "endpoint",
        nargs="?",
        help="port or base URL for the running endpoint; omitted with --plan-only",
    )
    parser.add_argument("--model", required=True, help="model label or GGUF basename")
    parser.add_argument(
        "--model-file",
        help="GGUF file served by the endpoint; required for real benchmark rows",
    )
    parser.add_argument(
        "--server-command",
        help="exact command line used to start the endpoint; required for real benchmark rows",
    )
    parser.add_argument(
        "--from",
        dest="from_file",
        metavar="PROBE.json",
        help="use a saved probe result instead of probing this machine",
    )
    parser.add_argument(
        "--backend",
        choices=("metal", "cuda", "rocm", "vulkan", "cpu"),
        help="force the backend in the recorded selector output",
    )
    parser.add_argument(
        "--output",
        default="-",
        help="JSONL output path; default is stdout",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="print the benchmark plan and do not contact an endpoint",
    )
    parser.add_argument("--notes", default="", help="free-form note copied to every row")
    args = parser.parse_args(argv)

    probe, selection = _selection(args)

    if not args.plan_only:
        if not args.endpoint:
            parser.error("endpoint is required unless --plan-only is set")
        if not args.model_file:
            parser.error("--model-file is required unless --plan-only is set")
        if not args.server_command:
            parser.error("--server-command is required unless --plan-only is set")

    model = benchmark.model_artifact(args.model, args.model_file)

    if args.plan_only:
        json.dump(benchmark.benchmark_plan(probe, selection, model), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0

    base_url = _base_url(args.endpoint)
    if args.output == "-":
        out = sys.stdout
    else:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out = open(output_path, "w", encoding="utf-8")
    try:
        for case in benchmark.benchmark_cases(args.model):
            response, wall = benchmark.call_endpoint(base_url, case)
            row = benchmark.benchmark_row(
                model,
                base_url,
                args.server_command,
                probe,
                selection,
                case,
                response,
                wall,
                args.notes,
            )
            json.dump(row, out, sort_keys=True)
            out.write("\n")
            out.flush()
    finally:
        if out is not sys.stdout:
            out.close()

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
