"""A searchable directory of every work Project Gutenberg has, held on the hub.

A hub cannot carry seventy-nine thousand books. It can carry the knowledge that they exist,
which is 21 MB of catalogue rather than tens of gigabytes of text, and that turns out to be
most of what a reader standing in front of a small library actually wants: to find out whether
the thing they are looking for is here, and if it is not, what it is called and who wrote it so
somebody can bring it on the next stick.

So the directory holds every work, and the library holds the ones this deployment chose. The
reader view marks which is which rather than pretending the difference does not exist.
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
import threading
from pathlib import Path

CATALOGUE_SCHEMA = "enable-ai/content-catalogue/1"

# Gutenberg's catalogue has rows whose subject lists run to thousands of characters, and
# csv's default field limit is smaller than that.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

SCHEMA_SQL = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE work (
    id       INTEGER PRIMARY KEY,
    title    TEXT NOT NULL,
    author   TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    kind     TEXT NOT NULL DEFAULT '',
    issued   TEXT NOT NULL DEFAULT '',
    subjects TEXT NOT NULL DEFAULT '',
    shelves  TEXT NOT NULL DEFAULT ''
);

CREATE INDEX work_language ON work(language);

-- External content: the FTS index reads the columns from `work` rather than keeping its own
-- copy of them, so the titles and authors a reader is shown are stored exactly once.
CREATE VIRTUAL TABLE work_fts USING fts5(
    title, author, subjects,
    content='work', content_rowid='id'
);
"""

TOKEN = re.compile(r"[A-Za-z0-9]+")
# A Gutenberg id appears in a pack manifest as the address the text was fetched from.
GUTENBERG_ID = re.compile(r"/(?:cache/epub|ebooks|files)/(\d+)\b|/pg(\d+)\.txt")


class CatalogueError(Exception):
    """The catalogue cannot be opened, or is not the version this code understands."""


def gutenberg_id(url):
    """The ebook number a Gutenberg address refers to, if it refers to one."""
    match = GUTENBERG_ID.search(url or "")
    if not match:
        return None
    return int(match.group(1) or match.group(2))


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


def _author(value):
    """Gutenberg writes authors as `Montgomery, L. M., 1874-1942`, sometimes several.

    A reader wants the name the way it is spoken. The dates are dropped and the surname-first
    form is turned around, because this string is shown rather than sorted on.
    """
    names = []
    for raw in (value or "").split(";"):
        name = re.sub(r",?\s*\d{3,4}\??\s*-\s*\d{0,4}\??$", "", raw.strip()).strip(" ,")
        if not name:
            continue
        if "," in name:
            surname, _, rest = name.partition(",")
            name = "{0} {1}".format(rest.strip(), surname.strip()).strip()
        names.append(name)
    return "; ".join(names)


def build_catalogue(csv_path, output, source_url, retrieved_at):
    """Turn Gutenberg's published catalogue CSV into something a hub can search."""
    output = Path(output)
    if output.exists():
        output.unlink()
    output.parent.mkdir(parents=True, exist_ok=True)

    connection = _connect(output)
    connection.executescript(SCHEMA_SQL)

    rows = 0
    with open(csv_path, encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            try:
                work_id = int(record["Text#"])
            except (TypeError, ValueError):
                continue
            title = " ".join((record.get("Title") or "").split())
            if not title:
                continue
            connection.execute(
                "INSERT OR REPLACE INTO work"
                " (id, title, author, language, kind, issued, subjects, shelves)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    work_id,
                    title,
                    _author(record.get("Authors")),
                    (record.get("Language") or "").strip(),
                    (record.get("Type") or "").strip(),
                    (record.get("Issued") or "").strip(),
                    " ".join((record.get("Subjects") or "").split()),
                    " ".join((record.get("Bookshelves") or "").split()),
                ),
            )
            rows += 1

    # Build the full-text index in one pass at the end, which is much faster than maintaining
    # it row by row and is the documented way to populate an external-content table.
    connection.execute("INSERT INTO work_fts(work_fts) VALUES ('rebuild')")
    connection.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        [
            ("schema", CATALOGUE_SCHEMA),
            ("source_url", source_url),
            ("retrieved_at", retrieved_at),
            ("works", str(rows)),
        ],
    )
    connection.commit()
    connection.execute("VACUUM")
    connection.close()
    return {"schema": CATALOGUE_SCHEMA, "works": rows, "path": str(output)}


