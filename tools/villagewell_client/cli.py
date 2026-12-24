"""Command line entry point for the offline-first client shell."""

from __future__ import annotations

import argparse
import json
import sys

from villagewell_runtime.admission import MODE_ORDER

from .shell import (
    ClientShellError,
    client_status,
    load_record,
    queue_prompt,
    render_record,
    sync_once,
)


def _dump(document):
    json.dump(document, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-client",
        description="Queue prompts locally and sync them to an OpenAI-compatible hub.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    ask = subcommands.add_parser("ask", help="queue one prompt locally")
    ask.add_argument("--spool", required=True, help="client spool root")
    ask.add_argument("--prompt", required=True, help="prompt text")
    ask.add_argument("--model", default="qwen3-4b-quick", help="OpenAI-compatible model alias")
    ask.add_argument("--mode", choices=MODE_ORDER, default="quick")
    ask.add_argument("--conversation-id", default="default")
    ask.add_argument("--request-id", help="stable request id for reproducible tests")
    ask.add_argument("--created-at", help="RFC3339 timestamp for reproducible tests")
    ask.add_argument("--no-stream", action="store_true", help="request one complete response")

    sync = subcommands.add_parser("sync", help="send queued prompts to the hub")
    sync.add_argument("--spool", required=True, help="client spool root")
    sync.add_argument("--endpoint", required=True, help="OpenAI-compatible hub base URL")
    sync.add_argument("--timeout", type=float, default=120)
    sync.add_argument("--now", help="RFC3339 timestamp for reproducible tests")

    status = subcommands.add_parser("status", help="print local queue status")
    status.add_argument("--spool", required=True, help="client spool root")

    show = subcommands.add_parser("show", help="print one answer or partial answer")
    show.add_argument("--spool", required=True, help="client spool root")
    show.add_argument("request_id")
    show.add_argument("--json", action="store_true", help="print the full request record")

    args = parser.parse_args(argv)
    try:
        if args.command == "ask":
            result = queue_prompt(
                args.spool,
                args.prompt,
                model=args.model,
                mode=args.mode,
                conversation_id=args.conversation_id,
                request_id=args.request_id,
                created_at=args.created_at,
                stream=not args.no_stream,
            )
            _dump(result)
        elif args.command == "sync":
            _dump(sync_once(args.spool, args.endpoint, now=args.now, timeout=args.timeout))
        elif args.command == "status":
            _dump(client_status(args.spool))
        elif args.command == "show":
            record = load_record(args.spool, args.request_id)
            if args.json:
                _dump(record)
            else:
                print(render_record(record))
        else:  # pragma: no cover
            parser.error(f"unknown command: {args.command}")
        return 0
    except ClientShellError as exc:
        print(f"villagewell-client: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
