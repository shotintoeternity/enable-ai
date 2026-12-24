"""Serving the interface over HTTPS, on a hub that cannot obtain its own certificate.

**The hub never speaks ACME.** It reads a certificate and serves it. Everything that needs the
internet — proving control of a domain, renewing every ninety days — happens somewhere that
has internet, and the certificate arrives on the hub the way content does. That is what keeps
this file to a few lines of `ssl` from the standard library rather than an ACME client and its
dependency tree on a machine with no network. The reasoning, and how a certificate is obtained
and renewed, is in `docs/WEB_INTERFACE.md`.

Two facts decide the shape of this:

- **No certificate authority will issue for `enable-ai-hub.local` or `192.168.4.1`.** Reserved
  names and private addresses are prohibited to public CAs. A hub that wants a certificate a
  browser trusts needs a real domain name, resolved locally to the hub's own address.
- **HTTP does not go away and is never redirected.** Every platform's captive-portal probe is
  plain HTTP by design, and a portal that intercepts HTTPS is indistinguishable from an
  attacker. Redirecting HTTP to HTTPS would stop the page opening by itself, which is the one
  interface behaviour that has been designed in detail.

So a hub with a certificate serves both, and a hub without one serves HTTP and is not broken.
"""

from __future__ import annotations

import ssl
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

#: Where a certificate is looked for, relative to the library root. The file names are
#: certbot's own output names, so an operator copies certbot's directory here and it works
#: rather than having to rename anything.
TLS_DIRNAME = "tls"
CERTIFICATE_NAME = "fullchain.pem"
PRIVATE_KEY_NAME = "privkey.pem"

#: 8443 rather than 443 for the same reason the interface serves 8080 rather than 80: nothing
#: here needs to run as root. A hub redirects the low ports to these with a firewall rule.
DEFAULT_HTTPS_PORT = 8443


def certificate_pair(tls_dir):
    """The certificate and key at `tls_dir`, or None if there is not a complete pair.

    A half-copied certificate is treated as no certificate. Serving TLS with a key that does
    not match its certificate fails at the handshake, which a reader sees as a broken hub
    rather than as a hub without HTTPS -- and the second of those is a supported state.
    """
    if not tls_dir:
        return None
    tls_dir = Path(tls_dir)
    certificate = tls_dir / CERTIFICATE_NAME
    private_key = tls_dir / PRIVATE_KEY_NAME
    try:
        if certificate.is_file() and private_key.is_file():
            return certificate, private_key
    except OSError:
        # Same reasoning as load_packs: a directory this process cannot look inside is not a
        # certificate, and is not a reason for the interface to fail to start.
        return None
    return None


def ssl_context(certificate, private_key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    # Nothing older than TLS 1.2. The audience includes old phones, and TLS 1.2 reaches every
    # browser that has shipped since 2013; the versions below it are broken rather than merely
    # old, and a hub is not a place to be lenient about that.
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=str(certificate), keyfile=str(private_key))
    return context


def serve_https(interface, port=DEFAULT_HTTPS_PORT, bind="0.0.0.0", tls_dir=None):
    """A second listener for the same interface, wrapped in TLS. None if there is no cert.

    The `HubInterface` is shared rather than rebuilt: it holds the open indexes and the answers
    that have been asked for, and it is already used from many threads by the HTTP server, so
    a reader who asks a question over HTTPS and reloads over HTTP sees the same answer being
    written rather than starting a second one.
    """
    from .server import _Handler

    pair = certificate_pair(tls_dir)
    if pair is None:
        return None

    handler = type("TLSHandler", (_Handler,), {"interface": interface})
    httpd = ThreadingHTTPServer((bind, port), handler)
    # The handshake waits for the first read, on the connection's own thread, under the
    # handler's timeout. Done in accept() instead, one phone that opened a connection and said
    # nothing (Safari does, ahead of need) stopped HTTPS for everyone: seen 23 December 2026.
    httpd.socket = ssl_context(*pair).wrap_socket(
        httpd.socket, server_side=True, do_handshake_on_connect=False
    )
    return httpd


def start_https(interface, port=DEFAULT_HTTPS_PORT, bind="0.0.0.0", tls_dir=None):
    """Start the HTTPS listener in the background, so HTTP keeps the main thread.

    HTTP is the one that must not stop: it carries the captive-portal probes that decide
    whether joining the network opens the library at all.
    """
    httpd = serve_https(interface, port=port, bind=bind, tls_dir=tls_dir)
    if httpd is None:
        return None
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd
