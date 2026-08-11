"""Build and search the smallest useful local content index.

The first retrieval slice is intentionally lexical and dependency-free. It proves the contract
that matters most: a hub can return local passages with citations a reader can open.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import CONTENT_INDEX_SCHEMA, RETRIEVAL_RESPONSE_SCHEMA

TOKEN = re.compile(r"[a-z0-9]+")
TEXT_MEDIA_TYPES = {"text/markdown", "text/plain"}
CHUNK_TOKEN_LIMIT = 120
CHUNK_TOKEN_OVERLAP = 30
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "does",
    "for",
    "from",
    "has",
    "have",
    "how",
    "if",
    "in",
    "is",
    "it",
    "many",
    "more",
    "not",
    "of",
    "on",
    "or",
    "should",
    "so",
    "that",
    "the",
    "there",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "whether",
    "which",
    "who",
    "why",
    "with",
}


class ContentPackError(ValueError):
    """A content pack is malformed or its manifest no longer matches its files."""


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(data, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tokens(text):
    return TOKEN.findall(text.lower())


def index_tokens(text):
    return [
        term
        for term in tokens(text)
        if term not in STOPWORDS and (len(term) > 1 or term.isdigit())
    ]


def _token_count(text):
    return len(tokens(text))


def _line_windows(section_lines, max_tokens, overlap_tokens):
    total = sum(_token_count(line) for _, line in section_lines)
    if total <= max_tokens:
        yield section_lines
        return

    line_counts = [_token_count(line) for _, line in section_lines]
    start = 0
    while start < len(section_lines):
        end = start
        window_tokens = 0
        while end < len(section_lines) and (
            window_tokens == 0 or window_tokens + line_counts[end] <= max_tokens
        ):
            window_tokens += line_counts[end]
            end += 1

        yield section_lines[start:end]

        if end >= len(section_lines):
            break

        overlap = 0
        next_start = end
        while next_start > start and overlap < overlap_tokens:
            next_start -= 1
            overlap += line_counts[next_start]

        start = end if next_start == start else next_start


def _trim_window(window):
    start = 0
    end = len(window)
    while start < end and not window[start][1].strip():
        start += 1
    while end > start and not window[end - 1][1].strip():
        end -= 1
    return window[start:end]


def _section_chunks(lines):
    starts = [i for i, line in enumerate(lines) if line.startswith("#")]
    if not starts:
        starts = [0]

    for pos, start in enumerate(starts):
        end = starts[pos + 1] - 1 if pos + 1 < len(starts) else len(lines) - 1
        while end > start and not lines[end].strip():
            end -= 1
        title = lines[start].lstrip("#").strip() or "Untitled"
        section_lines = [
            (line_number, lines[line_number - 1])
            for line_number in range(start + 1, end + 2)
        ]
        for window_number, window in enumerate(
            _line_windows(section_lines, CHUNK_TOKEN_LIMIT, CHUNK_TOKEN_OVERLAP), start=1
        ):
            trimmed = _trim_window(window)
            text = "\n".join(line.rstrip() for _, line in trimmed).strip()
            if text:
                yield title, window_number, trimmed[0][0], trimmed[-1][0], text


def _verify_artifact(path, artifact):
    expected_size = artifact["size_bytes"]
    actual_size = path.stat().st_size
    if actual_size != expected_size:
        raise ContentPackError(
            f"{artifact['path']} size mismatch: manifest has {expected_size}, file has {actual_size}"
        )

    expected_hash = artifact["sha256"]
    actual_hash = sha256(path)
    if actual_hash != expected_hash:
        raise ContentPackError(
            f"{artifact['path']} sha256 mismatch: manifest has {expected_hash}, file has {actual_hash}"
        )


def build_index(pack_root, manifest_path=None, built_at=None):
    pack_root = Path(pack_root)
    manifest_path = Path(manifest_path) if manifest_path else pack_root / "manifest.json"
    manifest = read_json(manifest_path)
    chunks = []

    for content in manifest["contents"]:
        for artifact_number, artifact in enumerate(content["artifacts"], start=1):
            if artifact["media_type"] not in TEXT_MEDIA_TYPES:
                continue
            path = pack_root / artifact["path"]
            _verify_artifact(path, artifact)
            lines = path.read_text(encoding="utf-8").splitlines()
            for chunk_number, (section, window_number, line_start, line_end, text) in enumerate(
                _section_chunks(lines), start=1
            ):
                term_counts = Counter(index_tokens(text))
                chunks.append(
                    {
                        "id": f"{content['id']}:{artifact_number}:{chunk_number}",
                        "content_id": content["id"],
                        "title": content["title"],
                        "section": section,
                        "kind": content["kind"],
                        "languages": content["languages"],
                        "artifact_path": artifact["path"],
                        "line_start": line_start,
                        "line_end": line_end,
                        "text": text,
                        "chunk": {
                            "number": chunk_number,
                            "section_window": window_number,
                            "max_tokens": CHUNK_TOKEN_LIMIT,
                            "overlap_tokens": CHUNK_TOKEN_OVERLAP,
                        },
                        "term_counts": dict(sorted(term_counts.items())),
                    }
                )

    try:
        manifest_ref = manifest_path.resolve().relative_to(pack_root.resolve()).as_posix()
    except ValueError:
        manifest_ref = str(manifest_path)

    return {
        "schema": CONTENT_INDEX_SCHEMA,
        "built_at": built_at or datetime.now(timezone.utc).isoformat(),
        "pack": manifest["pack"],
        "manifest": {
            "path": manifest_ref,
            "schema": manifest["schema"],
        },
        "chunks": chunks,
    }


def _idf(index, term):
    total = len(index["chunks"])
    containing = sum(1 for chunk in index["chunks"] if term in chunk["term_counts"])
    return math.log((1 + total) / (1 + containing)) + 1


def search(index, query, limit=3):
    query_terms = Counter(index_tokens(query))
    if not query_terms:
        return []

    # A term's inverse document frequency is a property of the index and the term, not of the
    # chunk being scored, so it is computed once per term rather than once per term per chunk.
    # Each one walks every chunk; doing that inside the loop below made the whole search
    # quadratic, which cost nothing on a two-file fixture and 67 seconds on the first real
    # content pack. The scores are identical either way.
    idf = {term: _idf(index, term) for term in query_terms}

    scored = []
    for chunk in index["chunks"]:
        counts = chunk["term_counts"]
        score = sum(
            query_count * counts.get(term, 0) * idf[term]
            for term, query_count in query_terms.items()
        )
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    return scored[:limit]


def retrieval_response(index, query, limit=3):
    hits = []
    for rank, (score, chunk) in enumerate(search(index, query, limit), start=1):
        citation_id = f"C{rank}"
        open_ref = f"{chunk['artifact_path']}#L{chunk['line_start']}-L{chunk['line_end']}"
        hits.append(
            {
                "rank": rank,
                "score": round(score, 6),
                "chunk_id": chunk["id"],
                "text": chunk["text"],
                "citation": {
                    "id": citation_id,
                    "title": chunk["title"],
                    "section": chunk["section"],
                    "path": chunk["artifact_path"],
                    "line_start": chunk["line_start"],
                    "line_end": chunk["line_end"],
                    "open": open_ref,
                },
            }
        )

    return {
        "schema": RETRIEVAL_RESPONSE_SCHEMA,
        "query": query,
        "pack": {
            "id": index["pack"]["id"],
            "version": index["pack"]["version"],
        },
        "hits": hits,
    }
