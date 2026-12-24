"""Serving over HTTPS, and the two things it must not break.

A hub cannot obtain its own certificate: no public CA issues for `enable-ai-hub.local` or for
`192.168.4.1`, and ACME needs a route to the internet that a hub does not have. So the hub
reads a certificate somebody else obtained -- Let's Encrypt by DNS-01, delivered in an update
bundle -- and serves it if it is there. See `docs/WEB_INTERFACE.md`.

The certificate these tests serve is generated here, into a temporary directory, and thrown
away with it. It is not committed. A self-signed key for a reserved-TLD name protects nothing
and a README saying so is still a private key in the history of a repository -- and this
project prefers a guard that makes the wrong thing impossible to a note asking people to be
careful. Generating it also means these tests cannot drift onto a certificate that has quietly
expired, which a committed one eventually does.
"""

from __future__ import annotations

import shutil
import ssl
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from villagewell_web.server import CAPTIVE_PORTAL_API_PATH, HubInterface, hub_config, serve
from villagewell_web.tls import certificate_pair, start_https

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "examples/content-packs/demo-public-domain"

#: The names the hub answers to in these tests. `hub.test.invalid` is in a reserved TLD that
#: cannot be registered or resolved (RFC 2606), so the pair below is valid for nothing that
#: exists even for the seconds it is on disk.
CERTIFICATE_NAME = "hub.test.invalid"


def _write_certificate(directory):
    """A throwaway self-signed pair, in certbot's own file names.

    The names matter: an operator copies certbot's output directory onto the hub and the
    interface finds `fullchain.pem` and `privkey.pem` by those names.
    """
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(directory / "privkey.pem"),
            "-out", str(directory / "fullchain.pem"),
            "-days", "1", "-nodes",
            "-subj", "/CN={0}".format(CERTIFICATE_NAME),
            "-addext",
            "subjectAltName=DNS:{0},DNS:localhost,IP:127.0.0.1".format(CERTIFICATE_NAME),
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "library"
    pack = root / "demo-public-domain"
    pack.mkdir(parents=True)
    for item in PACK.iterdir():
        if item.is_dir():
            target = pack / item.name
            target.mkdir()
            for child in item.iterdir():
                target.joinpath(child.name).write_bytes(child.read_bytes())
        else:
            pack.joinpath(item.name).write_bytes(item.read_bytes())
    return root


@pytest.fixture
def tls_dir(tmp_path):
    # Skipped rather than silently passed when openssl is absent: a TLS test that quietly
    # stops running is worse than one that says it did not.
    if shutil.which("openssl") is None:
        pytest.skip("openssl is needed to generate the throwaway certificate these tests serve")
    directory = tmp_path / "tls"
    directory.mkdir()
    _write_certificate(directory)
    return directory


def test_no_certificate_is_a_supported_state_not_a_failure(tmp_path):
    assert certificate_pair(tmp_path / "nothing-here") is None
    assert certificate_pair(None) is None


def test_half_a_certificate_is_no_certificate(tls_dir):
    """A key without its chain fails at the handshake, which reads as a broken hub."""
    (tls_dir / "privkey.pem").unlink()

    assert certificate_pair(tls_dir) is None


def test_a_directory_the_hub_cannot_read_is_not_a_certificate(tmp_path):
    directory = tmp_path / "tls"
    directory.mkdir(mode=0o000)
    try:
        assert certificate_pair(directory) is None
    finally:
        directory.chmod(0o755)


def test_the_certificate_name_is_one_of_the_hubs_own_names():
    """Without this, every HTTPS request is redirected to the portal and the browser loops.

    An HTTPS request necessarily arrives addressed to the name on the certificate, which is
    not the hub's mDNS name and not its address.
    """
    interface = HubInterface(hub_config(domain="hub.example.org"), "/nonexistent")
    try:
        assert interface.is_own_host("hub.example.org")
        assert interface.is_own_host("hub.example.org:8443")
        assert not interface.is_own_host("somewhere-else.example.com")

        response = interface.respond("/", {}, host="hub.example.org")
        assert response.status == 200
    finally:
        interface.desk.close()


def _serving(library, tls_dir, domain="hub.test.invalid"):
    hub = hub_config(address="127.0.0.1", port=0, domain=domain)
    httpd = serve(hub, library, bind="127.0.0.1", port=0)
    interface = httpd.RequestHandlerClass.interface
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    https = start_https(interface, port=0, bind="127.0.0.1", tls_dir=tls_dir)
    return httpd, https, interface


