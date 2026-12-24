"""Command line entry point: ``villagewell-detect``."""

from __future__ import annotations

import argparse
import json
import sys

from . import probe as probe_module
from .select import select_backend


def _human(selection):
    lines = [
        f"backend: {selection['backend']}",
        f"device:  {selection.get('device') or 'unknown'}",
    ]

    plan = selection["model_plan"]
    lines.append(
        f"model:   {plan['model']} ({plan['params']}), fits {plan['fits']}, "
        f"{plan['offload']}"
    )
    lines.append(
        f"budget:  {plan['budget_bytes'] / 1024**3:.1f} GiB of {plan['budget_pool']} "
        f"after a {plan['reserved_bytes'] / 1024**3:.1f} GiB runtime reserve"
    )
    lines.append(
        f"admit:   require {plan['admission']['min_available_bytes'] / 1024**3:.1f} GiB "
        f"of {plan['budget_pool']} currently available; downgrade or reject before swapping"
    )
    if plan.get("capped"):
        lines.append(f"  ! {plan['capped']}")
    if plan.get("warning"):
        lines.append(f"  ! {plan['warning']}")

    lines.append("")
    lines.append("considered:")
    for entry in selection["considered"]:
        if entry["eligible"] and entry.get("eligible_but_unvalidated"):
            mark = "~"
        elif entry["eligible"]:
            mark = "+"
        else:
            mark = "-"
        lines.append(f"  {mark} {entry['backend']:<7} {entry['reason']}")

    for warning in selection["warnings"]:
        lines.append("")
        lines.append(f"! {warning['code']}: {warning['detail']}")

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-detect",
        description="Detect hardware and choose a llama.cpp backend.",
    )
    parser.add_argument(
        "--from",
        dest="from_file",
        metavar="PROBE.json",
        help="select against a saved probe result instead of this machine",
    )
    parser.add_argument(
        "--probe-only",
        action="store_true",
        help="emit the probe result and stop — use this to capture a fixture",
    )
    parser.add_argument(
        "--backend",
        choices=("metal", "cuda", "rocm", "vulkan", "cpu"),
        help="force a backend; the automatic choice is still reported",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    result = probe_module.load(args.from_file) if args.from_file else probe_module.probe()

    if args.probe_only:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    try:
        selection = select_backend(result, force=args.backend)
    except ValueError as exc:
        print(f"villagewell-detect: {exc}", file=sys.stderr)
        return 2

    if args.json:
        json.dump(selection, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(_human(selection))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
