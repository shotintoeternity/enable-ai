"""Serve the hub interface, and answer the probes that decide whether a phone offers it.

The routing here is ordinary. The part that is not is what happens to a request that was
never meant for this hub: a phone that joins a network with no internet immediately asks a
fixed address whether it can reach the world, and on this network every name resolves to the
hub. Answering those probes is what turns "a page you could visit" into "a page that opens
by itself". The reasoning, and what each platform expects, is in `docs/WEB_INTERFACE.md`.
"""

from __future__ import annotations

import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import DEFAULT_HOSTNAME, DEFAULT_PORT
from .library import (
    LibraryError,
    document_blocks,
    find_pack,
    find_title,
    load_packs,
    artifact_path,
    pack_summary,
    parse_line_span,
    playable_artifact,
    read_lines,
    readable_artifact,
    shelf_of,
)
from .ask import AnswerDesk, open_indexes
from .messages import MAX_VOICE_BYTES, Messages
from .uploads import Uploads, parse_form, parse_multipart
from .words import (
    DEFAULT_LANGUAGE,
    LANGUAGES,
    Words,
    from_accept_language,
    from_typed_text,
    language,
)
from .pages import (
    MEDIA_SHELVES,
    answer_region,
    ask_page,
    catalogue_page,
    files_page,
    keeper_page,
    library_page,
    media_src,
    message_items,
    messages_page,
    not_found_page,
    search_page,
    shelf_page,
    title_page,
    unfinished,
    welcome_page,
)

ASSETS = Path(__file__).resolve().parent / "assets"
CATALOGUE_FILENAME = "gutenberg-catalogue.sqlite3"
INTERFACE_VERSION = "0.1.0"

#: The tier `docs/HARDWARE.md` designs Hub A around, and the one the archive was answered with.
#: A hub with no model attached still serves every page; it just has no paragraph to add.
DEFAULT_MODEL = "qwen3-4b-q4_k_m"

# What each platform's connectivity probe wants to hear when the network is not captive.
# A hub answers these only after the reader has actually seen the front page; until then
# every one of them is a redirect, which is what raises the sign-in prompt.
PROBE_RESPONSES = {
    "/generate_204": (204, "text/plain", b""),
    "/gen_204": (204, "text/plain", b""),
    "/hotspot-detect.html": (
        200,
        "text/html",
        b"<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>",
    ),
    "/success.txt": (200, "text/plain", b"success\n"),
    "/connecttest.txt": (200, "text/plain", b"Microsoft Connect Test"),
    "/ncsi.txt": (200, "text/plain", b"Microsoft NCSI"),
}

CAPTIVE_PORTAL_API_PATH = "/captive-portal"

# Sent on every page. The interface promises it never reaches for the internet;
# scripts/validate_no_external_origins.py checks the pages, and this makes the browser
# refuse anything that got past the check.
# `script-src 'self'` and not 'none': the answer page carries one script served from this hub,
# which brings the answer in as it is written for readers whose browser can, and which the page
# is complete without. 'self' still refuses every inline script and every other origin, so a
# reflected `<script>` is as dead as it was before. See docs/WEB_INTERFACE.md.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)


#: Returned by `parse_byte_range` for a range that is syntactically fine and asks for bytes
#: that are not there. It is a distinct answer from "no range asked for", because the two get
#: different status codes -- 416 with the real size, so the player can correct itself, against
#: 200 with the whole file.
RANGE_UNSATISFIABLE = object()

#: For a file somebody added: nothing in it may run, whatever it turns out to be.
UPLOAD_SECURITY_POLICY = "default-src 'none'; img-src 'self'; media-src 'self'; sandbox"
#: Room for the form's own framing around the largest file allowed.
UPLOAD_FRAMING_BYTES = 64 * 1024
#: How much of a file that is too big the hub will read and throw away so it can say so.
UPLOAD_DISCARD_BYTES = 512 * 1024 * 1024

BYTE_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_byte_range(header, size):
    """One byte range against a known size, as an inclusive `(start, end)`.

    **Single ranges only, deliberately.** RFC 9110 allows a request to ask for several at once
    and answers it with a multipart body; no media element sends one, and the code to build a
    multipart response would be more of this file than the whole player. A multi-range request
    is answered here the way the specification permits -- as though no range had been asked
    for, with the whole artifact.

    A suffix range (`bytes=-500`) means the last 500 bytes, which is not the same shape as
    every other range and is what a player uses to read the index at the end of a container.
    """
    if not header or size <= 0:
        return None
    match = BYTE_RANGE.match(header.strip())
    if not match:
        return None
    first, last = match.group(1), match.group(2)
    if not first and not last:
        return None
    if not first:
        length = int(last)
        if length == 0:
            return RANGE_UNSATISFIABLE
        return max(size - length, 0), size - 1
    start = int(first)
    if start >= size:
        return RANGE_UNSATISFIABLE
    end = int(last) if last else size - 1
    if end < start:
        return RANGE_UNSATISFIABLE
    return start, min(end, size - 1)