def _get(url, context=None):
    request = urllib.request.Request(url)
    with urllib.request.urlopen(request, timeout=10, context=context) as response:
        return response.status, response.read().decode("utf-8", "replace")


def test_the_interface_is_served_over_https_when_a_certificate_is_there(library, tls_dir):
    httpd, https, interface = _serving(library, tls_dir)
    try:
        assert https is not None, "a certificate was present and HTTPS did not start"

        # Verified against the fixture as its own authority, and addressed as 127.0.0.1,
        # which the fixture carries in its subjectAltName. Nothing here is trusted by
        # anything outside this test.
        context = ssl.create_default_context(cafile=str(tls_dir / "fullchain.pem"))
        port = https.socket.getsockname()[1]
        status, body = _get("https://127.0.0.1:{0}/".format(port), context=context)

        assert status == 200
        assert "The Village Well" in body
    finally:
        if https:
            https.shutdown()
        httpd.shutdown()
        interface.desk.close()


def test_one_silent_connection_does_not_stop_https_for_everyone(library, tls_dir):
    """Safari opens connections before it needs them. Found on an iPhone, 23 December 2026:
    with the handshake done in accept(), one connection that said nothing stopped every
    HTTPS page on the box."""
    import socket

    httpd, https, interface = _serving(library, tls_dir)
    port = https.socket.getsockname()[1]
    silent = socket.create_connection(("127.0.0.1", port))
    try:
        context = ssl.create_default_context(cafile=str(tls_dir / "fullchain.pem"))
        status, _ = _get("https://127.0.0.1:{0}/".format(port), context=context)
        assert status == 200
    finally:
        silent.close()
        https.shutdown()
        httpd.shutdown()
        interface.desk.close()


def test_https_and_http_are_the_same_interface(library, tls_dir):
    """One `HubInterface`, so a question asked over one is the same question over the other."""
    httpd, https, interface = _serving(library, tls_dir)
    try:
        assert https.RequestHandlerClass.interface is httpd.RequestHandlerClass.interface
    finally:
        if https:
            https.shutdown()
        httpd.shutdown()
        interface.desk.close()


def test_http_is_never_redirected_to_https(library, tls_dir):
    """The rule that keeps the library reachable when a certificate expires or is absent.

    A hub with a certificate still answers everything over plain HTTP. This is not politeness:
    the captive-portal probes below are HTTP by design, and a redirect would break the one
    behaviour that makes the page open by itself.
    """
    httpd, https, interface = _serving(library, tls_dir)
    try:
        port = httpd.socket.getsockname()[1]
        status, body = _get("http://127.0.0.1:{0}/".format(port))

        assert status == 200
        assert "The Village Well" in body
        assert "https://" not in body.replace("https://www.", ""), "no upgrade was advertised"
    finally:
        if https:
            https.shutdown()
        httpd.shutdown()
        interface.desk.close()


def test_the_captive_portal_probes_still_answer_over_http_with_a_certificate_present(
    library, tls_dir
):
    httpd, https, interface = _serving(library, tls_dir)
    try:
        # Before the reader has seen the front page, a probe is a redirect to the portal.
        assert interface.respond("/generate_204", {}, client="10.0.0.9").status == 302
        assert interface.respond(CAPTIVE_PORTAL_API_PATH, {}, client="10.0.0.9").status == 200

        interface.respond("/", {}, client="10.0.0.9")

        # And after it, success -- so the phone settles rather than arguing with the network.
        assert interface.respond("/generate_204", {}, client="10.0.0.9").status == 204
    finally:
        if https:
            https.shutdown()
        httpd.shutdown()
        interface.desk.close()


def test_a_hub_with_no_certificate_serves_http_and_does_not_start_https(library, tmp_path):
    httpd, https, interface = _serving(library, tmp_path / "no-tls-here")
    try:
        assert https is None

        port = httpd.socket.getsockname()[1]
        status, _body = _get("http://127.0.0.1:{0}/".format(port))
        assert status == 200
    finally:
        httpd.shutdown()
        interface.desk.close()


def test_nothing_below_tls_1_2_is_offered(library, tls_dir):
    """Old phones reach TLS 1.2. The versions below it are broken rather than merely old."""
    from villagewell_web.tls import ssl_context

    context = ssl_context(tls_dir / "fullchain.pem", tls_dir / "privkey.pem")

    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
