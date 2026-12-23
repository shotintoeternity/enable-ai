#!/usr/bin/env python3
"""Build a music or film content pack from the Internet Archive.

The shelves this fills have existed since 24 August 2026 and had a generated test tone and a
test pattern on them. This is what puts real recordings and real films behind them.

**The licence work is the whole job here, and it is not the same job as for books.** Project
Gutenberg publishes one licence for everything it holds; the Internet Archive is a host, and
the licence on an item is whatever the uploader typed. So this builder trusts a definition file
and an upstream field only where they agree, and refuses in four separate ways:

* **A licence that is not free is refused.** ``docs/LICENSING.md`` condition 3 forbids a
  field-of-use restriction a deploying partner would have to police, so `NC` and `ND` fail --
  and they fail loudly, because they are where nearly all of the *interesting* material is and
  a quiet skip would let one through on a tired afternoon.
* **A public-domain claim on a sound recording published after 1925 is refused.** Under the
  Music Modernization Act's schedule, US recordings published through 1925 entered the public
  domain on 1 January 2026, 1926 arrives in 2027, and 1927 in 2028. **The Internet Archive
  carries 1927 recordings marked public domain.** Two were in an earlier draft of the music
  pack -- a Blind Lemon Jefferson and a Carter Family side, both marked
  ``creativecommons.org/licenses/publicdomain/``, both still in copyright until 2028. The
  upstream mark is necessary and it is not sufficient, and this is the check that says so.
* **A title whose upstream metadata has changed is refused.** An identifier is a string
  somebody typed; a transposed character is a different recording, and an item re-uploaded
  under the same name is a different file.
* **A download that stops early is refused.** The size in the definition is what was measured
  when the pack was chosen, and a film whose last two minutes are missing is worse than a film
  that failed to fetch.

Nothing here writes an index: audio and video carry no text to retrieve, `open_indexes` skips
an index with no chunks in it, and a search over a song is a different feature nobody has
designed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

DEFINITION_SCHEMA = "enable-ai/content-pack-definition/1"
MANIFEST_SCHEMA = "enable-ai/content-pack-manifest/1"

METADATA_URL = "https://archive.org/metadata/{archive_id}"
DOWNLOAD_URL = "https://archive.org/download/{archive_id}/{path}"
DETAILS_URL = "https://archive.org/details/{archive_id}"

USER_AGENT = "enable-ai-content-pack-builder/0.1 (offline library project)"
REQUEST_SPACING_SECONDS = 1.0
RETRIES = 3
CHUNK = 1 << 20

#: Licence URLs this build will ship, by the substring that identifies each.
#:
#: **`by` and `by-sa` are here and that is deliberate.** An earlier pass restricted the shelves
#: to public-domain marks alone and produced a museum of Edwardian American recordings and no
#: film at all -- because the good material on this host is Creative Commons rather than
#: expired. `docs/LICENSING.md` asks four questions and CC BY answers all four: the licence is
#: free, a partner needs no agreement with anybody but us, there is no field-of-use
#: restriction, and the file downloads with no account. What it adds is an obligation to
#: attribute, which the manifest carries per title and the reading view prints.
FREE_LICENCE_MARKERS = (
    "creativecommons.org/publicdomain/zero",
    "creativecommons.org/publicdomain/mark",
    "creativecommons.org/licenses/publicdomain",
    "creativecommons.org/licenses/by/",
    "creativecommons.org/licenses/by-sa/",
)

#: What must never appear in a licence URL. `-nc` is a field-of-use restriction and `-nd`
#: forbids the derivative that transcoding a film for a hub would be.
FORBIDDEN_LICENCE_MARKERS = ("-nc", "-nd", "noncommercial", "noderiv")

#: The last year a US **sound recording** can have been published and be in the public domain
#: today. Bump it on 1 January of the year the next one lands: 1926 becomes free in 2027.
PUBLIC_DOMAIN_RECORDING_YEAR = 1925

#: The last year a US **published work** -- a film, among other things -- can have been
#: published and be in the public domain today. It is 95 years, so in 2026 that is 1930.
#:
#: **These two numbers are different and confusing them costs a catalogue.** Sound recordings
#: were carved out of ordinary copyright until the Music Modernization Act and run on their own
#: schedule; films never were. A pack says which of the two it is, in `public_domain_year`.
PUBLIC_DOMAIN_WORK_YEAR = 1930


class BuildError(Exception):
    pass


def load_definition(path):
    definition = json.loads(Path(path).read_text(encoding="utf-8"))
    if definition.get("schema") != DEFINITION_SCHEMA:
        raise BuildError(
            "{0} is {1}, this builder reads {2}".format(
                path, definition.get("schema"), DEFINITION_SCHEMA
            )
        )
    return definition


def _get(url, opener=None):
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last = None
    for attempt in range(RETRIES):
        try:
            with opener(request, timeout=120) as response:
                return response.read()
        except (urllib.error.URLError, OSError) as exc:  # noqa: PERF203
            last = exc
            time.sleep(REQUEST_SPACING_SECONDS * (attempt + 1))
    raise BuildError("could not fetch {0}: {1}".format(url, last))


_METADATA_CACHE = {}


def fetch_metadata(archive_id, opener=None):
    # A collection item can carry hundreds of tracks, and every one of them would otherwise ask
    # the Internet Archive the same question. One fetch per item, not per title.
    if archive_id in _METADATA_CACHE:
        return _METADATA_CACHE[archive_id]
    body = _get(METADATA_URL.format(archive_id=archive_id), opener=opener)
    try:
        document = json.loads(body)
    except ValueError as exc:
        raise BuildError("{0} did not return JSON: {1}".format(archive_id, exc))
    if not document.get("metadata"):
        raise BuildError("{0} is not an item on the Internet Archive".format(archive_id))
    _METADATA_CACHE[archive_id] = document
    return document


def licence_is_free(url, year=None, public_domain_year=None):
    """Whether a licence URL is one this project may put in a default image.

    Returns `(ok, reason)`. The reason is carried into the refusal so a build log says which
    of the four conditions the item failed rather than only that it failed.
    """
    if not url:
        # **No licence field is not the same as no licence, and treating them as one cost this
        # project its entire film catalogue for two days.** A Creative Commons URL is something
        # an uploader types; a film whose copyright expired has nobody to type it. The Internet
        # Archive holds 5,093 pre-1931 features -- Caligari, Potemkin, Keaton, the Chaplin
        # shorts -- and requiring an explicit mark excluded nearly all of them while a search
        # restricted to Prelinger returned 1950s American industrial films and nothing else.
        #
        # So an item with no licence field is judged on its date, which is the same evidence a
        # court would use, and refused when the date does not carry it.
        if year is not None and public_domain_year is not None and year <= public_domain_year:
            return True, ""
        if public_domain_year is None:
            return False, "the item records no licence and this pack sets no public-domain year"
        return False, (
            "the item records no licence and was published in {0}; this pack treats {1} and "
            "earlier as public domain".format(year if year is not None else "an unstated year",
                                              public_domain_year)
        )
    lowered = str(url).lower()
    for marker in FORBIDDEN_LICENCE_MARKERS:
        if marker in lowered:
            return False, (
                "{0} carries `{1}`, which is a field-of-use restriction a deploying partner "
                "would have to police -- docs/LICENSING.md condition 3".format(url, marker)
            )
    for marker in FREE_LICENCE_MARKERS:
        if marker in lowered:
            return True, ""
    return False, "{0} is not a licence this build recognises as free".format(url)


def recording_year(metadata):
    for key in ("date", "year", "publicdate"):
        value = str(metadata.get(key) or "")[:4]
        if value.isdigit():
            return int(value)
    return None


def check_public_domain_year(metadata, licence_url, owner_accepted=None, cutoff=None):
    """Refuse a public-domain claim on a recording too new to have one.

    Only applies to a *public domain* claim. A CC BY item is licensed by whoever holds the
    copyright and its date says nothing about whether they could.

    **`owner_accepted` is an override and it is deliberately not a way to make this quiet.**
    The check exists because an upstream mark can be wrong, and it refused the best world music
    on the Archive -- `InternationalFolkDances`, 555 tracks from seventy countries, dated by its
    2009 upload rather than by its recordings. Whether to carry that anyway is the project
    owner's call and not this script's: they own the hub, they carry the risk, and a builder
    that overrules them is a builder that decides what a library may hold.

    What the override does **not** do is hide the decision. A title accepted this way is marked
    `owner_accepted` in the manifest with the reason attached, so a partner reading the pack can
    see exactly which records rest on somebody's judgement rather than on a verified date -- and
    can drop those tracks without touching the rest.
    """
    lowered = str(licence_url or "").lower()
    if licence_url and "publicdomain" not in lowered and "/zero" not in lowered:
        return
    if not licence_url:
        # Already judged on its date by `licence_is_free`; there is no upstream claim to check.
        return
    cutoff = PUBLIC_DOMAIN_RECORDING_YEAR if cutoff is None else cutoff
    year = recording_year(metadata)
    if year is None:
        raise BuildError(
            "claims public domain and records no date, so nothing here can tell whether that "
            "is true"
        )
    if year > cutoff:
        if owner_accepted:
            return "published {0}, which is later than the {1} this pack needs for the "\
                   "public-domain claim upstream to be checkable. Accepted by the project "\
                   "owner anyway: {2}".format(year, cutoff, owner_accepted)
        raise BuildError(
            "is marked public domain upstream and was published in {0}. This pack treats {1} "
            "and earlier as public domain; {0} is not free until 1 January {2}. The upstream "
            # The Music Modernization Act gives a recording published 1923-1946 a hundred years
            # from publication, so a 1927 side is free on 1 January 2028.
            "mark is wrong.".format(year, PUBLIC_DOMAIN_RECORDING_YEAR, year + 101)
        )


def find_file(document, name):
    for entry in document.get("files") or []:
        if entry.get("name") == name:
            return entry
    raise BuildError("the item no longer carries {0}".format(name))


def build_title(definition_title, pack_root, opener=None, fetch=True, public_domain_year=None):
    """Verify one title against its upstream record and fetch it. Returns a manifest entry."""
    archive_id = definition_title["archive_id"]
    document = fetch_metadata(archive_id, opener=opener)
    metadata = document["metadata"]

    licence_url = metadata.get("licenseurl")
    year = recording_year(metadata)
    ok, reason = licence_is_free(licence_url, year=year, public_domain_year=public_domain_year)
    if not ok:
        raise BuildError(reason)
    owner_accepted = definition_title.get("owner_accepted")
    caveat = check_public_domain_year(
        metadata, licence_url, owner_accepted=owner_accepted, cutoff=public_domain_year
    )

    expected = definition_title.get("expect_licenseurl")
    if expected and str(expected) != str(licence_url):
        raise BuildError(
            "the licence changed upstream: the pack was chosen against {0} and the item now "
            "says {1}".format(expected, licence_url)
        )

    entry = find_file(document, definition_title["expect_file"])
    size = int(entry.get("size") or 0)
    if size != int(definition_title["expect_size_bytes"]):
        raise BuildError(
            "{0} is {1} bytes upstream and the pack was chosen against {2}: it is a different "
            "file under the same name".format(entry["name"], size, definition_title["expect_size_bytes"])
        )

    suffix = Path(definition_title["expect_file"]).suffix
    relative = "content/{0}{1}".format(definition_title["id"], suffix)
    target = Path(pack_root) / relative

    if fetch and target.is_file() and target.stat().st_size == size:
        # Already here at the size chosen: re-describing a pack (new titles, new order) should
        # not mean fetching 6.5 GB of film again. Hashed, not trusted.
        sha256 = _sha256(target)
    elif fetch:
        target.parent.mkdir(parents=True, exist_ok=True)
        url = DOWNLOAD_URL.format(
            archive_id=archive_id,
            path=urllib.parse.quote(definition_title["expect_file"]),
        )
        sha256 = _download(url, target, size, opener=opener)
    else:
        sha256 = "0" * 64

    creator = metadata.get("creator")
    if isinstance(creator, list):
        creator = creator[0] if creator else None

    artifact = {
        "path": relative,
        "media_type": definition_title["media_type"],
        "size_bytes": size,
        "sha256": sha256,
    }
    length = entry.get("length")
    seconds = _seconds(length)
    if seconds is not None:
        artifact["duration_seconds"] = seconds

    entry = {
        "id": definition_title["id"],
        "title": definition_title.get("expect_title") or metadata.get("title"),
        "author": definition_title.get("expect_creator") or creator or "Unknown",
        "kind": "audio" if definition_title["media_type"].startswith("audio/") else "video",
        "languages": definition_title.get("languages") or ["mul"],
        "topics": definition_title.get("topics") or [],
        "upstream": {
            "name": "Internet Archive",
            "homepage": "https://archive.org/",
            "source_url": DETAILS_URL.format(archive_id=archive_id),
            "version": archive_id,
            "retrieved_at": date.today().isoformat(),
        },
        "licence": _licence_record(licence_url, creator, caveat=caveat),
        "artifacts": [artifact],
    }
    if caveat:
        entry["owner_accepted"] = True
    return entry


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url, target, size, opener=None):
    """Fetch one artifact, resuming a finished one and retrying a failed one.

    **Both halves of this were learned the hard way on the same run.** A 565-track fetch died
    at track 83 on a single `HTTP 500` from the Internet Archive, and it died completely: the
    metadata path had retries and the download path did not, so one transient server error
    threw away twenty minutes of work and 183 MB that were already on disk.

    So a download that already sits on disk at the right size is not fetched again -- which
    makes the whole build resumable, and makes re-running it after a failure cost only what is
    missing -- and a download that fails is retried before it is given up on.
    """
    if target.exists() and target.stat().st_size == size:
        digest = hashlib.sha256()
        with open(target, "rb") as handle:
            for block in iter(lambda: handle.read(CHUNK), b""):
                digest.update(block)
        return digest.hexdigest()

    last = None
    for attempt in range(RETRIES):
        digest = hashlib.sha256()
        written = 0
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with (opener or urllib.request.urlopen)(request, timeout=600) as response, open(
                target, "wb"
            ) as handle:
                while True:
                    block = response.read(CHUNK)
                    if not block:
                        break
                    handle.write(block)
                    digest.update(block)
                    written += len(block)
        except (urllib.error.URLError, OSError) as exc:  # noqa: PERF203
            last = exc
            time.sleep(REQUEST_SPACING_SECONDS * (attempt + 1))
            continue
        if written == size:
            return digest.hexdigest()
        last = "stopped at {0} of {1} bytes".format(written, size)
        time.sleep(REQUEST_SPACING_SECONDS * (attempt + 1))

    if target.exists():
        target.unlink()
    raise BuildError(
        "the download failed after {0} attempts: {1}. A film missing its last two minutes is "
        "worse than one that failed to fetch.".format(RETRIES, last)
    )


def _seconds(length):
    if length is None:
        return None
    text = str(length)
    try:
        if ":" in text:
            parts = [float(part) for part in text.split(":")]
            total = 0.0
            for part in parts:
                total = total * 60 + part
            return int(round(total))
        return int(round(float(text)))
    except ValueError:
        return None


def _licence_record(url, creator, caveat=None):
    lowered = str(url).lower()
    if "by-sa" in lowered:
        expression, name = "CC-BY-SA-3.0", "Creative Commons Attribution-ShareAlike"
    elif "/licenses/by/" in lowered:
        expression, name = "CC-BY-4.0", "Creative Commons Attribution"
    elif "/zero" in lowered:
        expression, name = "CC0-1.0", "Creative Commons Zero"
    else:
        expression, name = "Public-Domain", "Public domain"
    attribution = (
        # An attribution licence is an obligation rather than a formality, and the place it has
        # to be discharged is the page a reader opens -- which prints this field.
        "Attribution required: {0}".format(creator or "see the upstream record")
        if expression.startswith("CC-BY")
        else "No attribution is required; it is recorded because a reader should know."
    )
    return {
        "expression": expression,
        "name": name,
        "url": str(url),
        "checked_at": date.today().isoformat(),
        "redistributable": True,
        "field_of_use_restriction": False,
        "requires_account_or_clickthrough": False,
        # A track the owner accepted on an unverifiable date does not enter a default image on
        # its own say-so. Somebody has to look at it first, and this is the field that says so.
        "default_image_allowed": not caveat,
        "notes": ("{0} PROVENANCE: {1}".format(attribution, caveat) if caveat else attribution),
    }


def build(definition, output, opener=None, fetch=True):
    pack = dict(definition["pack"])
    kind = pack.pop("kind", None)
    # 1925 for sound recordings, 1930 for films. A pack says which it is.
    public_domain_year = pack.pop("public_domain_year", None)
    root = Path(output)
    root.mkdir(parents=True, exist_ok=True)

    contents, refused = [], []
    for title in definition["titles"]:
        suffix = Path(title["expect_file"]).suffix
        resumed = (root / "content" / (title["id"] + suffix)).exists()
        try:
            contents.append(
                build_title(
                    title, root, opener=opener, fetch=fetch,
                    public_domain_year=public_domain_year,
                )
            )
            print(
                "  {0} {1}".format("resumed " if resumed else "ok     ", title["id"]),
                file=sys.stderr,
            )
        except BuildError as exc:
            refused.append({"id": title["id"], "archive_id": title.get("archive_id"), "why": str(exc)})
            print("  REFUSED {0}: {1}".format(title["id"], exc), file=sys.stderr)
        if fetch and not resumed:
            time.sleep(REQUEST_SPACING_SECONDS)

    if not contents:
        raise BuildError("every title was refused; there is no pack to write")

    pack["created_at"] = date.today().isoformat()
    manifest = {"schema": MANIFEST_SCHEMA, "pack": pack, "contents": contents}
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest, refused


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("definition", help="a content-pack definition under content-packs/")
    parser.add_argument("--output", required=True, help="directory to build the pack into")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="verify every licence, date and file upstream and download nothing",
    )
    args = parser.parse_args(argv)

    definition = load_definition(args.definition)
    print(
        "{0}: {1} titles".format(definition["pack"]["id"], len(definition["titles"])),
        file=sys.stderr,
    )
    manifest, refused = build(definition, args.output, fetch=not args.check_only)
    total = sum(a["size_bytes"] for c in manifest["contents"] for a in c["artifacts"])
    print(
        "\n{0}: {1} kept, {2} refused, {3:.1f} MB".format(
            definition["pack"]["id"], len(manifest["contents"]), len(refused), total / 1e6
        ),
        file=sys.stderr,
    )
    return 1 if refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
