"""The on-disk content index a hub actually queries.

The first index was one JSON document holding every chunk, its term counts and its text. It
was honest about being the smallest thing that could work, and the first real content pack
showed what it cost: 40.4 MB for 7.3 MB of books, a quarter of which was a second copy of the
corpus, and every query loaded all of it into memory. On a Raspberry Pi that also has to hold
a model, a library of any size is not something you can load.

So the index is a SQLite database with an FTS5 full-text index over it, opened rather than
loaded. `sqlite3` is in the standard library and Debian builds it with FTS5, which is checked
in CI, so this costs the hub no runtime dependency.

Two things are deliberately not stored:

- **The text of a chunk.** It is already on disk in the artifact, at the line span the
  citation names. Reading it back at query time makes the citation and the passage the same
  fact rather than two copies that can disagree.
- **A row per term per chunk.** FTS5 keeps one posting list per term for the whole index,
  which is the same information without the repetition.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from . import CONTENT_INDEX_SCHEMA, RETRIEVAL_RESPONSE_SCHEMA
from .index import index_tokens

# How often the writer commits while building. Frequent enough that an interrupted build has
# not accumulated an enormous transaction, rare enough not to pay for a commit per chunk.
COMMIT_EVERY = 20000

SCHEMA_SQL = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE document (
    id            INTEGER PRIMARY KEY,
    content_id    TEXT NOT NULL,
    title         TEXT NOT NULL,
    author        TEXT,
    kind          TEXT,
    languages     TEXT NOT NULL,
    artifact_path TEXT NOT NULL
);

CREATE TABLE chunk (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES document(id),
    chunk_key   TEXT NOT NULL,
    section     TEXT NOT NULL,
    line_start  INTEGER NOT NULL,
    line_end    INTEGER NOT NULL
);

CREATE INDEX chunk_document ON chunk(document_id);

-- Contentless: FTS5 keeps the term index and stores none of the text it was given. The text
-- lives in the artifact, and `rowid` is the chunk it belongs to.
CREATE VIRTUAL TABLE chunk_fts USING fts5(terms, content='');
"""


class ContentIndexError(Exception):
    """The index cannot be opened or is not the version this code understands."""


def _connect(path):
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    return connection


class _ThreadConnections:
    """One SQLite connection per thread, opened read-only.

    The hub serves requests from a thread pool, and a SQLite connection may not be shared
    across threads: two readers hitting the catalogue at once made the second one raise and
    took the server's thread with it. Since the whole point of these databases is that they
    are opened rather than loaded, a connection per thread costs almost nothing.

    Read-only is the other half. Nothing a reader does may write to the library, and saying so
    to SQLite is cheaper than trusting every query.
    """

    def __init__(self, path):
        self._path = Path(path)
        self._local = threading.local()
        self._all = []

    def get(self):
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(
                "file:{0}?mode=ro".format(self._path.as_posix()), uri=True
            )
            connection.row_factory = sqlite3.Row
            self._local.connection = connection
            self._all.append(connection)
        return connection

    def close(self):
        for connection in self._all:
            try:
                connection.close()
            except sqlite3.Error:
                pass
        self._all = []
        self._local = threading.local()


class IndexWriter:
    """Builds an index. One pass, one transaction, no chunk held longer than it takes."""

    def __init__(self, path, pack, manifest_path, built_at):
        path = Path(path)
        if path.exists():
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = _connect(path)
        # An index is built from scratch or not at all: if the build fails the file is deleted
        # and started again, so a rollback journal protects nothing and costs a great deal.
        # Building 2,954 books produced an 0.85 GB index alongside a 0.75 GB journal, and then
        # asked VACUUM for a third full copy -- which filled the disk. Peak build space is now
        # the size of the index rather than three times it.
        self.connection.execute("PRAGMA journal_mode = OFF")
        self.connection.execute("PRAGMA synchronous = OFF")
        self.connection.executescript(SCHEMA_SQL)
        self.connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("schema", CONTENT_INDEX_SCHEMA),
                ("built_at", built_at),
                ("pack", json.dumps(pack, sort_keys=True)),
                ("manifest_path", manifest_path),
            ],
        )
        self._documents = 0
        self._chunks = 0
        self._since_commit = 0

    def add_document(self, content, artifact_path):
        self._documents += 1
        cursor = self.connection.execute(
            "INSERT INTO document (content_id, title, author, kind, languages, artifact_path)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                content["id"],
                content["title"],
                content.get("author"),
                content.get("kind"),
                json.dumps(content.get("languages") or []),
                artifact_path,
            ),
        )
        return cursor.lastrowid

    def add_chunk(self, document_id, chunk_key, section, line_start, line_end, text):
        cursor = self.connection.execute(
            "INSERT INTO chunk (document_id, chunk_key, section, line_start, line_end)"
            " VALUES (?, ?, ?, ?, ?)",
            (document_id, chunk_key, section, line_start, line_end),
        )
        # The same token filter the query side uses, so a word that cannot be searched for is
        # not indexed either. This is where the stopword rule in RETRIEVAL.md is enforced.
        self.connection.execute(
            "INSERT INTO chunk_fts (rowid, terms) VALUES (?, ?)",
            (cursor.lastrowid, " ".join(index_tokens(text))),
        )
        self._chunks += 1
        self._since_commit += 1
        if self._since_commit >= COMMIT_EVERY:
            self.connection.commit()
            self._since_commit = 0

    def close(self):
        self.connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [("documents", str(self._documents)), ("chunks", str(self._chunks))],
        )
        self.connection.commit()
        self.connection.close()
        return {"documents": self._documents, "chunks": self._chunks}


class ContentIndex:
    """An open index. Nothing here reads the corpus until a hit needs its text."""

    def __init__(self, path, pack_root=None):
        self.path = Path(path)
        if not self.path.is_file():
            raise ContentIndexError("no index at {0}".format(self.path))
        # The index normally sits inside the pack it indexes, so the pack root is where to
        # find the artifacts a citation points at. A caller that keeps the index somewhere
        # else -- a build directory, a read-only pack on removable media -- has to say where
        # the artifacts are, because the passages are read from them at query time.
        self.pack_root = Path(pack_root) if pack_root else self.path.parent
        self._connections = _ThreadConnections(self.path)
        try:
            rows = self.connection.execute("SELECT key, value FROM meta").fetchall()
        except sqlite3.DatabaseError as exc:
            raise ContentIndexError("{0} is not a content index: {1}".format(self.path, exc))
        self.meta = {row["key"]: row["value"] for row in rows}
        if self.meta.get("schema") != CONTENT_INDEX_SCHEMA:
            raise ContentIndexError(
                "{0} is {1}, this build reads {2}".format(
                    self.path, self.meta.get("schema"), CONTENT_INDEX_SCHEMA
                )
            )
        self._lines = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    @property
    def connection(self):
        return self._connections.get()

    def close(self):
        self._connections.close()

    @property
    def pack(self):
        return json.loads(self.meta["pack"])

    @property
    def built_at(self):
        return self.meta.get("built_at")

    @property
    def chunk_count(self):
        return int(self.meta.get("chunks", 0))

    def _artifact_lines(self, artifact_path):
        if artifact_path not in self._lines:
            path = self.pack_root / artifact_path
            self._lines[artifact_path] = path.read_text(encoding="utf-8").splitlines()
        return self._lines[artifact_path]

    def chunk_text(self, artifact_path, line_start, line_end):
        """The passage itself, read back from the lines the citation names.

        This is the same construction the builder chunked with, so the text a reader is shown
        and the span a citation points at cannot drift apart -- there is only one copy.
        """
        lines = self._artifact_lines(artifact_path)
        window = lines[line_start - 1 : line_end]
        return "\n".join(line.rstrip() for line in window).strip()

    def search(self, query, limit=3):
        terms = index_tokens(query)
        if not terms:
            return []

        # Terms are already reduced to [a-z0-9]+ by the tokeniser, so they carry no FTS5
        # operators and need no escaping. OR keeps the same any-term matching the first
        # index had; bm25 replaces the hand-rolled tf-idf with SQLite's own ranking.
        match = " OR ".join(terms)
        rows = self.connection.execute(
            """
            SELECT c.id          AS id,
                   c.chunk_key   AS chunk_key,
                   c.section     AS section,
                   c.line_start  AS line_start,
                   c.line_end    AS line_end,
                   d.content_id  AS content_id,
                   d.title       AS title,
                   d.author      AS author,
                   d.artifact_path AS artifact_path,
                   bm25(chunk_fts) AS rank
            FROM chunk_fts
            JOIN chunk c ON c.id = chunk_fts.rowid
            JOIN document d ON d.id = c.document_id
            WHERE chunk_fts MATCH ?
            ORDER BY rank, c.id
            LIMIT ?
            """,
            (match, limit),
        ).fetchall()
        # bm25() is negative and better the lower it is. The response reports a positive
        # score so that "higher is better" stays true for anything reading it.
        return [(-row["rank"], row) for row in rows]

    def retrieval_response(self, query, limit=3):
        hits = []
        for rank, (score, row) in enumerate(self.search(query, limit), start=1):
            open_ref = "{0}#L{1}-L{2}".format(
                row["artifact_path"], row["line_start"], row["line_end"]
            )
            citation = {
                "id": "C{0}".format(rank),
                "title": row["title"],
                "section": row["section"],
                "path": row["artifact_path"],
                "line_start": row["line_start"],
                "line_end": row["line_end"],
                "open": open_ref,
            }
            if row["author"]:
                citation["author"] = row["author"]
            hits.append(
                {
                    "rank": rank,
                    "score": round(score, 6),
                    "chunk_id": row["chunk_key"],
                    "text": self.chunk_text(
                        row["artifact_path"], row["line_start"], row["line_end"]
                    ),
                    "citation": citation,
                }
            )

        pack = self.pack
        return {
            "schema": RETRIEVAL_RESPONSE_SCHEMA,
            "query": query,
            "pack": {"id": pack["id"], "version": pack["version"]},
            "hits": hits,
        }


def open_index(index, pack_root=None):
    """Accept an open index or a path to one, so callers need not care which they hold."""
    if isinstance(index, ContentIndex):
        return index, False
    return ContentIndex(index, pack_root=pack_root), True


def retrieval_response(index, query, limit=3, pack_root=None):
    opened, should_close = open_index(index, pack_root=pack_root)
    try:
        return opened.retrieval_response(query, limit=limit)
    finally:
        if should_close:
            opened.close()
