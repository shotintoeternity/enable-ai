"""Build a real content pack from Project Gutenberg.

The pack this produces is the first thing a hub could carry that a reader would recognise as
a library. The decisions it encodes -- why the pack normalises to text, why the boilerplate
is stripped and what that does to the licence, and what the pack deliberately does not carry
-- are in [`docs/CONTENT_PACKS.md`](../docs/CONTENT_PACKS.md#project-gutenberg-packs).

Three things here are guards rather than features, because each of them is a way a pack can be
wrong while looking right:

- A download that stops early is rejected. The first fetch written against this API returned a
  truncated file with no error at the HTTP level, and a pack whose third chapter is missing is
  worse than a pack that failed to build.
- A title that does not match what the definition says it is, is rejected. Gutenberg ids are
  small integers, and a transposed digit is a different book.
- A body that still mentions Project Gutenberg after stripping is rejected, because the
  licence classification in the manifest is only true of a text with the boilerplate gone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from villagewell_content.index import build_index, write_json  # noqa: E402

DEFINITION_SCHEMA = "enable-ai/content-pack-definition/1"
MANIFEST_SCHEMA = "enable-ai/content-pack-manifest/1"

# The plain-text form Gutenberg publishes for nearly every title. `/ebooks/<id>.txt.utf-8`
# redirects here; this is the address the redirect lands on, so it is the one recorded as
# `upstream.source_url`.
TEXT_URL = "https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt"
HOMEPAGE_URL = "https://www.gutenberg.org/ebooks/{id}"
LICENCE_URL = "https://www.gutenberg.org/policy/license.html"

USER_AGENT = "enable-ai-content-pack-builder/0.1 (offline library project)"

# The rsync module `gutenberg-epub` on any Project Gutenberg mirror is rooted at the
# generated-files tree, so a title's plain text is `<id>/pg<id>.txt`. Populating a local
# mirror is the route Gutenberg's robot-access policy points bulk users at, and it is the only
# route this builder will use for more than a handful of titles:
#
#   rsync -a --files-from=ids.txt aleph.gutenberg.org::gutenberg-epub mirror/
MIRROR_TEXT_PATH = "{id}/pg{id}.txt"
BULK_TITLE_LIMIT = 50
REQUEST_SPACING_SECONDS = 2.0
RETRIES = 3

START_MARKER = re.compile(
    r"^\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*\s*$",
    re.IGNORECASE | re.MULTILINE,
)
END_MARKER = re.compile(
    r"^\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*\s*$",
    re.IGNORECASE | re.MULTILINE,
)
PUBLIC_DOMAIN_HEADER = "anyone anywhere in the United States"
GUTENBERG_MENTION = re.compile(r"project\s+gutenberg", re.IGNORECASE)

# Boilerplate Gutenberg leaves *inside* its own markers, which older editions have and newer
# ones do not. Across the whole archive this is not a rounding error: 18,012 of 77,597 works
# were refused for still naming Project Gutenberg after stripping, and roughly 15,700 of those
# are the mechanical shapes below rather than books with a licence problem
# (`measurements/wp3-gutenberg-full-archive/full-archive.md`).
#
# Every rule here is anchored to a *position* — the run of paragraphs the body opens with, or
# the single paragraph it ends with — and never to a phrase found anywhere. That is the whole
# design, because the two ways of being wrong are not equally bad. A stripper that removes too
# little refuses a title and says which one; a stripper that removes too much publishes an
# edited book under a licence record asserting nothing was edited, and nothing downstream can
# tell. So anything these rules do not recognise in the one place they look is left where it
# is, the guard below fires, and the title is refused exactly as it is today.
LEADING_NOTES = (
    # "Note: Project Gutenberg also has an HTML version of this file which includes the
    # original illustrations. See 20220-h.htm or 20220-h.zip: ..."
    ("html-version note", re.compile(r"^\s*Note:\s*Project Gutenberg also has an", re.IGNORECASE)),
    # "E-text prepared by Roger Frank and the Project Gutenberg Online Distributed
    # Proofreading Team", "Produced by An Anonymous Project Gutenberg Volunteer, and David
    # Widger". These sit above the note when both are present, so recognising only the note
    # recovers almost none of the titles that carry one.
    (
        "production credit",
        re.compile(r"^\s*(?:E-?text\s+)?(?:prepared|produced|transcribed)\s+by\b", re.IGNORECASE),
    ),
)
# "End of Project Gutenberg's Medical Essays, by Oliver Wendell Holmes, Sr." — the last thing
# in the body, below the work's own ending, above the end marker.
CLOSING_LINE = re.compile(r"^\s*End of (?:the )?Project Gutenberg", re.IGNORECASE)

# A closing line is one sentence, and wraps onto a second when the title and author are long.
# Anything longer that happens to start that way is not the shape this recognises, so it is
# left alone and refused rather than removed on the strength of its first four words.
CLOSING_LINE_MAX_LINES = 3

# Chapter headings as Gutenberg's plain text writes them. Retrieval sections on headings, so
# without this a novel is one section and every citation in it carries the same label.
CHAPTER_HEADING = re.compile(
    r"^\s{0,8}("
    # "CHAPTER XIV", "BOOK ONE", "Letter 4", with or without a title after it
    r"(?:CHAPTER|Chapter|CHAPTER|LETTER|Letter|BOOK|Book|PART|Part|ACT|Act)\s+"
    r"(?:[IVXLCDM]+|[0-9]+|[A-Z][a-z]+)\b.*"
    # "IV." alone, or "IV.   The Boscombe Valley Mystery"
    r"|[IVXLCDM]{1,7}\.(?:\s+\S.*)?"
    r"|[0-9]{1,3}\.(?:\s+\S.*)?"
    # "STORY OF THE DOOR" -- a short all-capitals line, which is how several of these
    # editions name a chapter that has no number
    r"|[A-Z][A-Z0-9 .,'’’-]{3,58}"
    r")\s*$"
)

LANGUAGE_CODES = {"english": "en", "french": "fr", "german": "de", "spanish": "es"}


class PackBuildError(Exception):
    """The pack cannot be built as specified, and building it anyway would be a lie."""


def _normalise_title(value):
    """Compare titles without arguing about typography.

    Gutenberg writes curly apostrophes; a definition file typed by a person writes straight
    ones. Neither is wrong and the difference must not fail a build.
    """
    folded = unicodedata.normalize("NFKD", value or "")
    folded = folded.replace("’", "'").replace("‘", "'")
    folded = folded.replace("“", '"').replace("”", '"')
    folded = re.sub(r"[\s]+", " ", folded)
    return folded.strip().lower()


def fetch_text(url, opener=None, retries=RETRIES, sleep=time.sleep):
    """Fetch one title, and refuse a body that arrived incomplete.

    `Content-Length` is checked when the server sends one. A short read raises rather than
    returning what arrived, because the caller has no way to tell a short book from a
    truncated one.
    """
    opener = opener or urllib.request.urlopen
    last_error = None
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with opener(request, timeout=120) as response:
                declared = response.headers.get("Content-Length")
                body = response.read()
            if declared is not None and len(body) != int(declared):
                raise PackBuildError(
                    "{0}: server declared {1} bytes and sent {2}".format(
                        url, int(declared), len(body)
                    )
                )
            return body.decode("utf-8-sig")
        except (urllib.error.URLError, PackBuildError, OSError) as exc:
            last_error = exc
            if attempt < retries:
                sleep(attempt * REQUEST_SPACING_SECONDS)
    raise PackBuildError("{0}: gave up after {1} attempts: {2}".format(url, retries, last_error))


def mirror_fetch(mirror_root, stats=None):
    """Read titles from a local Project Gutenberg mirror instead of asking a server.

    Gutenberg's robot-access policy is explicit that the website is for human users and that
    automated access will get an address blocked. A local mirror populated by rsync is the
    sanctioned route, and it is also the only one that makes sense at scale: sixty thousand
    HTTP requests is a bad way to ask for something that can be one connection.
    """
    stats = {"network": 0, "cache": 0} if stats is None else stats
    root = Path(mirror_root)

    def read(url):
        work_id = re.search(r"pg(\d+)\.txt$", url)
        if not work_id:
            raise PackBuildError("cannot tell which title {0} is".format(url))
        path = root / MIRROR_TEXT_PATH.format(id=work_id.group(1))
        if not path.is_file():
            raise PackBuildError(
                "{0} is not in the mirror; rsync it first".format(path)
            )
        stats["cache"] += 1
        return path.read_text(encoding="utf-8-sig", errors="replace")

    return read


def titles_from_catalogue(catalogue_path, language, limit, offset=0):
    """Select a titled set by querying the catalogue rather than typing it out.

    A curated pack is a list somebody wrote and can defend, one line each. A pack of ten
    thousand books is a query, and pretending otherwise would mean a definition file nobody
    can read or review.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    from villagewell_content.catalogue import Catalogue

    with Catalogue(catalogue_path) as catalogue:
        rows = catalogue.connection.execute(
            "SELECT id, title, author FROM work WHERE kind = 'Text'"
            + (" AND language = ?" if language else "")
            + " ORDER BY id LIMIT ? OFFSET ?",
            ([language] if language else []) + [limit, offset],
        ).fetchall()

    titles = []
    for row in rows:
        titles.append(
            {
                "id": "pg{0}-{1}".format(row["id"], _slug(row["title"])),
                "gutenberg_id": row["id"],
                "expect_title": row["title"],
                # The id came out of the catalogue, so it cannot be the transposed digit the
                # title check exists to catch. Catalogue metadata and the file's own header
                # disagree about typography often enough -- "Moby Dick; Or, The Whale" against
                # "Moby-Dick; or, The Whale" -- that enforcing it here would throw away real
                # books over punctuation.
                "trust_id": True,
                "topics": [],
                "why": "selected from the Project Gutenberg catalogue",
            }
        )
    return titles


