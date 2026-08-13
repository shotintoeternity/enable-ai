"""Read a hub's library from disk for the reader-facing interface.

A hub's `/library` partition holds content-pack directories, each one shaped by
`docs/CONTENT_PACKS.md`: a manifest recording where every title came from and what it is
licensed under, and the artifacts themselves. This module turns that into the three things a
reader view needs -- what packs are here, what is in them, and the text of one title split
into blocks that keep the line numbers their citations are written against.
"""

from __future__ import annotations

import re
from pathlib import Path

READABLE_MEDIA_TYPES = ("text/markdown", "text/plain")

# A reader is told what language something is in, not what its ISO code is. The list covers
# the languages the manifests in this repository use plus the widely spoken ones a first
# deployment is likely to carry; anything else falls back to the code, which is still more
# useful than nothing.
LANGUAGE_NAMES = {
    "am": "Amharic",
    "ca": "Catalan",
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "eo": "Esperanto",
    "fi": "Finnish",
    "he": "Hebrew",
    "hu": "Hungarian",
    "is": "Icelandic",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "la": "Latin",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "ro": "Romanian",
    "sv": "Swedish",
    "tl": "Tagalog",
    "ar": "Arabic",
    "bn": "Bangla",
    "en": "English",
    "es": "Spanish",
    "fa": "Persian",
    "fr": "French",
    "ha": "Hausa",
    "hi": "Hindi",
    "id": "Indonesian",
    "my": "Burmese",
    "ne": "Nepali",
    "ps": "Pashto",
    "pt": "Portuguese",
    "ru": "Russian",
    "so": "Somali",
    "sw": "Swahili",
    "ti": "Tigrinya",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "zh": "Chinese",
}
LINE_SPAN = re.compile(r"^L?(\d+)(?:-L?(\d+))?$")
BULLET = re.compile(r"^\s*[-*]\s+(.*)$")


class LibraryError(Exception):
    """Raised when the library on disk is not shaped the way a reader view needs."""


def _read_manifest(path):
    import json

    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_packs(library_root):
    """Return every content pack under ``library_root``, ordered by name.

    A directory without a manifest is not a pack and is skipped rather than failing the
    whole page: a hub whose library is half-copied should still serve what arrived.
    """
    root = Path(library_root)
    if not root.is_dir():
        raise LibraryError(f"library root is not a directory: {root}")

    packs = []
    for child in sorted(root.iterdir()):
        manifest_path = child / "manifest.json"
        try:
            if not manifest_path.is_file():
                continue
        except OSError:
            # A directory this process may not look inside is not a pack. `/library` is a
            # mounted filesystem on a hub, so it always has a root-owned `lost+found` in it,
            # and stat-ing through that raises rather than returning False. Skipping is the
            # same answer as for a directory with no manifest.
            continue
        manifest = _read_manifest(manifest_path)
        pack = dict(manifest.get("pack") or {})
        pack["root"] = child
        pack["titles"] = list(manifest.get("contents") or [])
        packs.append(pack)

    packs.sort(key=lambda pack: (pack.get("name") or pack.get("id") or "").lower())
    return packs


def find_pack(packs, pack_id):
    for pack in packs:
        if pack.get("id") == pack_id:
            return pack
    return None


def find_title(pack, content_id):
    for title in pack.get("titles") or []:
        if title.get("id") == content_id:
            return title
    return None


def readable_artifact(title):
    """The first artifact this interface can render, or None.

    `docs/RETRIEVAL.md` indexes markdown and plain text only. A pack may carry more than
    that, and a title whose artifact this interface cannot open should say so rather than
    render nothing.
    """
    for artifact in title.get("artifacts") or []:
        if artifact.get("media_type") in READABLE_MEDIA_TYPES:
            return artifact
    return None


def read_lines(pack, artifact):
    path = Path(pack["root"]) / artifact["path"]
    resolved = path.resolve()
    pack_root = Path(pack["root"]).resolve()
    if pack_root != resolved and pack_root not in resolved.parents:
        raise LibraryError(f"artifact path escapes the pack: {artifact['path']}")
    if not resolved.is_file():
        raise LibraryError(f"artifact is missing from the pack: {artifact['path']}")
    return resolved.read_text(encoding="utf-8").splitlines()


def parse_line_span(fragment):
    """Turn the line half of a `citation.open` anchor into a 1-based inclusive span.

    `docs/RETRIEVAL.md` writes citations as `content/reader.md#L9-L13`. Everything after the
    hash is what arrives here, with or without a leading hash, and a single `L9` is a span of
    one line.
    """
    if not fragment:
        return None
    match = LINE_SPAN.match(fragment.lstrip("#").strip())
    if not match:
        return None
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else start
    if start < 1 or end < start:
        return None
    return start, end


def document_blocks(lines):
    """Split document lines into readable blocks that each keep their own line span.

    This is deliberately not a markdown implementation. It recognises headings, bullet lists
    and paragraphs, because those are what the demo and Gutenberg-shaped packs contain, and
    because a reader following a citation needs the passage to look like prose rather than
    like the file it lives in. Everything else survives as a paragraph.
    """
    blocks = []
    paragraph = []
    items = []
    paragraph_start = 0
    items_start = 0

    def flush():
        if paragraph:
            blocks.append(
                {
                    "kind": "paragraph",
                    "text": " ".join(paragraph),
                    "line_start": paragraph_start,
                    "line_end": paragraph_start + len(paragraph) - 1,
                }
            )
            del paragraph[:]
        if items:
            blocks.append(
                {
                    "kind": "list",
                    "items": list(items),
                    "line_start": items_start,
                    "line_end": items_start + len(items) - 1,
                }
            )
            del items[:]

    for number, raw in enumerate(lines, start=1):
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue

        if line.lstrip().startswith("#"):
            flush()
            stripped = line.lstrip()
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append(
                {
                    "kind": "heading",
                    "level": min(max(level, 1), 3),
                    "text": stripped.lstrip("#").strip() or "Untitled",
                    "line_start": number,
                    "line_end": number,
                }
            )
            continue

        bullet = BULLET.match(line)
        if bullet:
            if paragraph:
                flush()
            if not items:
                items_start = number
            items.append(bullet.group(1).strip())
            continue

        if items:
            flush()
        if not paragraph:
            paragraph_start = number
        paragraph.append(line.strip())

    flush()
    return blocks


def language_names(codes):
    return [LANGUAGE_NAMES.get(str(code).lower(), str(code)) for code in codes or []]


def pack_summary(packs):
    """Counts for the welcome page: how much is actually on this hub."""
    titles = sum(len(pack.get("titles") or []) for pack in packs)
    languages = set()
    for pack in packs:
        for language in pack.get("languages") or []:
            languages.add(language)
        for title in pack.get("titles") or []:
            for language in title.get("languages") or []:
                languages.add(language)
    # Sorted by the name a reader sees rather than by the code behind it, so the list does
    # not read "de, English, Spanish".
    return {
        "packs": len(packs),
        "titles": titles,
        "languages": sorted(language_names(sorted(languages))),
    }