class Response:
    def __init__(self, status, body=b"", content_type="text/html; charset=utf-8", headers=None):
        self.status = status
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.content_type = content_type
        self.headers = dict(headers or {})


def hub_config(
    name="The Village Well",
    hostname=DEFAULT_HOSTNAME,
    address="192.168.4.1",
    port=DEFAULT_PORT,
    network_name=None,
    version=INTERFACE_VERSION,
    domain=None,
    secure=None,
):
    """Everything the pages need to say where the reader is.

    `address` is the numeric address of the hub on its own network. The portal redirect uses
    it rather than `hostname`, because a captive sign-in window is not guaranteed to resolve
    an mDNS name; the pages then tell the reader the name to type from a real browser.

    `domain` is the public name a certificate was issued for, when a hub has one. It is not
    the name a reader is told to type -- that stays `hostname`, which needs no certificate and
    no registrar -- but the hub has to recognise requests addressed to it, or every HTTPS
    request is answered with a redirect to the portal and the browser loops.

    `secure` is this hub's own HTTPS address as a phone reaches it, such as
    `https://box.example.org`, and is given only when a certificate is being served. The
    plain page a phone opens on joining the Wi-Fi cannot use a live microphone; with this
    set, its microphone button checks that the HTTPS page really answers and goes there.
    Nothing is ever redirected: a hub whose certificate has run out fails that check and the
    button stays the recorder it was.
    """
    return {
        "name": name,
        "hostname": hostname,
        "address": address,
        "port": port,
        "network_name": network_name,
        "version": version,
        "domain": domain,
        "secure": secure,
    }


