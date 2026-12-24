"""Command line entry point for local content-pack indexing and retrieval."""

from __future__ import annotations

import argparse
import json
import sys

from .answer import grounded_answer
from .index import build_index, retrieval_response


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-content",
        description="Build and query local Village Well content-pack indexes.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    index_cmd = subcommands.add_parser("index", help="build a JSON content index")
    index_cmd.add_argument("pack_root", help="content-pack directory containing manifest.json")
    index_cmd.add_argument("--manifest", help="manifest path; defaults to PACK_ROOT/manifest.json")
    index_cmd.add_argument("--output", required=True, help="where to write the index database")
    index_cmd.add_argument("--built-at", help="override build timestamp for reproducible fixtures")

    search_cmd = subcommands.add_parser("search", help="search an index and print citations")
    search_cmd.add_argument("index", help="index database produced by the index command")
    search_cmd.add_argument("query", help="plain-text query")
    search_cmd.add_argument("--limit", type=int, default=3, help="maximum hits to return")

    answer_cmd = subcommands.add_parser(
        "answer", help="build or run a retrieval-grounded model request"
    )
    answer_cmd.add_argument("index", help="index database produced by the index command")
    answer_cmd.add_argument("query", help="plain-text question")
    answer_cmd.add_argument("--model", default="qwen3-4b-quick", help="model name or alias")
    answer_cmd.add_argument(
        "--mode",
        choices=("quick", "think", "deep-think"),
        default="quick",
        help="request mode; quick disables Qwen3 thinking",
    )
    answer_cmd.add_argument("--limit", type=int, default=3, help="maximum citations to retrieve")
    answer_cmd.add_argument("--max-tokens", type=int, help="override the mode token cap")
    answer_cmd.add_argument(
        "--endpoint",
        help="OpenAI-compatible base URL; omitted means dry-run request construction",
    )

    args = parser.parse_args(argv)

    if args.command == "index":
        summary = build_index(
            args.pack_root,
            args.output,
            manifest_path=args.manifest,
            built_at=args.built_at,
        )
        json.dump(summary, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    if args.command == "search":
        response = retrieval_response(args.index, args.query, limit=args.limit)
        json.dump(response, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    if args.command == "answer":
        response = grounded_answer(
            args.index,
            args.query,
            args.model,
            mode=args.mode,
            limit=args.limit,
            endpoint=args.endpoint,
            max_tokens=args.max_tokens,
        )
        json.dump(response, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    parser.error(f"unknown command: {args.command}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