def _slug(value):
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return (slug or "untitled")[:60].rstrip("-")


def cached_fetch(cache_dir, fetch=fetch_text, stats=None):
    """Fetch through a local cache of the exact bytes Gutenberg served.

    Rebuilding a pack is a normal thing to do -- changing the title list, changing how the
    text is normalised -- and none of those are reasons to ask someone else's server for the
    same twelve books again. With a cache dir the second build does no network at all.

    `stats` counts which kind of build this was. A record that does not say whether its
    timings include the downloads is a record whose fetch time means nothing.
    """
    stats = {"network": 0, "cache": 0} if stats is None else stats

    if cache_dir is None:
        def fetch_over_network(url):
            stats["network"] += 1
            return fetch(url)

        return fetch_over_network

    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)

    def fetch_or_read(url):
        name = url.rsplit("/", 1)[-1]
        path = cache / name
        if path.is_file():
            stats["cache"] += 1
            return path.read_text(encoding="utf-8")
        stats["network"] += 1
        text = fetch(url)
        path.write_text(text, encoding="utf-8")
        return text

    return fetch_or_read


def header_fields(text):
    fields = {}
    for name in ("Title", "Author", "Language", "Release date", "Most recently updated"):
        match = re.search(r"^%s: (.+)$" % re.escape(name), text, re.MULTILINE)
        if match:
            fields[name] = match.group(1).strip()
    return fields