class HubInterface:
    """The whole interface as one callable, independent of any HTTP server.

    Keeping the request handling here rather than in the `BaseHTTPRequestHandler` is what
    lets the tests and the external-origin check ask for every page the hub serves without
    opening a socket.
    """

    def __init__(
        self,
        hub,
        library_root,
        assets=ASSETS,
        endpoint=None,
        model=DEFAULT_MODEL,
        uploads=None,
        voice=None,
        messages=None,
    ):
        # The shared room's folder, or `None` for a hub without one.
        self.messages = Messages(messages) if messages is not None else None
        # `voice` is a `voice.Voice`, or `None` for a hub that neither listens nor speaks.
        # The pages learn what it can do from the hub record, so they need no other argument.
        self.voice = voice
        self.hub = (
            dict(hub, talks=voice.listens, speaks=voice.speak_languages) if voice else hub
        )
        # Where added files are kept. `None` means the hub does not take files: no tile, no
        # page, no POST. Nothing is created there until a file is actually added.
        self.uploads = Uploads(uploads) if uploads is not None else None
        # A file is held in memory while it is checked and written, and the model shares
        # that memory, so only two are ever in flight.
        self.upload_slots = threading.BoundedSemaphore(2)
        self.library_root = Path(library_root)
        self.assets = Path(assets)
        # Clients that have seen the front page. Their probes are answered as success from
        # then on, so the phone stops asking to sign in and stays on the network.
        self._settled = set()
        self._catalogue = None
        # The indexes are opened once and held open, because that is the whole design of the
        # store: an index is opened rather than loaded, and reopening a 17 GB file per question
        # would throw away the only thing that makes a question cost 22 ms.
        self.desk = AnswerDesk(open_indexes(self.packs()), endpoint=endpoint, model=model)

    # -- helpers ---------------------------------------------------------------

    @property
    def portal_url(self):
        host = self.hub["address"]
        port = self.hub["port"]
        base = host if port == 80 else "{0}:{1}".format(host, port)
        return "http://{0}/?from=portal".format(base)

    def _front_page_policy(self):
        """The front page may load one picture from this hub's own HTTPS address.

        That picture is how the microphone button finds out whether the HTTPS page is
        really there before sending anybody to it. Only the messages page, which has a
        microphone of its own, gets the same allowance.
        """
        secure = self.hub.get("secure")
        if not (secure and self.hub.get("talks")):
            return CONTENT_SECURITY_POLICY
        return self._allowing_secure_picture()

    def _allowing_secure_picture(self):
        secure = self.hub.get("secure")
        return CONTENT_SECURITY_POLICY.replace(
            "img-src 'self' data:", "img-src 'self' data:" + (" " + secure if secure else "")
        )

    def own_hostnames(self):
        names = {self.hub["hostname"], self.hub["address"], "localhost", "127.0.0.1", "[::1]"}
        # The certificate's name is one of the hub's own names. Without this every HTTPS
        # request -- which necessarily arrives addressed to the name on the certificate --
        # is treated as a browser that does not know where it is and redirected to the portal.
        if self.hub.get("domain"):
            names.add(self.hub["domain"])
        return {name.lower() for name in names if name}

    def is_own_host(self, host):
        if not host:
            # A request with no Host header is HTTP/1.0 and cannot have been intercepted by
            # name, so it is treated as meant for this hub.
            return True
        return host.split(":")[0].lower() in {n.split(":")[0] for n in self.own_hostnames()}

    @staticmethod
    def reading_language(query, accept_language=None, path=None):
        """The language this request is in.

        In order: `lang` in the URL, which is the reader's own pick and always wins; the
        script of a typed question, when only one offered language is written in it; the
        language the phone asks for in `Accept-Language`; English. Nothing is stored -- no
        cookie -- and anything unrecognised is English rather than an error.

        `/ask` and `/ask.json` both come through here, so the page and the script that polls
        for its answer always agree on the language the answer is filed under.
        """
        picked = (query.get("lang") or [""])[0].strip().lower()
        asked_for = from_accept_language(accept_language)
        if picked:
            # Carried on every link when it differs from what the phone asks for, or the
            # next tap would hand the reader back to the phone's language.
            return Words(picked, keep_in_links=asked_for not in (None, language(picked)["code"]))
        if path in ("/ask", "/ask.json"):
            typed = from_typed_text((query.get("q") or [""])[0])
            if typed:
                return Words(typed)
        return Words(asked_for or "")

    def packs(self):
        try:
            return load_packs(self.library_root)
        except LibraryError:
            return []

    def catalogue(self):
        """The Gutenberg directory, if this hub carries one.

        Opened once and kept open: it is a 29 MB file on disk that is queried rather than
        loaded, so holding it costs nothing and reopening it per request would.
        """
        if self._catalogue is None:
            path = self.library_root / CATALOGUE_FILENAME
            if not path.is_file():
                return None
            try:
                from villagewell_content.catalogue import Catalogue

                self._catalogue = Catalogue(path)
            except Exception:
                return None
        return self._catalogue

    def summary(self):
        packs = self.packs()
        summary = pack_summary(packs)
        catalogue = self.catalogue()
        if catalogue is not None:
            summary["catalogue_works"] = catalogue.works
        return summary

    def _redirect(self, location):
        return Response(302, b"", headers={"Location": location, "Cache-Control": "no-store"})

    # -- routes ----------------------------------------------------------------

    def respond(
        self, path, query, host=None, client=None, range_header=None, accept_language=None
    ):
        """Answer one GET. `client` is whatever identifies the device, usually its address."""
        if path in PROBE_RESPONSES or path == CAPTIVE_PORTAL_API_PATH:
            return self._probe(path, client)

        if not self.is_own_host(host):
            # Every name resolves to this hub, so a request for somewhere else is a browser
            # that does not know where it is. Send it to the front page rather than
            # pretending to be the site it asked for.
            return self._redirect(self.portal_url)

        # One reading of the language per request, handed to every page below. The pages that
        # have not been translated yet still get it, because the nav and the `lang` attribute
        # on the document are theirs as much as the front page's.
        words = self.reading_language(query, accept_language, path)
        # Where the reader is, so the language picker can submit back to this page instead of
        # throwing away whatever brought them here. See `pages.language_form`.
        here = (path, query)

        if path == "/":
            if client is not None:
                self._settled.add(client)
            from_portal = "portal" in query.get("from", [])
            return Response(
                200,
                welcome_page(
                    self.hub,
                    from_portal=from_portal,
                    words=words,
                    here=here,
                    files=self.uploads is not None,
                    messages=self.messages is not None,
                    unheard="no" in query.get("heard", []),
                ),
                headers={"Content-Security-Policy": self._front_page_policy()},
            )

        if path == "/ask":
            return self._ask(query, words, here)

        if path == "/ask.json":
            return self._ask_fragment(query, words)

        if path == "/speak":
            return self._speak(query, range_header)

        if path.lstrip("/") in MEDIA_SHELVES:
            return Response(
                200,
                shelf_page(self.hub, path.lstrip("/"), self.packs(), words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        if path.startswith("/media/"):
            return self._media(path, range_header, words, here)

        if self.uploads is not None and path == "/files":
            return Response(
                200,
                files_page(
                    self.hub,
                    self.uploads.listing(),
                    words=words,
                    here=here,
                    refused="no" in query.get("added", []),
                ),
                headers={
                    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
                    "Cache-Control": "no-store",
                },
            )

        if self.uploads is not None and path.startswith("/files/"):
            return self._upload_bytes(path, range_header, words, here)

        if self.messages is not None and (path + "/").startswith(("/messages/", "/messages.json/")):
            return self._messages(path, query, range_header, words, here)

        if path == "/search":
            return self._search(query, words, here)

        if path == "/catalogue":
            return self._catalogue_page(query, words, here)

        if path == "/library":
            return Response(
                200,
                library_page(
                    self.hub,
                    self.packs(),
                    searchable=self.desk.searchable,
                    words=words,
                    here=here,
                ),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        if path.startswith("/library/"):
            return self._title(path, query, words, here)

        asset = self._asset(path)
        if asset is not None:
            return asset

        return Response(
            404,
            not_found_page(self.hub, words=words, here=here),
            headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
        )

    @staticmethod
    def _asked(query):
        """What a request is asking, and which turn of which conversation it continues.

        `after` and `on` are the whole of a thread's state. Both are read the same way here and
        in `_ask_fragment`, because the two have to resolve to the same record: the scripted
        reader polls the fragment while the unscripted one reloads the page, and a thread that
        existed on one path and not the other would be a conversation that vanished when a
        browser ran a script.
        """
        return (
            (query.get("q") or [""])[0].strip(),
            (query.get("after") or [""])[0].strip(),
            (query.get("on") or [""])[0].strip(),
        )

    def _ask(self, query, words, here=None):
        """One question. Returns as soon as the passages are found, never waits for the model.

        Asking the same question again returns the same record rather than starting a second
        generation, which is what makes the waiting page's own reload cheap: the reader's
        browser asks for this URL every few seconds until the answer lands.
        """
        question, after, on = self._asked(query)
        record = (
            self.desk.ask(question, after=after, on=on, language=words.code)
            if question
            else None
        )
        return Response(
            200,
            ask_page(
                self.hub,
                record,
                question=question,
                searchable=self.desk.searchable,
                words=words,
                here=here,
                spoken=(query.get("spoken") or [""])[0],
            ),
            headers={
                "Content-Security-Policy": CONTENT_SECURITY_POLICY,
                # A question that is still being answered must not be served from a cache, or
                # the reload brings back the same "still working" page forever.
                "Cache-Control": "no-store",
            },
        )

    def _ask_fragment(self, query, words):
        """The answer region as HTML, for `ask.js`.

        The fragment is rendered by the same function that renders it into the page, so the
        scripted and unscripted paths cannot drift apart. `done` is what stops the polling:
        it is false while either pass is still writing.
        """
        question, after, on = self._asked(query)
        record = (
            self.desk.ask(question, after=after, on=on, language=words.code)
            if question
            else None
        )
        if record is None:
            return Response(404, b"", content_type="application/json")
        payload = {
            "status": record["status"],
            "library_status": record.get("library_status"),
            "done": not unfinished(record),
            "html": answer_region(record, words, speaks=self.hub.get("speaks", ())),
        }
        return Response(
            200,
            json.dumps(payload) + "\n",
            content_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    def _search(self, query, words, here=None):
        """The library's own index, with no model in the path.

        Nothing here is remembered and nothing is generated, so unlike `_ask` there is no
        record to file and no second pass to wait for: the passages are found and rendered in
        the same request. That is the point of the page.
        """
        terms = (query.get("q") or [""])[0].strip()
        hits, account = ([], {})
        if terms and self.desk.searchable:
            hits, account = self.desk.look_up(terms)
        return Response(
            200,
            search_page(
                self.hub,
                terms,
                hits,
                account,
                searchable=self.desk.searchable,
                words=words,
                here=here,
            ),
            headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
        )

    def _probe(self, path, client):
        if path == CAPTIVE_PORTAL_API_PATH:
            # RFC 8908. Android 11 and iOS 14 fetch this when the DHCP server hands them the
            # URL in option 114, and act on it instead of guessing from a redirect.
            payload = {
                "captive": client not in self._settled,
                "user-portal-url": self.portal_url,
                "venue-info-url": self.portal_url,
            }
            return Response(
                200,
                json.dumps(payload) + "\n",
                content_type="application/captive+json",
                headers={"Cache-Control": "no-store"},
            )

        if client in self._settled:
            status, content_type, body = PROBE_RESPONSES[path]
            return Response(
                status, body, content_type=content_type, headers={"Cache-Control": "no-store"}
            )
        return self._redirect(self.portal_url)

    def _catalogue_page(self, query, words, here=None):
        catalogue = self.catalogue()
        if catalogue is None:
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        from villagewell_content.catalogue import held_ids

        text = (query.get("q") or [""])[0]
        try:
            page = max(1, int((query.get("page") or ["1"])[0]))
        except ValueError:
            page = 1
        page_size = 25
        total, rows = (0, [])
        if text.strip():
            total, rows = catalogue.search(
                text, limit=page_size, offset=(page - 1) * page_size
            )
        return Response(
            200,
            catalogue_page(
                self.hub,
                catalogue,
                text,
                page,
                page_size,
                total,
                rows,
                held_ids(self.packs()),
                words=words,
                here=here,
            ),
            headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
        )

    def _title(self, path, query, words, here=None):
        parts = [unquote(part) for part in path.split("/") if part]
        if len(parts) != 3:
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        packs = self.packs()
        pack = find_pack(packs, parts[1])
        title = find_title(pack, parts[2]) if pack else None
        if title is None:
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        media = None
        playable = playable_artifact(title)
        if playable is not None:
            media = {
                "kind": shelf_of(title),
                "src": media_src(pack, title, playable),
                # The media type comes off the manifest, never off the filename. A pack is
                # data that arrived on a memory stick, and `.mp4` is a name somebody typed
                # while `media_type` is a field the pack build had to fill in and hash.
                "media_type": playable.get("media_type") or "application/octet-stream",
            }

        blocks = []
        artifact = None if media is not None else readable_artifact(title)
        if artifact is not None:
            try:
                blocks = document_blocks(read_lines(pack, artifact))
            except (LibraryError, OSError, UnicodeDecodeError):
                blocks = []

        cited = parse_line_span((query.get("lines") or [None])[0])
        return Response(
            200,
            title_page(
                self.hub, pack, title, blocks, cited=cited, words=words, here=here, media=media
            ),
            headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
        )

    def _media(self, path, range_header, words, here=None):
        """The bytes of one playable artifact, in whole or in part.

        **Range is a requirement rather than polish.** A browser asked to play a video opens
        with `Range: bytes=0-1` to find out whether the server will serve ranges at all, and
        the ones that will not are treated as unseekable -- on iOS Safari that means the
        element refuses to play rather than degrading to a straight download. It is also what
        makes a film usable at all on a hub: a reader who wants the last two minutes should not
        move the first fifty-eight over one Wi-Fi radio to get there.
        """
        parts = [unquote(part) for part in path.split("/") if part]
        pack = find_pack(self.packs(), parts[1]) if len(parts) == 3 else None
        title = find_title(pack, parts[2]) if pack else None
        artifact = playable_artifact(title) if title else None
        if artifact is None:
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        try:
            resolved = artifact_path(pack, artifact)
            size = resolved.stat().st_size
        except (LibraryError, OSError):
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )

        media_type = artifact.get("media_type") or "application/octet-stream"
        # A hub keeps no record of what anyone read, so nothing here is logged. Caching is the
        # opposite question: an artifact is addressed by a pack and a title that only change
        # when a pack is replaced, so a phone that has already fetched a song should not fetch
        # it again over the radio.
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=86400",
            "Content-Security-Policy": CONTENT_SECURITY_POLICY,
        }

        return self._ranged(resolved, size, media_type, range_header, headers)

    @staticmethod
    def _ranged(resolved, size, media_type, range_header, headers):
        """A file's bytes, whole or the part a player asked for."""
        span = parse_byte_range(range_header, size)
        if span is RANGE_UNSATISFIABLE:
            headers["Content-Range"] = "bytes */{0}".format(size)
            return Response(416, b"", content_type=media_type, headers=headers)

        if span is None:
            with open(resolved, "rb") as handle:
                return Response(200, handle.read(), content_type=media_type, headers=headers)

        start, end = span
        with open(resolved, "rb") as handle:
            handle.seek(start)
            chunk = handle.read(end - start + 1)
        headers["Content-Range"] = "bytes {0}-{1}/{2}".format(start, end, size)
        return Response(206, chunk, content_type=media_type, headers=headers)

    # -- files people add ------------------------------------------------------

    def _upload_bytes(self, path, range_header, words, here=None):
        """One added file. A stranger's bytes on the hub's own address, so it is served with
        the type from the allowlist, never sniffed, sandboxed, and never able to run script."""
        item = self.uploads.find(unquote(path[len("/files/"):]))
        if item is None:
            return Response(
                404,
                not_found_page(self.hub, words=words, here=here),
                headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
            )
        headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": UPLOAD_SECURITY_POLICY,
        }
        if item["shown"] == "file":
            headers["Content-Disposition"] = 'attachment; filename="{0}"'.format(item["name"])
        return self._ranged(
            item["path"], item["size"], item["content_type"], range_header, headers
        )

    # -- the shared room -------------------------------------------------------

    def _messages(self, path, query, range_header, words, here):
        """The room, the fragment its script polls for, a recording, or the keeper's page."""

        def number(name):
            value = (query.get(name) or [""])[0]
            return int(value) if re.match(r"^[0-9]{1,15}$", value) else None

        if path.startswith("/messages/voice/"):
            kept = self.messages.voice(unquote(path[len("/messages/voice/"):]))
            if kept is not None:
                return self._ranged(
                    kept[0],
                    kept[0].stat().st_size,
                    kept[1],
                    range_header,
                    {
                        "Accept-Ranges": "bytes",
                        # Not kept by the phone, so a message the keeper removes is gone.
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": "nosniff",
                        "Content-Security-Policy": UPLOAD_SECURITY_POLICY,
                    },
                )

        if path == "/messages.json":
            messages, _more = self.messages.latest()
            after = number("after") or 0
            return Response(
                200,
                json.dumps(
                    {
                        "ids": [message["id"] for message in messages],
                        "html": message_items([m for m in messages if m["id"] > after]),
                    }
                ),
                content_type="application/json; charset=utf-8",
                headers={"Cache-Control": "no-store"},
            )

        if path in ("/messages", "/messages/keeper"):
            before = number("before")
            messages, more = self.messages.latest(before)
            older = messages[-1]["id"] if more else None
            if path == "/messages":
                page = messages_page(
                    self.hub,
                    messages,
                    older=older,
                    newest=before is None,
                    refused="no" in query.get("sent", []),
                    words=words,
                    here=here,
                )
            else:
                page = keeper_page(
                    self.hub,
                    messages,
                    older=older,
                    wrong="no" in query.get("code", []),
                    words=words,
                    here=here,
                )
            return Response(
                200,
                page,
                headers={
                    # `blob:` is a recording played back on the phone before it is sent.
                    "Content-Security-Policy": self._allowing_secure_picture()
                    + "; media-src 'self' blob:",
                    "Cache-Control": "no-store",
                },
            )

        return Response(
            404,
            not_found_page(self.hub, words=words, here=here),
            headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
        )

    def _receive_message(self, path, content_type, body):
        """Keep a message, or remove some for the keeper. What to add to the address after."""
        fields, recording = (parse_form(content_type, body) if body else None) or ({}, None)

        def field(name):
            return (fields.get(name) or [""])[0]

        if path == "/messages":
            sent = self.messages.add(field("name"), field("text"), recording)
            return "" if sent else "sent=no"
        if not self.messages.is_keeper(field("code")):
            return "code=no"
        self.messages.remove(
            [int(each) for each in fields.get("remove", []) if re.match(r"^[0-9]{1,15}$", each)]
        )
        return ""

    def needs_slot(self, path, length):
        """Whether a POST is big enough to wait its turn. A typed message never is, so two
        people sending videos cannot stop everybody else from talking."""
        return not (path.startswith("/messages") and length <= UPLOAD_FRAMING_BYTES)

    def post_limit(self, path):
        """The most bytes a POST to `path` may carry, or `None` if the hub takes none there."""
        if path == "/files" and self.uploads is not None:
            return self.uploads.max_file_bytes
        if path == "/listen" and self.voice is not None and self.voice.listens:
            return self.voice.max_audio_bytes
        if path == "/messages" and self.messages is not None:
            return MAX_VOICE_BYTES
        if path == "/messages/keeper" and self.messages is not None:
            return 0  # The form's own framing is all it needs.
        return None

    def receive(self, path, query, host=None, content_type=None, body=b"", accept_language=None):
        """Answer a POST: a file added on `/files`, a recording sent to `/listen`, or a message.

        Always a 303, so a reload never sends the thing again and the reader stays in their
        language. A recording becomes an ordinary question at `/ask`.
        """
        if self.post_limit(path) is None or not self.is_own_host(host):
            return Response(404, b"")
        words = self.reading_language(query, accept_language, path)
        carried = "lang={0}".format(words.code) if words.carried else ""

        if path.startswith("/messages"):
            said = self._receive_message(path, content_type, body)
            location = path + "?" + "&".join(part for part in (carried, said) if part)
            return Response(
                303, b"", headers={"Location": location.rstrip("?"), "Cache-Control": "no-store"}
            )

        parsed = parse_multipart(content_type, body) if body else None
        if path == "/listen":
            # Only a language the reader picked, and one the hub knows; never a guess.
            picked = (query.get("lang") or [""])[0].strip().lower()
            chosen = words.code if picked == words.code else ""
            heard = self.voice.listen(*parsed, language=chosen) if parsed else None
            if heard is None:
                location = "/?" + "&".join(part for part in (carried, "heard=no") if part)
            else:
                text, spoken = heard
                # The language spoken is used only when the reader has not chosen one. Their
                # own pick wins, here as everywhere: a short recording misheard as a sister
                # language would otherwise flip the page's script on someone who had chosen.
                known = language(spoken)["code"] == spoken
                if not query.get("lang") and known:
                    carried = "lang={0}".format(spoken)
                # Which language Whisper heard rides along, so the answer page can show it
                # and a reader can see when a short recording was taken for the wrong one.
                location = "/ask?" + "&".join(
                    part
                    for part in (
                        "q=" + quote(text, safe=""),
                        carried,
                        "spoken={0}".format(spoken) if known else "",
                    )
                    if part
                )
        else:
            kept = self.uploads.add(*parsed) if parsed else None
            location = "/files?" + "&".join(
                part for part in (carried, "" if kept else "added=no") if part
            )
        return Response(
            303, b"", headers={"Location": location.rstrip("?"), "Cache-Control": "no-store"}
        )

    def _speak(self, query, range_header=None):
        """A finished answer read aloud, as WAV. 404 for anything the hub has no voice for."""
        key = (query.get("k") or [""])[0]
        record = self.desk.get(key) if self.voice is not None and key else None
        spoken = (
            self.voice.speak(key, record.get("answer"), record.get("language") or DEFAULT_LANGUAGE)
            if record
            else None
        )
        if spoken is None:
            return Response(404, b"")
        # Range for the same reason `_media` has it: a phone asks for the first two bytes
        # before it will play anything.
        headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
        span = parse_byte_range(range_header, len(spoken))
        if span is RANGE_UNSATISFIABLE:
            headers["Content-Range"] = "bytes */{0}".format(len(spoken))
            return Response(416, b"", content_type="audio/wav", headers=headers)
        if span is None:
            return Response(200, spoken, content_type="audio/wav", headers=headers)
        start, end = span
        headers["Content-Range"] = "bytes {0}-{1}/{2}".format(start, end, len(spoken))
        return Response(206, spoken[start : end + 1], content_type="audio/wav", headers=headers)

    def _asset(self, path):
        name = path.lstrip("/")
        if not name or "/" in name:
            return None
        candidate = (self.assets / name).resolve()
        if self.assets.resolve() not in candidate.parents or not candidate.is_file():
            return None
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "image/svg+xml":
            content_type = "{0}; charset=utf-8".format(content_type)
        return Response(
            200,
            candidate.read_bytes(),
            content_type=content_type,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    def served_paths(self):
        """Every page and asset the hub serves, for checks that must walk all of them."""
        paths = [
            "/",
            "/ask",
            "/search",
            "/library",
            "/catalogue",
            "/style.css",
            "/icon.svg",
            "/ask.js",
            "/lang.js",
            "/talk.js",
            "/files.js",
            "/nowhere",
        ]
        paths.extend("/{0}".format(kind) for kind in sorted(MEDIA_SHELVES))
        if self.uploads is not None:
            paths.append("/files")
        if self.messages is not None:
            paths.extend(("/messages", "/messages/keeper", "/messages.js"))
        # Every page a reader walks through, once per language. Each is a different set of
        # words and, for Arabic and Urdu, a different `dir`; a check that walked only the
        # English ones would be checking a twelfth of what the hub actually serves. `/ask` and
        # `/library` joined the front page here on 19 August 2026, when their words stopped
        # being English written into the markup.
        paths.extend(
            "{0}lang={1}".format("/?" if path == "/" else path + "?", language["code"])
            for path in ("/", "/ask", "/library")
            for language in LANGUAGES
            if language["code"] != DEFAULT_LANGUAGE
        )
        # The front page as it arrives in a phone's sign-in window. It carries one thing the
        # plain front page does not -- the hub's own hostname, printed for a reader to type --
        # and it is the first page anybody sees, so it is checked like the rest.
        paths.append("/?from=portal")
        for pack in self.packs():
            for title in pack.get("titles") or []:
                paths.append(
                    "/library/{0}/{1}".format(pack.get("id"), title.get("id"))
                )
        return paths


class _Handler(BaseHTTPRequestHandler):
    #: Seconds a connection may sit silent. Without it a phone that drops off the Wi-Fi in the
    #: middle of sending a file would hold its upload slot until the hub restarted.
    timeout = 30
    server_version = "enable-ai-hub"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        split = urlsplit(self.path)
        response = self.interface.respond(
            split.path,
            parse_qs(split.query),
            host=self.headers.get("Host"),
            client=self.client_address[0],
            range_header=self.headers.get("Range"),
            accept_language=self.headers.get("Accept-Language"),
        )
        self._send(response)

    def do_HEAD(self):
        split = urlsplit(self.path)
        response = self.interface.respond(
            split.path,
            parse_qs(split.query),
            host=self.headers.get("Host"),
            client=self.client_address[0],
            range_header=self.headers.get("Range"),
            accept_language=self.headers.get("Accept-Language"),
        )
        self._send(response, body=False)

    def do_POST(self):
        split = urlsplit(self.path)
        interface = self.interface
        query = parse_qs(split.query)
        about = {
            "host": self.headers.get("Host"),
            "accept_language": self.headers.get("Accept-Language"),
        }
        length = self.headers.get("Content-Length", "")
        limit = interface.post_limit(split.path)
        if limit is None or not length.isdigit():
            # Nothing was read, so the connection cannot be reused: the unread body would be
            # taken for the next request.
            return self._send(Response(404, b"", headers={"Connection": "close"}))
        length = int(length)
        too_big = length > limit + UPLOAD_FRAMING_BYTES
        slot = interface.needs_slot(split.path, length)
        if too_big or (slot and not interface.upload_slots.acquire(blocking=False)):
            # Read and thrown away rather than left unread: answering while the phone is
            # still sending resets the connection, and the reader sees the browser's error
            # page instead of the sentence saying the file was too big. Nothing is kept in
            # memory, so this needs no slot. Past the bound the connection is simply closed.
            refused = interface.receive(split.path, query, **about)
            if length > UPLOAD_DISCARD_BYTES or not self._discard(length):
                refused.headers["Connection"] = "close"
            return self._send(refused)
        try:
            # The handler's `timeout` is on this read: a phone that walks out of range
            # mid-upload raises here, and the slot it held is released below.
            response = interface.receive(
                split.path,
                query,
                content_type=self.headers.get("Content-Type"),
                body=self.rfile.read(length),
                **about
            )
        finally:
            if slot:
                interface.upload_slots.release()
        self._send(response)

    def _discard(self, length):
        while length > 0:
            chunk = self.rfile.read(min(length, 64 * 1024))
            if not chunk:
                return False
            length -= len(chunk)
        return True

    def _send(self, response, body=True):
        self.send_response(response.status)
        if response.status != 204:
            self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        for key, value in response.headers.items():
            self.send_header(key, value)
        self.end_headers()
        if body and response.body:
            self.wfile.write(response.body)

    def log_message(self, fmt, *args):
        # A hub keeps no record of what anyone read. The front page promises exactly that.
        pass


def serve(
    hub,
    library_root,
    bind="0.0.0.0",
    port=None,
    endpoint=None,
    model=DEFAULT_MODEL,
    uploads=None,
    voice=None,
    messages=None,
):
    interface = HubInterface(
        hub,
        library_root,
        endpoint=endpoint,
        model=model,
        uploads=uploads,
        voice=voice,
        messages=messages,
    )
    handler = type("Handler", (_Handler,), {"interface": interface})
    return ThreadingHTTPServer((bind, port or hub["port"]), handler)
