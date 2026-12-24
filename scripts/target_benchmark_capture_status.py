"""Report WP2 target benchmark capture status.

This command answers one narrow question: which target rows are still constructed or missing
measured JSONL, and which rows pass the strict capture validator.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_detect.probe import load as load_probe  # noqa: E402
from villagewell_detect.select import select_backend  # noqa: E402
from scripts import target_benchmark_table  # noqa: E402
from scripts import validate_benchmark_capture  # noqa: E402


REAL_TARGET_IDS = ("p40", "mi50", "rk3588", "pi5")


def _fixture_status(probe):
    fixture = probe.get("_fixture")
    if isinstance(fixture, dict) and fixture.get("constructed"):
        return "constructed"
    return "captured"


def _plan_command(target_id, model):
    model_file = "models/Qwen3-8B-Q4_K_M.gguf"
    if model == "qwen3-4b-q4_k_m":
        model_file = "models/Qwen3-4B-Q4_K_M.gguf"
    return (
        "make target-benchmark-capture-plan "
        f"TARGET={target_id} MODEL_FILE={model_file}"
    )


def capture_status_rows():
    rows = []
    for target in target_benchmark_table.TARGETS:
        probe_path = target["probe"]
        benchmark_path = target["benchmark"]
        probe = load_probe(ROOT / probe_path)
        selection = select_backend(probe)
        model = selection["model_plan"]["model"]
        fixture_status = _fixture_status(probe)

        status = "open"
        reason = []
        validation = None

        if fixture_status == "constructed":
            reason.append("probe is still a constructed fixture")
        if not benchmark_path:
            reason.append("benchmark JSONL is missing")
        else:
            try:
                validation = validate_benchmark_capture.validate_capture(
                    ROOT / probe_path,
                    ROOT / benchmark_path,
                )
            except (validate_benchmark_capture.CaptureError, OSError) as exc:
                reason.append(str(exc))

        if validation:
            status = "measured"
            model = validation["model"]
            backend = validation["backend"]
            rows_count = validation["rows"]
            next_action = "regenerate docs with make target-benchmark-doc"
        else:
            backend = selection["backend"]
            rows_count = 0
            next_action = _plan_command(target["id"], model)

        rows.append(
            {
                "schema": "enable-ai/target-benchmark-capture-status/1",
                "target_id": target["id"],
                "target": target["target"],
                "probe": probe_path,
                "benchmark": benchmark_path or "missing",
                "fixture": fixture_status,
                "status": status,
                "reason": "; ".join(reason) if reason else "validated measured capture",
                "backend": backend,
                "model": model,
                "rows": rows_count,
                "next_action": next_action,
            }
        )
    return rows


def incomplete_real_targets(rows):
    return [
        row["target_id"]
        for row in rows
        if row["target_id"] in REAL_TARGET_IDS and row["status"] != "measured"
    ]


def markdown_table(rows):
    lines = [
        "| Target | Probe | Benchmark rows | Status | Reason | Next action |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {target} | `{probe}` | `{benchmark}` | {status} | {reason} | `{next_action}` |".format(
                **row
            )
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit status rows as JSON")
    parser.add_argument(
        "--require-real-targets",
        action="store_true",
        help="exit non-zero until P40, MI50, RK3588 and Pi 5 have measured captures",
    )
    args = parser.parse_args(argv)

    rows = capture_status_rows()
    if args.json:
        json.dump(rows, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(markdown_table(rows))

    if args.require_real_targets:
        missing = incomplete_real_targets(rows)
        if missing:
            print(
                "missing measured real-target captures: " + ", ".join(missing),
                file=sys.stderr,
            )
            return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