def _paragraphs(lines):
    """Index every run of non-blank lines, so a rule can name one and only one of them."""
    spans = []
    position = 0
    while position < len(lines):
        if not lines[position].strip():
            position += 1
            continue
        stop = position
        while stop < len(lines) and lines[stop].strip():
            stop += 1
        spans.append((position, stop))
        position = stop
    return spans


def strip_inner_boilerplate(body):
    """Remove the boilerplate Gutenberg leaves between its own markers.

    Returns the body and a list of `(variant, text)` pairs naming what came out, so a build
    record can say what was removed from which title rather than only that something was.

    Nothing here searches the work. The leading rules read the paragraphs the body opens with
    and stop at the first one that is not a recognised note; the closing rule reads the last
    paragraph and no other. A title whose boilerplate is somewhere else keeps it and is
    refused by the caller, which is the safe direction.
    """
    lines = body.splitlines()
    removed = []

    # The run of notes the body opens with, taken as a run rather than one paragraph at a
    # time. `E-text prepared by Al Haines` names nobody but Al Haines, and sits above a note
    # that does name Project Gutenberg (work 26080); read alone it is unrecognisable as
    # boilerplate, and read as the first line of the block it obviously is one.
    opening = []
    for start, stop in _paragraphs(lines):
        block = lines[start:stop]
        variant = next(
            (name for name, pattern in LEADING_NOTES if pattern.match(block[0])), None
        )
        if variant is None:
            break
        opening.append((variant, start, stop, "\n".join(block)))

    # ...and cut no further than the last paragraph of that run which names Project Gutenberg.
    # Without a mention somewhere in the run there is no evidence any of it is Gutenberg's
    # rather than the author's, so none of it goes -- and a body with no mention in it was
    # never being refused in the first place.
    last_named = max(
        (position for position, note in enumerate(opening) if GUTENBERG_MENTION.search(note[3])),
        default=None,
    )
    if last_named is not None:
        opening = opening[: last_named + 1]
        removed.extend((variant, text) for variant, _start, _stop, text in opening)
        lines = lines[opening[-1][2] :]

    spans = _paragraphs(lines)
    if spans:
        start, stop = spans[-1]
        block = lines[start:stop]
        if CLOSING_LINE.match(block[0]) and len(block) <= CLOSING_LINE_MAX_LINES:
            removed.append(("closing line", "\n".join(block)))
            lines = lines[:start]

    if not removed:
        return body, removed
    return "\n".join(lines) + "\n", removed


