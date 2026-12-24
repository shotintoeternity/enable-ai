"""Command line entry point for runtime request admission."""

from __future__ import annotations

import argparse
import json
import sys

from villagewell_detect.probe import load
from villagewell_detect.select import GIB, select_backend

from .admission import MODE_ORDER, admit_request


def _read_selection(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _human(decision):
    lines = [
        f"status:  {decision['status']}",
        f"mode:    {decision['requested_mode']} -> {decision['admitted_mode'] or 'none'}",
        f"model:   {decision['model_alias'] or 'none'}",
        f"reason:  {decision['reason_code']}",
        f"client:  {decision['feedback']}",
    ]
    admission = decision["admission"]
    if "required_bytes" in admission:
        lines.append(
            f"memory:  {admission['available_bytes'] / GIB:.1f} GiB available, "
            f"{(admission['required_bytes'] + admission.get('extra_headroom_bytes', 0)) / GIB:.1f} GiB required"
        )
    lines.append(
        f"queue:   {admission['queued_cost']} queued cost, "
        f"{admission['expected_wait_seconds']:.1f}s expected wait"
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-runtime",
        description="Apply runtime admission policy to a user request mode.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    admit = subcommands.add_parser("admit", help="admit, downgrade or reject one request")
    source = admit.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--from",
        dest="from_file",
        metavar="PROBE.json",
        help="select against a saved probe result before admitting the request",
    )
    source.add_argument(
        "--selection",
        help="selection JSON produced by villagewell-detect --json",
    )
    admit.add_argument("--mode", choices=MODE_ORDER, default="quick")
    admit.add_argument("--available-bytes", type=int, help="current available memory bytes")
    admit.add_argument("--available-gib", type=float, help="current available memory in GiB")
    admit.add_argument("--queued-cost", type=int, default=0)
    admit.add_argument("--seconds-per-cost-unit", type=float, default=6.0)
    admit.add_argument(
        "--installed-model",
        action="append",
        dest="installed_models",
        help="installed model tier id; repeatable, defaults to all tiers at or below the selected tier",
    )
    admit.add_argument("--json", action="store_true", help="machine-readable output")

    args = parser.parse_args(argv)

    if args.command == "admit":
        if args.available_bytes is None and args.available_gib is None:
            parser.error("admit requires --available-bytes or --available-gib")
        available = (
            args.available_bytes
            if args.available_bytes is not None
            else int(args.available_gib * GIB)
        )
        selection = (
            select_backend(load(args.from_file))
            if args.from_file
            else _read_selection(args.selection)
        )
        pool = selection["model_plan"]["budget_pool"]
        decision = admit_request(
            selection,
            args.mode,
            {
                f"{pool}_available_bytes": available,
                "queued_cost": args.queued_cost,
                "seconds_per_cost_unit": args.seconds_per_cost_unit,
            },
            installed_models=args.installed_models,
        )
        if args.json:
            json.dump(decision, sys.stdout, indent=2, sort_keys=True)
            sys.stdout.write("\n")
        else:
            print(_human(decision))
        return 0

    parser.error(f"unknown command: {args.command}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

