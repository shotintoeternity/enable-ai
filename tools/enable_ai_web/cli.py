"""Command line entry point for the hub's reader-facing web interface."""

from __future__ import annotations

import argparse
import sys

from . import DEFAULT_HOSTNAME, DEFAULT_PORT
from .server import HubInterface, hub_config, serve


def _hub_arguments(parser):
    parser.add_argument(
        "--library-root",
        required=True,
        help="directory holding content-pack directories; /library on a hub",
    )
    parser.add_argument("--hub-name", default="Enable AI Hub", help="the name a reader sees")
    parser.add_argument(
        "--hostname", default=DEFAULT_HOSTNAME, help="the name a reader is told to type"
    )
    parser.add_argument(
        "--address",
        default="192.168.4.1",
        help="the hub's numeric address on its own network, used by the portal redirect",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port to serve on")
    parser.add_argument("--network-name", help="the Wi-Fi network name a reader joined")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="enable-ai-web",
        description="Serve the Enable AI hub interface to readers on the hub's own network.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    serve_cmd = subcommands.add_parser("serve", help="serve the interface")
    _hub_arguments(serve_cmd)
    serve_cmd.add_argument("--bind", default="0.0.0.0", help="address to listen on")

    render_cmd = subcommands.add_parser(
        "render", help="print one page to stdout without opening a socket"
    )
    _hub_arguments(render_cmd)
    render_cmd.add_argument("path", help="page path, such as / or /library")

    args = parser.parse_args(argv)
    hub = hub_config(
        name=args.hub_name,
        hostname=args.hostname,
        address=args.address,
        port=args.port,
        network_name=args.network_name,
    )

    if args.command == "render":
        interface = HubInterface(hub, args.library_root)
        response = interface.respond(args.path, {})
        sys.stdout.write(
            response.body.decode("utf-8", "replace")
            if isinstance(response.body, bytes)
            else response.body
        )
        return 0 if response.status == 200 else 1

    httpd = serve(hub, args.library_root, bind=args.bind, port=args.port)
    where = args.address if args.port == 80 else "{0}:{1}".format(args.address, args.port)
    sys.stderr.write(
        "Serving {0} on http://{1}/ (library: {2})\n".format(
            args.hub_name, where, args.library_root
        )
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\nStopped.\n")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