def strip_boilerplate(text, removed=None):
    """Return the work itself, without Project Gutenberg's wrapper.

    Both markers must be present. Their absence usually means a truncated download rather
    than an unusual edition, which is exactly the case worth failing on.

    `removed` collects the inner boilerplate this took out, for a caller that records it.
    """
    start = START_MARKER.search(text)
    if start is None:
        raise PackBuildError("no Project Gutenberg start marker; the download is incomplete")
    end = END_MARKER.search(text, start.end())
    if end is None:
        raise PackBuildError("no Project Gutenberg end marker; the download is incomplete")

    header = text[: start.start()]
    if PUBLIC_DOMAIN_HEADER not in header:
        raise PackBuildError(
            "header does not carry Gutenberg's public-domain statement; this title may be "
            "copyrighted and used with permission, which is a different licence"
        )

    body = text[start.end() : end.start()]
    body, taken = strip_inner_boilerplate(body)
    if removed is not None:
        removed.extend(taken)

    remaining = [
        line.strip()
        for line in body.splitlines()
        if GUTENBERG_MENTION.search(line)
    ]
    if remaining:
        raise PackBuildError(
            "the work still mentions Project Gutenberg after stripping, so the manifest's "
            "licence record would not be true of it: {0}".format(remaining[:3])
        )
    return body, header


