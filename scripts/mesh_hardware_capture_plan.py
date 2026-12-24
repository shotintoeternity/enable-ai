"""Print WP4 hardware capture plans for real mesh runs.

The local mesh proof is intentionally transport-free. This command turns that proof into
repeatable field runbooks: one for a LoRa text message crossing real radios, and one for a
data-tier bundle surviving an interrupted real link. Adapter-specific radio or network setup
still happens outside the repo, but the repository-owned commands and evidence paths stay
fixed.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path


SCHEMA = "enable-ai/mesh-hardware-capture-plan/1"


def _quote(value):
    return shlex.quote(str(value))


def _command(*parts):
    return " ".join(_quote(part) for part in parts)


def _redirect(command, output):
    return f"{command} > {_quote(output)}"


def _lora_plan(
    output_root,
    *,
    run_id,
    sender,
    receiver,
    body,
    message_id,
    created_at,
):
    root = Path(output_root) / run_id
    sender_spool = root / sender
    receiver_spool = root / receiver
    logs = root / "logs"
    radio = root / "radio"
    radio_out = radio / "sender-out.jsonl"
    radio_in = radio / "receiver-in.jsonl"

    commands = [
        _command("mkdir", "-p", sender_spool, receiver_spool, logs, radio),
        _command(
            "villagewell-mesh",
            "lora-enqueue",
            "--spool",
            sender_spool,
            "--from",
            sender,
            "--to",
            receiver,
            "--message-id",
            message_id,
            "--created-at",
            created_at,
            "--body",
            body,
        ),
        _redirect(
            _command(
                "villagewell-mesh",
                "lora-status",
                "--spool",
                sender_spool,
                "--now",
                created_at,
            ),
            logs / "sender-before-handoff.json",
        ),
        _redirect(
            _command(
                "villagewell-mesh",
                "lora-handoff",
                "--spool",
                sender_spool,
                "--radio-out",
                radio_out,
                "--radio-id",
                "meshtastic-radio-a",
                "--now",
                created_at,
            ),
            logs / "sender-handoff.json",
        ),
        (
            "# Send radio/sender-out.jsonl over the real LoRa adapter, then save the "
            "received envelopes as radio/receiver-in.jsonl."
        ),
        _redirect(
            _command(
                "villagewell-mesh",
                "lora-receive",
                "--spool",
                receiver_spool,
                "--radio-in",
                radio_in,
                "--received-at",
                created_at,
            ),
            logs / "receiver-receive.json",
        ),
        _redirect(
            _command("villagewell-mesh", "lora-status", "--spool", receiver_spool),
            logs / "receiver-after-receive.json",
        ),
    ]

    evidence = [
        str(sender_spool / "outbox/messages.jsonl"),
        str(receiver_spool / "inbox/messages.jsonl"),
        str(radio_out),
        str(radio_in),
        str(logs / "sender-before-handoff.json"),
        str(logs / "sender-handoff.json"),
        str(logs / "receiver-receive.json"),
        str(logs / "receiver-after-receive.json"),
    ]

    return {
        "schema": SCHEMA,
        "scenario": "lora-text",
        "run_id": run_id,
        "evidence_root": str(root),
        "sender": sender,
        "receiver": receiver,
        "message_id": message_id,
        "commands": commands,
        "evidence": evidence,
        "success_criteria": [
            "sender-handoff.json reports exactly one handed_off message",
            "receiver-receive.json reports exactly one received message with the same message_id",
            "receiver inbox contains the envelope captured from the real radio adapter",
            "sender status distinguishes sent-to-mesh from acknowledged or read",
        ],
    }


def _data_plan(
    output_root,
    *,
    run_id,
    sender,
    receiver,
    bundle_id,
    source,
    kind,
    version,
    block_size,
    created_at,
):
    root = Path(output_root) / run_id
    sender_spool = root / sender
    receiver_spool = root / receiver
    logs = root / "logs"

    commands = [
        _command("mkdir", "-p", sender_spool, receiver_spool, logs),
        _command(
            "villagewell-mesh",
            "data-bundle-create",
            "--spool",
            sender_spool,
            "--source",
            source,
            "--bundle-id",
            bundle_id,
            "--kind",
            kind,
            "--version",
            version,
            "--block-size",
            block_size,
            "--created-at",
            created_at,
        ),
        "# Put the peer spool path below on the real data-tier link, for example a mounted hub spool over bat0.",
        _redirect(
            _command(
                "villagewell-mesh",
                "data-pull",
                "--spool",
                receiver_spool,
                "--peer-spool",
                "/mnt/enable-ai-peer/hub-a",
                "--bundle-id",
                bundle_id,
                "--max-blocks",
                1,
                "--now",
                created_at,
            ),
            logs / "first-interrupted-pull.json",
        ),
        "# Break the data-tier link now, then restore it before the next command.",
        _redirect(
            _command(
                "villagewell-mesh",
                "data-pull",
                "--spool",
                receiver_spool,
                "--peer-spool",
                "/mnt/enable-ai-peer/hub-a",
                "--bundle-id",
                bundle_id,
                "--now",
                created_at,
            ),
            logs / "resumed-pull.json",
        ),
        _redirect(
            _command("villagewell-mesh", "data-catalog", "--spool", receiver_spool),
            logs / "receiver-catalog.json",
        ),
    ]

    evidence = [
        str(sender_spool / "catalog.json"),
        str(receiver_spool / "catalog.json"),
        str(receiver_spool / f"bundles/{bundle_id}/bundle.json"),
        str(receiver_spool / f"bundles/{bundle_id}/complete"),
        str(logs / "first-interrupted-pull.json"),
        str(logs / "resumed-pull.json"),
        str(logs / "receiver-catalog.json"),
    ]

    return {
        "schema": SCHEMA,
        "scenario": "data-sync",
        "run_id": run_id,
        "evidence_root": str(root),
        "sender": sender,
        "receiver": receiver,
        "bundle_id": bundle_id,
        "commands": commands,
        "evidence": evidence,
        "success_criteria": [
            "first-interrupted-pull.json reports partial or queued state with unavailable blocks",
            "resumed-pull.json requests only missing blocks and reaches complete",
            "receiver catalog reports the bundle complete",
            "the interruption happened on the real data-tier link, not by deleting local files",
        ],
    }


def capture_plan(scenario, **kwargs):
    output_root = kwargs.pop("output_root", "measurements")
    if scenario == "lora-text":
        return _lora_plan(
            output_root,
            run_id=kwargs.get("run_id") or "wp4-lora-real-radio",
            sender=kwargs.get("sender") or "hub-a",
            receiver=kwargs.get("receiver") or "client-1",
            body=kwargs.get("body") or "Enable AI LoRa field smoke test",
            message_id=kwargs.get("message_id") or "hub-a-radio-000001",
            created_at=kwargs.get("created_at") or "2026-08-09T00:00:00Z",
        )
    if scenario == "data-sync":
        return _data_plan(
            output_root,
            run_id=kwargs.get("run_id") or "wp4-data-interrupted-link",
            sender=kwargs.get("sender") or "hub-a",
            receiver=kwargs.get("receiver") or "hub-b",
            bundle_id=kwargs.get("bundle_id") or "content-pack-field-smoke-2026.08.09",
            source=kwargs.get("source") or "examples/content-packs/demo-public-domain/index.sqlite3",
            kind=kwargs.get("kind") or "content-pack",
            version=kwargs.get("version") or "2026.08.09",
            block_size=kwargs.get("block_size") or 16,
            created_at=kwargs.get("created_at") or "2026-08-09T00:00:00Z",
        )
    raise ValueError("unknown scenario {!r}; choose lora-text or data-sync".format(scenario))


def markdown(plan):
    lines = [
        f"# WP4 {plan['scenario']} Hardware Capture Plan",
        "",
        f"- Run id: `{plan['run_id']}`",
        f"- Evidence root: `{plan['evidence_root']}`",
        f"- Sender: `{plan['sender']}`",
        f"- Receiver: `{plan['receiver']}`",
        "",
        "Run these commands from the repository root during the field capture:",
        "",
        "```sh",
    ]
    lines.extend(plan["commands"])
    lines.extend(["```", "", "Keep these evidence files with the run:"])
    lines.extend(f"- `{path}`" for path in plan["evidence"])
    lines.extend(["", "The run counts only when:"])
    lines.extend(f"- {criterion}" for criterion in plan["success_criteria"])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("lora-text", "data-sync"))
    parser.add_argument("--output-root", default="measurements")
    parser.add_argument("--run-id")
    parser.add_argument("--sender")
    parser.add_argument("--receiver")
    parser.add_argument("--created-at")
    parser.add_argument("--message-id")
    parser.add_argument("--body")
    parser.add_argument("--bundle-id")
    parser.add_argument("--source")
    parser.add_argument("--kind")
    parser.add_argument("--version")
    parser.add_argument("--block-size", type=int)
    parser.add_argument("--json", action="store_true", help="emit the plan as JSON")
    args = parser.parse_args(argv)

    options = {key: value for key, value in vars(args).items() if value is not None}
    options.pop("scenario")
    as_json = options.pop("json")

    try:
        plan = capture_plan(args.scenario, **options)
    except ValueError as exc:
        print(f"mesh-hardware-capture-plan: {exc}", file=sys.stderr)
        return 2

    if as_json:
        json.dump(plan, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(markdown(plan))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
