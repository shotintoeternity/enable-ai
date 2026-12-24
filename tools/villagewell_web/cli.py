"""Command line entry point for the hub's reader-facing web interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import DEFAULT_HOSTNAME, DEFAULT_PORT
from .voice import Voice
from .server import DEFAULT_MODEL, HubInterface, hub_config, serve
from .tls import DEFAULT_HTTPS_PORT, TLS_DIRNAME, certificate_pair, start_https


def _hub_arguments(parser):
    parser.add_argument(
        "--library-root",
        required=True,
        help="directory holding content-pack directories; /library on a hub",
    )
    parser.add_argument("--hub-name", default="The Village Well", help="the name a reader sees")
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
    parser.add_argument(
        "--model-endpoint",
        help=(
            "OpenAI-compatible base URL for the hub's model, such as http://127.0.0.1:8081. "
            "Without one the interface still answers with passages and says no model is "
            "attached, which is the normal state of a hub whose accelerator has not arrived."
        ),
    )
    parser.add_argument(
        "--model", default=DEFAULT_MODEL, help="model name sent with each request"
    )
    parser.add_argument(
        "--domain",
        help=(
            "the public name a certificate was issued for, such as hub.example.org. The hub "
            "has to recognise requests addressed to it or every HTTPS request is redirected "
            "to the portal."
        ),
    )
    parser.add_argument(
        "--tls-dir",
        help=(
            "directory holding fullchain.pem and privkey.pem, as certbot writes them. "
            "Defaults to <library-root>/{0}. Without a pair there, the hub serves HTTP only "
            "and is not broken.".format(TLS_DIRNAME)
        ),
    )
    parser.add_argument(
        "--https-port", type=int, default=DEFAULT_HTTPS_PORT, help="port to serve TLS on"
    )
    parser.add_argument(
        "--public-https-port",
        type=int,
        default=443,
        help=(
            "the HTTPS port a phone reaches, which a box's firewall forwards to --https-port. "
            "Used only to write the address the microphone button goes to."
        ),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="villagewell-web",
        description="Serve the Village Well interface to readers on the hub's own network.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    serve_cmd = subcommands.add_parser("serve", help="serve the interface")
    _hub_arguments(serve_cmd)
    serve_cmd.add_argument("--bind", default="0.0.0.0", help="address to listen on")
    serve_cmd.add_argument(
        "--uploads-root",
        help="where files people add are kept (default: uploads/ under the library root)",
    )
    serve_cmd.add_argument(
        "--listen-command",
        help="command that prints {\"text\", \"language\"} for an audio file, "
        "such as scripts/hub_listen.py --model PATH",
    )
    serve_cmd.add_argument(
        "--speak-command",
        help="command that reads text on stdin and writes WAV to stdout for a language code, "
        "such as scripts/hub_speak.py --voices-dir DIR --voice en=VOICE",
    )
    serve_cmd.add_argument(
        "--speak-languages", default="", help="comma-separated codes the speak command has voices for"
    )
    serve_cmd.add_argument(
        "--no-uploads", action="store_true", help="do not let people add files"
    )
    serve_cmd.add_argument(
        "--no-messages", action="store_true", help="do not offer the shared message room"
    )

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
        domain=args.domain,
    )
    tls_dir = args.tls_dir or (Path(args.library_root) / TLS_DIRNAME)
    if args.domain and certificate_pair(tls_dir) is not None:
        # Only a hub that is really serving a certificate tells its pages about HTTPS.
        hub["secure"] = "https://{0}{1}".format(
            args.domain,
            "" if args.public_https_port == 443 else ":{0}".format(args.public_https_port),
        )

    if args.command == "render":
        interface = HubInterface(
            hub, args.library_root, endpoint=args.model_endpoint, model=args.model
        )
        response = interface.respond(args.path, {})
        sys.stdout.write(
            response.body.decode("utf-8", "replace")
            if isinstance(response.body, bytes)
            else response.body
        )
        return 0 if response.status == 200 else 1

    httpd = serve(
        hub,
        args.library_root,
        bind=args.bind,
        port=args.port,
        endpoint=args.model_endpoint,
        model=args.model,
        uploads=(
            None
            if args.no_uploads
            else args.uploads_root or Path(args.library_root) / "uploads"
        ),
        messages=None if args.no_messages else Path(args.library_root) / "messages",
        voice=(
            Voice(args.listen_command, args.speak_command, args.speak_languages.split(","))
            if args.listen_command or args.speak_command
            else None
        ),
    )
    where = args.address if args.port == 80 else "{0}:{1}".format(args.address, args.port)
    sys.stderr.write(
        "Serving {0} on http://{1}/ (library: {2})\n".format(
            args.hub_name, where, args.library_root
        )
    )

    room = httpd.RequestHandlerClass.interface.messages
    if room is not None:
        room.make_code()
        sys.stderr.write(
            "Messages are removed at /messages/keeper with the code in {0}\n".format(room.code_path)
        )

    # HTTP keeps the main thread, because it carries the captive-portal probes that decide
    # whether joining the network opens the library at all. HTTPS is additional, never
    # instead, and there is deliberately no redirect from one to the other.
    https = start_https(
        httpd.RequestHandlerClass.interface,
        port=args.https_port,
        bind=args.bind,
        tls_dir=tls_dir,
    )
    if https is not None:
        sys.stderr.write(
            "Also serving https://{0}:{1}/ (certificate: {2})\n".format(
                args.domain or args.hostname, args.https_port, tls_dir
            )
        )
        if not args.domain:
            sys.stderr.write(
                "  no --domain given: a browser will warn unless the certificate matches "
                "the name a reader types\n"
            )
    elif certificate_pair(tls_dir) is None and args.tls_dir:
        sys.stderr.write("No fullchain.pem and privkey.pem in {0}; HTTP only\n".format(tls_dir))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\nStopped.\n")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
