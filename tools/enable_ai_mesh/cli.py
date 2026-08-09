"""Command line entry point for mesh and LoRa proof-of-concept tools."""

from __future__ import annotations

import argparse
import json
import sys

from .lora import (
    MESSAGE_KINDS,
    LoRaQueueError,
    acknowledge_message,
    enqueue_message,
    handoff_queued,
    queue_status,
    receive_radio_file,
)


def _dump(document):
    json.dump(document, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="enable-ai-mesh",
        description="Prototype Enable AI mesh queue operations.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    enqueue = subcommands.add_parser("lora-enqueue", help="queue one short LoRa text envelope")
    enqueue.add_argument("--spool", required=True, help="hub spool root")
    enqueue.add_argument("--from", dest="from_id", required=True, help="sender hub or client id")
    enqueue.add_argument("--to", dest="to_id", required=True, help="recipient hub or client id")
    enqueue.add_argument("--body", required=True, help="short UTF-8 message body")
    enqueue.add_argument("--message-id", help="stable message id; generated if omitted")
    enqueue.add_argument("--kind", choices=MESSAGE_KINDS, default="chat")
    enqueue.add_argument("--created-at", help="RFC3339 timestamp, defaults to now")
    enqueue.add_argument("--ttl-seconds", type=int, default=7 * 24 * 60 * 60)

    handoff = subcommands.add_parser(
        "lora-handoff", help="hand queued LoRa text envelopes to a radio adapter file"
    )
    handoff.add_argument("--spool", required=True, help="hub spool root")
    handoff.add_argument("--radio-out", required=True, help="JSONL file consumed by radio adapter")
    handoff.add_argument("--radio-id", default="jsonl-radio")
    handoff.add_argument("--now", help="RFC3339 timestamp for reproducible tests")

    receive = subcommands.add_parser(
        "lora-receive", help="receive LoRa text envelopes from a radio adapter file"
    )
    receive.add_argument("--spool", required=True, help="hub spool root")
    receive.add_argument("--radio-in", required=True, help="JSONL file produced by radio adapter")
    receive.add_argument("--received-at", help="RFC3339 timestamp for reproducible tests")

    ack = subcommands.add_parser("lora-ack", help="mark an outbound message acknowledged")
    ack.add_argument("--spool", required=True, help="hub spool root")
    ack.add_argument("message_id")
    ack.add_argument("--acked-at", help="RFC3339 timestamp for reproducible tests")

    status = subcommands.add_parser("lora-status", help="print LoRa inbox/outbox status")
    status.add_argument("--spool", required=True, help="hub spool root")
    status.add_argument("--now", help="RFC3339 timestamp for reproducible tests")

    args = parser.parse_args(argv)
    try:
        if args.command == "lora-enqueue":
            result = enqueue_message(
                args.spool,
                args.from_id,
                args.to_id,
                args.body,
                message_id=args.message_id,
                kind=args.kind,
                created_at=args.created_at,
                ttl_seconds=args.ttl_seconds,
            )
        elif args.command == "lora-handoff":
            result = handoff_queued(
                args.spool, args.radio_out, now=args.now, radio_id=args.radio_id
            )
        elif args.command == "lora-receive":
            result = receive_radio_file(
                args.spool, args.radio_in, received_at=args.received_at
            )
        elif args.command == "lora-ack":
            result = acknowledge_message(args.spool, args.message_id, acked_at=args.acked_at)
        elif args.command == "lora-status":
            result = queue_status(args.spool, now=args.now)
        else:  # pragma: no cover
            parser.error(f"unknown command: {args.command}")
        _dump(result)
        return 0
    except LoRaQueueError as exc:
        print(f"enable-ai-mesh: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