class Catalogue:
    """An open catalogue. Searched on disk; never loaded."""

    def __init__(self, path):
        self.path = Path(path)
        if not self.path.is_file():
            raise CatalogueError("no catalogue at {0}".format(self.path))
        self._connections = _ThreadConnections(self.path)
        try:
            rows = self.connection.execute("SELECT key, value FROM meta").fetchall()
        except sqlite3.DatabaseError as exc:
            raise CatalogueError("{0} is not a catalogue: {1}".format(self.path, exc))
        self.meta = {row["key"]: row["value"] for row in rows}
        if self.meta.get("schema") != CATALOGUE_SCHEMA:
            raise CatalogueError(
                "{0} is {1}, this build reads {2}".format(
                    self.path, self.meta.get("schema"), CATALOGUE_SCHEMA
                )
            )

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
    def works(self):
        return int(self.meta.get("works", 0))

    @property
    def retrieved_at(self):
        return self.meta.get("retrieved_at", "")

    @property
    def source_url(self):
        return self.meta.get("source_url", "")

    def get(self, work_id):
        return self.connection.execute(
            "SELECT * FROM work WHERE id = ?", (work_id,)
        ).fetchone()

    def search(self, query, limit=25, offset=0, language=None):
        """Search titles, authors and subjects. Returns (total, rows).

        The total is what lets the page say "1 to 25 of 431" rather than leaving a reader to
        guess whether there is more, which on a directory of this size is the difference
        between a search and a shrug.
        """
        terms = TOKEN.findall((query or "").lower())
        where = []
        params = []

        if terms:
            # Every term must appear somewhere in the row. Quoted so that a word which
            # happens to be an FTS5 operator -- "and", "not", "near" -- is read as a word.
            match = " ".join('"{0}"'.format(term) for term in terms)
            source = "work_fts JOIN work ON work.id = work_fts.rowid"
            where.append("work_fts MATCH ?")
            params.append(match)
            order = "bm25(work_fts), work.id"
        else:
            source = "work"
            order = "work.id"

        if language:
            where.append("work.language = ?")
            params.append(language)

        clause = (" WHERE " + " AND ".join(where)) if where else ""
        total = self.connection.execute(
            "SELECT COUNT(*) FROM {0}{1}".format(source, clause), params
        ).fetchone()[0]
        rows = self.connection.execute(
            "SELECT work.* FROM {0}{1} ORDER BY {2} LIMIT ? OFFSET ?".format(
                source, clause, order
            ),
            params + [limit, offset],
        ).fetchall()
        return total, rows

    def languages(self, minimum=200):
        return self.connection.execute(
            "SELECT language, COUNT(*) AS works FROM work GROUP BY language"
            " HAVING works >= ? ORDER BY works DESC",
            (minimum,),
        ).fetchall()


def held_ids(packs):
    """Which catalogue works this hub actually has the text of.

    A pack records where each title came from, so the ebook numbers fall out of the manifests
    rather than needing a second list that can disagree with them.
    """
    held = {}
    for pack in packs:
        for title in pack.get("titles") or []:
            upstream = title.get("upstream") or {}
            work_id = gutenberg_id(upstream.get("source_url")) or gutenberg_id(
                upstream.get("homepage")
            )
            if work_id is not None:
                held[work_id] = (pack.get("id"), title.get("id"))
    return held


def json_summary(catalogue):
    return json.dumps(
        {"works": catalogue.works, "retrieved_at": catalogue.retrieved_at}, sort_keys=True
    )
