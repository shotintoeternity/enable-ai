"""Print the WP2 real-hardware benchmark capture plan for one target.

The open WP2 tasks require a real probe and JSONL benchmark rows for each target machine.
This command turns the current target table entry into the exact capture, benchmark,
validation and document-refresh commands to run on that machine.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_detect.probe import load  # noqa: E402
from villagewell_detect.select import select_backend  # noqa: E402
from scripts import target_benchmark_table  # noqa: E402


def _target_by_id(target_id):
    for target in target_benchmark_table.TARGETS:
        if target["id"] == target_id:
            return target
    valid = ", ".join(target["id"] for target in target_benchmark_table.TARGETS)
    raise ValueError(f"unknown target {target_id!r}; choose one of: {valid}")


def _server_command(model_file, backend, port, context):
    parts = [
        "llama-server",
        "-m",
        model_file,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-c",
        str(context),
    ]
    if backend != "cpu":
        parts.extend(["-ngl", "99"])
    parts.append("--no-webui")
    return " ".join(shlex.quote(part) for part in parts)


def capture_plan(target_id, model_file, port=8081, output_root="measurements", context=4096):
    target = _target_by_id(target_id)
    probe_path = target["probe"]
    probe = load(ROOT / probe_path)
    selection = select_backend(probe)
    backend = selection["backend"]
    model = selection["model_plan"]["model"]
    benchmark_path = f"{output_root.rstrip('/')}/{target_id}/{model}-{backend}.jsonl"
    server_command = _server_command(model_file, backend, port, context)

    commands = [
        f"mkdir -p {shlex.quote(str(Path(benchmark_path).parent))}",
        f"villagewell-detect --probe-only > {shlex.quote(probe_path)}",
        f"villagewell-detect --from {shlex.quote(probe_path)}",
        server_command,
        " ".join(
            [
                "python3 scripts/benchmark_endpoint.py",
                shlex.quote(str(port)),
                "--from",
                shlex.quote(probe_path),
                "--model",
                shlex.quote(model),
                "--model-file",
                shlex.quote(model_file),
                "--server-command",
                shlex.quote(server_command),
                "--output",
                shlex.quote(benchmark_path),
            ]
        ),
        " ".join(
            [
                "python3 scripts/validate_benchmark_capture.py",
                "--probe",
                shlex.quote(probe_path),
                "--benchmark",
                shlex.quote(benchmark_path),
            ]
        ),
        "python3 scripts/target_benchmark_table.py --write docs/TARGET_BENCHMARKS.md",
    ]

    return {
        "schema": "enable-ai/target-benchmark-capture-plan/1",
        "target_id": target_id,
        "target": target["target"],
        "probe": probe_path,
        "benchmark": benchmark_path,
        "backend": backend,
        "model": model,
        "model_file": model_file,
        "port": port,
        "context": context,
        "server_command": server_command,
        "commands": commands,
    }


def markdown(plan):
    lines = [
        f"# {plan['target']} Benchmark Capture Plan",
        "",
        f"- Probe: `{plan['probe']}`",
        f"- Benchmark rows: `{plan['benchmark']}`",
        f"- Backend: `{plan['backend']}`",
        f"- Model: `{plan['model']}`",
        "",
        "Run these commands from the repository root on the target machine:",
        "",
        "```sh",
    ]
    lines.extend(plan["commands"])
    lines.extend(
        [
            "```",
            "",
            "After capture, edit the probe `_fixture` block so it records `constructed: false`,",
            "the capture date, and the machine identity. The validation command must pass before",
            "the row counts as measured.",
        ]
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target",
        choices=[target["id"] for target in target_benchmark_table.TARGETS],
        help="target id from scripts/target_benchmark_table.py",
    )
    parser.add_argument("--model-file", required=True, help="GGUF path on the target machine")
    parser.add_argument("--port", type=int, default=8081, help="llama-server port")
    parser.add_argument("--context", type=int, default=4096, help="llama-server context size")
    parser.add_argument(
        "--output-root",
        default="measurements",
        help="directory where target benchmark rows will be written",
    )
    parser.add_argument("--json", action="store_true", help="emit the plan as JSON")
    args = parser.parse_args(argv)

    try:
        plan = capture_plan(
            args.target,
            args.model_file,
            port=args.port,
            output_root=args.output_root,
            context=args.context,
        )
    except ValueError as exc:
        print(f"target-benchmark-capture-plan: {exc}", file=sys.stderr)
        return 2

    if args.json:
        json.dump(plan, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(markdown(plan))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