def normalise_to_markdown(body, title, author):
    """Turn Gutenberg's plain text into the markdown the index already understands.

    Retrieval splits on headings and cites a line span. Left as plain text a novel is one
    section, so every citation in a 200,000-word book carries the same section label and a
    reader following one has no idea where they landed. Marking the chapter headings the
    book already has costs nothing and makes the citation say `Moby Dick - CHAPTER 36`.
    """
    # The author is recorded in the manifest and shown beside the title by the reader view.
    # It is deliberately not written into the artifact: the retrieval path indexes headings
    # and plain lines, not inline markdown, so a `_name_` here would be read out literally.
    lines = ["# {0}".format(title), ""]

    source = [raw.rstrip() for raw in body.splitlines()]
    candidates = [bool(line.strip()) and bool(CHAPTER_HEADING.match(line)) for line in source]

    # A table of contents is a run of things that look exactly like chapter headings, and
    # marking those turns the front matter of every book into a few dozen empty sections. The
    # signal that separates the two is what comes next: a real chapter heading is followed by
    # the chapter, and a contents entry is followed by the next contents entry.
    def followed_by_prose(position):
        for ahead in range(position + 1, len(source)):
            if not source[ahead].strip():
                continue
            return not candidates[ahead]
        return False

    chapters = 0
    contents_entries = 0
    for position, line in enumerate(source):
        if not candidates[position]:
            lines.append(line)
        elif followed_by_prose(position):
            chapters += 1
            lines.append("## {0}".format(line.strip()))
        else:
            # A contents entry. Marking it as a list item rather than leaving it bare is what
            # keeps a book's table of contents readable: the reader view joins consecutive
            # plain lines into a paragraph, which turned thirty-eight chapter names into one
            # unbroken sentence. Nothing is removed -- the entry is still there, as a list.
            contents_entries += 1
            lines.append("- {0}".format(line.strip()))

    # Collapse the runs of blank lines Gutenberg uses for page breaks, which otherwise
    # become empty chunks and pad every line span.
    collapsed = []
    blanks = 0
    for line in lines:
        if line.strip():
            blanks = 0
            collapsed.append(line)
        else:
            blanks += 1
            if blanks <= 1:
                collapsed.append("")
    while collapsed and not collapsed[-1].strip():
        collapsed.pop()

    return "\n".join(collapsed) + "\n", chapters, contents_entries


def sha256_bytes(data):
    digest = hashlib.sha256()
    digest.update(data)
    return digest.hexdigest()


def language_code(name):
    return LANGUAGE_CODES.get((name or "").strip().lower(), "en")


def build_title(entry, text, retrieved_at):
    fields = header_fields(text)
    found = fields.get("Title", "")
    expected = entry.get("expect_title", "")
    if not entry.get("trust_id") and _normalise_title(found) != _normalise_title(expected):
        raise PackBuildError(
            "Gutenberg id {0} is {1!r}, and the definition says {2!r}".format(
                entry["gutenberg_id"], found, expected
            )
        )

    removed = []
    body, _header = strip_boilerplate(text, removed=removed)
    author = fields.get("Author")
    markdown, chapters, contents_entries = normalise_to_markdown(body, found, author)
    encoded = markdown.encode("utf-8")
    artifact_path = "content/{0}.md".format(entry["id"])

    content = {
        "id": entry["id"],
        "title": found,
        "kind": "ebook",
        "languages": [language_code(fields.get("Language"))],
        "topics": sorted(entry.get("topics") or []),
        "upstream": {
            "name": "Project Gutenberg",
            "homepage": HOMEPAGE_URL.format(id=entry["gutenberg_id"]),
            "source_url": TEXT_URL.format(id=entry["gutenberg_id"]),
            "version": fields.get("Most recently updated") or fields.get("Release date") or "",
            "retrieved_at": retrieved_at,
        },
        "licence": {
            "expression": "Public-Domain",
            "name": "Public domain in the United States",
            "url": LICENCE_URL,
            "checked_at": retrieved_at,
            "redistributable": True,
            "field_of_use_restriction": False,
            "requires_account_or_clickthrough": False,
            "default_image_allowed": True,
            "notes": (
                "Gutenberg's header states the work is free to use in the United States "
                "with almost no restriction. The Project Gutenberg License applies to the "
                "trademark and to copies that keep the boilerplate, and its non-commercial "
                "terms would be a field-of-use restriction under docs/LICENSING.md. This "
                "artifact carries no boilerplate and no reference to Project Gutenberg, so "
                "what is shipped is the underlying public-domain work. Public-domain status "
                "outside the United States varies with the author's death date and is not "
                "asserted here."
            ),
        },
        "artifacts": [
            {
                "path": artifact_path,
                "media_type": "text/markdown",
                "size_bytes": len(encoded),
                "sha256": sha256_bytes(encoded),
            }
        ],
    }
    if author:
        content["author"] = author

    return content, encoded, {
        "id": entry["id"],
        "gutenberg_id": entry["gutenberg_id"],
        "title": found,
        "author": author or "",
        "downloaded_bytes": len(text.encode("utf-8")),
        "artifact_bytes": len(encoded),
        "chapter_headings": chapters,
        "contents_entries": contents_entries,
        # Named rather than counted: the licence record below asserts the artifact carries no
        # boilerplate, and this is the list of what had to come out for that to be true.
        "boilerplate_removed": [variant for variant, _text in removed],
        "why": entry.get("why", ""),
    }


