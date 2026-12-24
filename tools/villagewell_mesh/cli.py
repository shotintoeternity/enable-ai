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
from .sync import SyncError, create_bundle, pull_bundle, rebuild_catalog


def _dump(document):
    json.dump(document, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-mesh",
        description="Prototype Village Well mesh queue operations.",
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

    bundle_create = subcommands.add_parser(
        "data-bundle-create", help="create a complete data-tier bundle from one file"
    )
    bundle_create.add_argument("--spool", required=True, help="hub spool root")
    bundle_create.add_argument("--source", required=True, help="source file to split")
    bundle_create.add_argument("--bundle-id", required=True)
    bundle_create.add_argument("--kind", default="content-pack")
    bundle_create.add_argument("--version", default="dev")
    bundle_create.add_argument("--block-size", type=int, default=1024 * 1024)
    bundle_create.add_argument("--created-at", help="RFC3339 timestamp for reproducible tests")
    bundle_create.add_argument("--expires-at", help="RFC3339 timestamp")

    pull = subcommands.add_parser(
        "data-pull", help="pull missing verified blocks for one bundle from a peer spool"
    )
    pull.add_argument("--spool", required=True, help="receiver hub spool root")
    pull.add_argument("--peer-spool", required=True, help="peer hub spool root")
    pull.add_argument("--bundle-id", required=True)
    pull.add_argument(
        "--allow-kind",
        action="append",
        dest="allowed_kinds",
        help="allowed bundle kind; may be repeated; defaults to all supported kinds",
    )
    pull.add_argument("--max-blocks", type=int, help="copy at most this many blocks")
    pull.add_argument("--now", help="RFC3339 timestamp for reproducible tests")

    catalog = subcommands.add_parser("data-catalog", help="rebuild and print catalog.json")
    catalog.add_argument("--spool", required=True, help="hub spool root")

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
        elif args.command == "data-bundle-create":
            result = create_bundle(
                args.spool,
                args.source,
                bundle_id=args.bundle_id,
                kind=args.kind,
                version=args.version,
                block_size=args.block_size,
                created_at=args.created_at,
                expires_at=args.expires_at,
            )
        elif args.command == "data-pull":
            result = pull_bundle(
                args.spool,
                args.peer_spool,
                args.bundle_id,
                allowed_kinds=args.allowed_kinds,
                max_blocks=args.max_blocks,
                now=args.now,
            )
        elif args.command == "data-catalog":
            result = rebuild_catalog(args.spool)
        else:  # pragma: no cover
            parser.error(f"unknown command: {args.command}")
        _dump(result)
        return 0
    except (LoRaQueueError, SyncError) as exc:
        print(f"villagewell-mesh: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
