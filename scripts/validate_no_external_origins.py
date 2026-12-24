"""Fail the build if anything the hub serves would reach for the internet.

A hub serves its whole interface itself. That promise is easy to state and easy to break by
accident -- one pasted font tag, one icon from a CDN, one analytics snippet -- and every one
of those breaks in the only place it matters: on a phone in a room with no connection, where
the page half-loads and the reader has no way to know why.

This command walks every page and asset the hub serves and reports anything the browser
would have to fetch from somewhere else. It looks at what a browser would request, not at
what a page says: a licence record that prints an upstream address as text is fine, and the
same address in an href is not.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_web.server import HubInterface, hub_config  # noqa: E402

# Attributes whose value a browser resolves and fetches, or navigates to.
FETCHED_ATTRIBUTES = {
    "src",
    "srcset",
    "href",
    "action",
    "formaction",
    "poster",
    "data",
    "background",
    "cite",
    "ping",
    "manifest",
    "integrity",
    "imagesrcset",
}

CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.I)
CSS_IMPORT = re.compile(r"@import\s+['\"]([^'\"]+)['\"]", re.I)
META_REFRESH_URL = re.compile(r"url\s*=\s*(.+)$", re.I)

# A reference the hub can satisfy on its own. Everything else is a finding, including
# protocol-relative references, which are external references that merely look local.
LOCAL_SCHEMES = ("data:",)


class ExternalOriginError(ValueError):
    """The interface refers to something the hub cannot serve."""


def is_external(reference):
    value = (reference or "").strip()
    if not value or value.startswith("#") or value.startswith("?"):
        return False
    if value.startswith("//"):
        return True
    if value.startswith("/") or value.startswith("./") or value.startswith("../"):
        return False
    lowered = value.lower()
    for scheme in LOCAL_SCHEMES:
        if lowered.startswith(scheme):
            return False
    # A scheme, or a bare authority such as example.org/page, is external. A relative path
    # such as content/reader.md is not.
    if re.match(r"^[a-z][a-z0-9+.-]*:", lowered):
        return True
    return False


def _split_srcset(value):
    for candidate in value.split(","):
        parts = candidate.strip().split()
        if parts:
            yield parts[0]


class _Collector(HTMLParser):
    """Collect every reference in a document that a browser would resolve."""

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.references = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        for name, value in attrs:
            if value is None:
                continue
            if name in ("srcset", "imagesrcset"):
                for candidate in _split_srcset(value):
                    self.references.append(("<{0} {1}>".format(tag, name), candidate))
            elif name in FETCHED_ATTRIBUTES:
                self.references.append(("<{0} {1}>".format(tag, name), value))
            elif name == "style":
                for candidate in CSS_URL.findall(value):
                    self.references.append(("<{0} style>".format(tag), candidate))

        if tag == "meta" and (attributes.get("http-equiv") or "").lower() == "refresh":
            match = META_REFRESH_URL.search(attributes.get("content") or "")
            if match:
                self.references.append(("<meta refresh>", match.group(1).strip("'\" ")))

        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.references.extend(references_in_css(data))


def references_in_css(text):
    found = []
    for value in CSS_IMPORT.findall(text):
        found.append(("@import", value))
    for value in CSS_URL.findall(text):
        found.append(("url()", value))
    return found


def references_in_html(text):
    collector = _Collector()
    collector.feed(text)
    collector.close()
    return collector.references


#: An address written into a script: "https://…", "//host/…". A script is the one thing the
#: hub serves that can fetch on its own, without a tag in the markup for the HTML parser above
#: to find, so it is read for addresses rather than trusted.
JS_ABSOLUTE_URL = re.compile(
    r"""["'`](\s*(?:[a-z][a-z0-9+.-]*:)?//[^"'`\s]+)["'`]""", re.IGNORECASE
)


def references_in_javascript(text):
    return [("script", value) for value in JS_ABSOLUTE_URL.findall(text)]


def check_document(name, text, media_type):
    if "css" in media_type:
        references = references_in_css(text)
    elif "javascript" in media_type or "ecmascript" in media_type:
        references = references_in_javascript(text)
    elif "html" in media_type or "svg" in media_type:
        references = references_in_html(text)
        if "svg" in media_type:
            references.extend(references_in_css(text))
    else:
        return []
    return [
        {"document": name, "where": where, "reference": reference}
        for where, reference in references
        if is_external(reference)
    ]


def check_interface(library_root, assets=None):
    """Ask the interface for everything it serves, and check all of it.

    The pages are generated rather than read off disk, so a reference introduced by a
    template or by content in a manifest is checked the same way a reference typed into the
    stylesheet is.
    """
    hub = hub_config(network_name="EXAMPLE-HUB")
    interface = (
        HubInterface(hub, library_root, assets=assets)
        if assets
        else HubInterface(hub, library_root)
    )

    findings = []
    checked = []
    for path in interface.served_paths():
        # A served path may carry a query -- the front page in each language is one address per
        # language -- so it is split the way the request handler splits it, rather than being
        # passed through whole and landing on the 404 page.
        split = urlsplit(path)
        response = interface.respond(
            split.path, parse_qs(split.query), host=hub["hostname"], client="checker"
        )
        media_type = response.content_type
        text = response.body.decode("utf-8", "replace")
        checked.append(path)
        findings.extend(check_document(path, text, media_type))

    # Assets the routes above do not name are still on the hub and can still be reached.
    asset_root = interface.assets
    for asset in sorted(asset_root.rglob("*")) if asset_root.is_dir() else []:
        if not asset.is_file():
            continue
        relative = asset.relative_to(asset_root).as_posix()
        if "/" + relative in checked:
            continue
        name = "assets/" + relative
        suffix = asset.suffix.lower()
        media_type = {
            ".css": "text/css",
            ".html": "text/html",
            ".svg": "image/svg+xml",
            ".js": "text/javascript",
        }.get(suffix)
        if media_type is None:
            continue
        checked.append(name)
        findings.extend(
            check_document(name, asset.read_text(encoding="utf-8"), media_type)
        )

    return {"checked": checked, "findings": findings}


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="validate-no-external-origins",
        description="Fail when anything the hub serves would be fetched from the internet.",
    )
    parser.add_argument(
        "--library-root",
        default="examples/content-packs",
        help="directory holding content-pack directories",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    result = check_interface(args.library_root)

    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    elif result["findings"]:
        for finding in result["findings"]:
            print(
                "external origin in {document} {where}: {reference}".format(**finding),
                file=sys.stderr,
            )
    else:
        print(
            "no external origins: {0} documents checked".format(len(result["checked"]))
        )
    return 1 if result["findings"] else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