def build_pack(
    definition_path,
    output_dir,
    retrieved_at=None,
    fetch=fetch_text,
    sleep=time.sleep,
    cache_dir=None,
    titles=None,
    space_requests=True,
    skip_failures=False,
):
    definition = json.loads(Path(definition_path).read_text(encoding="utf-8"))
    if definition.get("schema") != DEFINITION_SCHEMA:
        raise PackBuildError("not a content-pack definition: {0}".format(definition_path))
    if titles is not None:
        definition = dict(definition, titles=titles)
    if len(definition["titles"]) > BULK_TITLE_LIMIT and space_requests:
        raise PackBuildError(
            "{0} titles is past the point where one-request-at-a-time is polite; use "
            "--mirror-root against an rsync mirror, which is what Gutenberg asks bulk "
            "users to do".format(len(definition["titles"]))
        )

    retrieved_at = retrieved_at or date.today().isoformat()
    output = Path(output_dir)
    (output / "content").mkdir(parents=True, exist_ok=True)

    fetch_stats = {"network": 0, "cache": 0}
    fetch = cached_fetch(cache_dir, fetch, stats=fetch_stats)
    started = time.time()
    contents = []
    records = []
    skipped = []
    for position, entry in enumerate(definition["titles"]):
        url = TEXT_URL.format(id=entry["gutenberg_id"])
        cached = cache_dir and (Path(cache_dir) / url.rsplit("/", 1)[-1]).is_file()
        if position and space_requests and not cached:
            sleep(REQUEST_SPACING_SECONDS)
        try:
            text = fetch(url)
            content, encoded, record = build_title(entry, text, retrieved_at)
        except PackBuildError as exc:
            # At twelve titles a bad edition is a decision to make. At ten thousand it is a
            # statistic, and stopping the build for each one would mean never finishing; the
            # skipped titles are recorded by name so the count is never silent.
            if not skip_failures:
                raise PackBuildError("{0}: {1}".format(entry["id"], exc))
            skipped.append({"id": entry["id"], "reason": str(exc)})
            continue
        (output / content["artifacts"][0]["path"]).write_bytes(encoded)
        contents.append(content)
        records.append(record)

    pack = dict(definition["pack"])
    pack["created_at"] = retrieved_at
    manifest = {"schema": MANIFEST_SCHEMA, "pack": pack, "contents": contents}
    write_json(manifest, output / "manifest.json")
    fetched_seconds = time.time() - started

    index_started = time.time()
    index = build_index(
        output, output / "index.sqlite3", built_at=retrieved_at + "T00:00:00+00:00"
    )
    index_seconds = time.time() - index_started

    artifact_bytes = sum(record["artifact_bytes"] for record in records)
    boilerplate_removed = {}
    for record in records:
        for variant in record["boilerplate_removed"]:
            boilerplate_removed[variant] = boilerplate_removed.get(variant, 0) + 1
    return {
        "schema": "enable-ai/content-pack-build-record/1",
        "pack_id": pack["id"],
        "pack_version": pack["version"],
        "built_at": retrieved_at,
        "definition": Path(definition_path).name,
        "titles": records,
        "skipped": skipped,
        "measurements": {
            "titles": len(records),
            "skipped": len(skipped),
            # How many titles each inner-boilerplate rule was needed for. A rule whose count
            # is zero on a whole-archive build is a rule that is no longer earning its risk.
            "boilerplate_removed": boilerplate_removed,
            "content_bytes": artifact_bytes,
            "manifest_bytes": (output / "manifest.json").stat().st_size,
            "index_bytes": (output / "index.sqlite3").stat().st_size,
            "index_chunks": index["chunks"],
            "pack_bytes": artifact_bytes
            + (output / "manifest.json").stat().st_size
            + (output / "index.sqlite3").stat().st_size,
            "network_fetches": fetch_stats["network"],
            "cache_hits": fetch_stats["cache"],
            "fetch_and_normalise_seconds": round(fetched_seconds, 1),
            "index_seconds": round(index_seconds, 1),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="build-gutenberg-content-pack",
        description="Fetch a titled set from Project Gutenberg and build a content pack.",
    )
    parser.add_argument(
        "--definition",
        default="content-packs/gutenberg-starter.json",
        help="pack definition naming the titles to fetch",
    )
    parser.add_argument(
        "--output-dir", required=True, help="where to write the pack; content is not committed"
    )
    parser.add_argument("--retrieved-at", help="override the fetch date, for a repeatable build")
    parser.add_argument(
        "--cache-dir",
        help="keep the fetched text here, so a rebuild needs no network",
    )
    parser.add_argument(
        "--mirror-root",
        help="read titles from a local Project Gutenberg rsync mirror instead of the website",
    )
    parser.add_argument(
        "--from-catalogue",
        help="select the titled set from a catalogue database instead of the definition",
    )
    parser.add_argument("--language", default="en", help="language to select, with --from-catalogue")
    parser.add_argument(
        "--limit", type=int, default=1000, help="how many titles to select, with --from-catalogue"
    )
    parser.add_argument("--offset", type=int, default=0, help="where to start, with --from-catalogue")
    parser.add_argument("--record", help="where to write the build record JSON")
    args = parser.parse_args(argv)

    titles = None
    if args.from_catalogue:
        titles = titles_from_catalogue(
            args.from_catalogue, args.language, args.limit, offset=args.offset
        )

    fetch = fetch_text
    if args.mirror_root:
        fetch = mirror_fetch(args.mirror_root)

    try:
        record = build_pack(
            args.definition,
            args.output_dir,
            retrieved_at=args.retrieved_at,
            fetch=fetch,
            cache_dir=None if args.mirror_root else args.cache_dir,
            titles=titles,
            # A mirror is a local disk. Spacing requests to it protects nothing, and the
            # spacing exists to be polite to a server rather than to be slow on principle.
            space_requests=not args.mirror_root,
            skip_failures=bool(args.mirror_root or args.from_catalogue),
        )
    except (PackBuildError, OSError, ValueError) as exc:
        print("pack build failed: {0}".format(exc), file=sys.stderr)
        return 1

    if args.record:
        write_json(record, Path(args.record))

    measurements = record["measurements"]
    if measurements.get("skipped"):
        print(
            "skipped {0} titles the guards refused; they are named in the build record".format(
                measurements["skipped"]
            ),
            file=sys.stderr,
        )
    print(
        "built {0} {1}: {2} titles, {3:.1f} MiB of text, {4:.1f} MiB index over {5} chunks".format(
            record["pack_id"],
            record["pack_version"],
            measurements["titles"],
            measurements["content_bytes"] / 1048576.0,
            measurements["index_bytes"] / 1048576.0,
            measurements["index_chunks"],
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
