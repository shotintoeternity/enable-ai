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

One thing is stored that the first two versions did not store, and the whole archive is why.
`term_stat` holds how many chunks each common term appears in. At 49 million chunks a query
cannot be planned without it: every candidate way of choosing which words to require needs to
know which of them are ordinary English and which of them are what the reader is asking about,
and FTS5 will not answer that without walking the posting list the planner is trying to avoid.
The reasoning and the measurements are in `docs/RETRIEVAL.md` and
`measurements/wp3-search-at-scale/`.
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

#: A term in fewer chunks than this share of the index is rare by any measure the planner
#: cares about, so `term_stat` does not carry a row for it and a term with no row is read as
#: "rarer than the floor". This is what keeps the table small: most of the distinct terms in
#: 60,000 books are names, numbers and scanning noise that appear a handful of times.
TERM_STAT_FLOOR_SHARE = 0.0001

#: A term in more than this share of the index's chunks is treated as one of the words the
#: reader used to build a sentence rather than one of the words they are asking about, and is
#: dropped from the query. The value sits in a gap that was measured rather than assumed: on
#: the whole Project Gutenberg archive the content words a reader would be annoyed to lose end
#: at `sea` (2.16%) and `girl` (2.14%), and the next words up are `long` (7.04%), `did` (8.61%)
#: and `made` (9.58%), which nobody is asking about. Nothing sits between them. Four values
#: were timed across nine reader questions: 2% and 5% cost the same 10 milliseconds a query
#: apart, and 5% keeps `sea` and `girl`; 10% keeps `long` and `made` too and costs 3.5 times as
#: much. See `measurements/wp3-search-at-scale/`.
COMMON_TERM_SHARE = 0.05

#: ...and never a term in fewer chunks than this, whatever share of the index that is. What
#: makes a word worth dropping is that its posting list is long enough to be expensive, which
#: is an absolute quantity. A share alone would read `fever` as a common word in a nine-chunk
#: fixture and drop the word the reader came for; on a pack this small no posting list costs
#: anything, so nothing is dropped.
COMMON_TERM_FLOOR_CHUNKS = 100000

#: Never drop the query entirely. A question made only of common words -- and a one-word query
#: for a common word -- keeps its rarest terms and pays for them. That cost is the honest limit
#: of this index and is recorded as such in docs/RETRIEVAL.md.
MIN_KEPT_TERMS = 2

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

-- How many chunks a term appears in, for terms common enough to be worth planning around.
-- Written once when the build finishes, from FTS5's own vocabulary; a term with no row here
-- appears in fewer chunks than TERM_STAT_FLOOR_SHARE of the index.
CREATE TABLE term_stat (
    term   TEXT PRIMARY KEY,
    chunks INTEGER NOT NULL
);

-- Contentless: FTS5 keeps the term index and stores none of the text it was given. The text
-- lives in the artifact, and `rowid` is the chunk it belongs to.
CREATE VIRTUAL TABLE chunk_fts USING fts5(terms, content='');
"""


class ContentIndexError(Exception):
    """The index cannot be opened or is not the version this code understands."""


def write_term_stats(connection, chunks, floor_share=TERM_STAT_FLOOR_SHARE):
    """Fill `term_stat` from FTS5's own vocabulary. Returns (floor, rows written).

    This is one pass over the term index, which on a whole-archive index is the expensive part
    of a build that is otherwise already done. It lives here rather than in the writer because
    an index built before `term_stat` existed is upgraded by running exactly this over it --
    see `scripts/backfill_index_term_stats.py`.
    """
    floor = max(1, int(chunks * floor_share))
    connection.execute("DELETE FROM term_stat")
    connection.execute(
        "CREATE VIRTUAL TABLE temp.chunk_vocab USING fts5vocab(main, chunk_fts, row)"
    )
    try:
        connection.execute(
            "INSERT INTO term_stat (term, chunks)"
            " SELECT term, doc FROM temp.chunk_vocab WHERE doc >= ?",
            (floor,),
        )
    finally:
        connection.execute("DROP TABLE temp.chunk_vocab")
    written = connection.execute("SELECT count(*) FROM term_stat").fetchone()[0]
    return floor, written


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
        # The chunks have to be in before the vocabulary can be read, so the term statistics
        # are the last thing the build does rather than something it accumulates as it goes.
        self.connection.commit()
        floor, common_terms = write_term_stats(self.connection, self._chunks)
        self.connection.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("documents", str(self._documents)),
                ("chunks", str(self._chunks)),
                ("term_stat_floor", str(floor)),
            ],
        )
        self.connection.commit()
        self.connection.close()
        return {
            "documents": self._documents,
            "chunks": self._chunks,
            "common_terms": common_terms,
            "term_stat_floor": floor,
        }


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
            found = self.meta.get("schema")
            message = "{0} is {1}, this build reads {2}".format(
                self.path, found, CONTENT_INDEX_SCHEMA
            )
            # Version 3 differs from version 2 by the term statistics the query planner needs,
            # and nothing else. Refusing without saying that sends somebody to a 117-minute
            # rebuild for something one pass over the finished index can add.
            if found == "enable-ai/content-index/2":
                message += (
                    "; version 3 adds the term statistics the query planner needs. Upgrade it"
                    " in place with: python3 scripts/backfill_index_term_stats.py {0}".format(
                        self.path
                    )
                )
            raise ContentIndexError(message)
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

    def term_chunks(self, terms):
        """How many chunks each term appears in. Absent means rarer than the stored floor."""
        if not terms:
            return {}
        placeholders = ",".join("?" * len(terms))
        rows = self.connection.execute(
            "SELECT term, chunks FROM term_stat WHERE term IN ({0})".format(placeholders),
            tuple(terms),
        ).fetchall()
        found = {row["term"]: row["chunks"] for row in rows}
        floor = int(self.meta.get("term_stat_floor", 1))
        # A term with no row is below the floor. Ordering only needs to know it is rarer than
        # anything the table holds, and the floor is exactly that bound.
        return dict((term, found.get(term, floor - 1)) for term in terms)

    def plan(self, query):
        """Decide which words to require, and in what order to give them up.

        Three facts about a 49-million-chunk index shape this, and all three are measured in
        `measurements/wp3-search-at-scale/`:

        - Requiring every word is 20 to 30 times cheaper than matching any of them, because
          FTS5 intersects posting lists but has no way to stop ranking a union early.
        - Matching any of them is unusable when one of them is ordinary English: `how do you
          treat a snake bite` took 21 seconds warm, and minutes with a cold cache.
        - Requiring every word answers only some questions. Two of six reader questions
          returned nothing at all -- but in 12 to 48 milliseconds, which is what makes giving
          up one word at a time affordable.

        So: drop the words the reader used to build a sentence, order what is left by how rare
        it is, and require all of it. If that finds too little, give up the commonest remaining
        word and ask again, down to the rarest word alone and finally to any of them.
        """
        terms = []
        for term in index_tokens(query):
            if term not in terms:
                terms.append(term)
        if not terms:
            return {"terms": [], "chunks": {}, "kept": [], "dropped": [], "rungs": []}

        counts = self.term_chunks(terms)
        # Rarest first: this is both the order they are given up in and the order that makes
        # the cheapest posting list drive the intersection.
        ranked = sorted(terms, key=lambda term: (counts[term], term))
        ceiling = max(COMMON_TERM_FLOOR_CHUNKS, self.chunk_count * COMMON_TERM_SHARE)
        kept = [term for term in ranked if counts[term] <= ceiling]
        if len(kept) < MIN_KEPT_TERMS:
            kept = ranked[:MIN_KEPT_TERMS]
        dropped = [term for term in ranked if term not in kept]

        rungs = [("AND", kept[:size]) for size in range(len(kept), 0, -1)]
        if len(kept) > 1:
            # The last resort is any of the words that survived planning -- never any of the
            # words the reader typed, which is what made the first query path unusable.
            rungs.append(("OR", kept))

        return {
            "terms": ranked,
            "chunks": counts,
            "kept": kept,
            "dropped": dropped,
            "rungs": [{"operator": operator, "terms": list(rung)} for operator, rung in rungs],
        }

    def _match(self, operator, terms, limit):
        # Terms are already reduced to [a-z0-9]+ by the tokeniser, so they carry no FTS5
        # operators and need no escaping. The LIMIT is inside the FTS5 query rather than
        # outside the joins, so a query that matches millions of chunks looks up the document
        # and the line span of the few it returns rather than of all of them.
        return self.connection.execute(
            """
            WITH hit AS (
                SELECT rowid AS id, rank AS rank
                FROM chunk_fts
                WHERE chunk_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            )
            SELECT c.id          AS id,
                   c.chunk_key   AS chunk_key,
                   c.section     AS section,
                   c.line_start  AS line_start,
                   c.line_end    AS line_end,
                   d.content_id  AS content_id,
                   d.title       AS title,
                   d.author      AS author,
                   d.artifact_path AS artifact_path,
                   hit.rank      AS rank
            FROM hit
            JOIN chunk c ON c.id = hit.id
            JOIN document d ON d.id = c.document_id
            ORDER BY hit.rank, c.id
            """,
            (" {0} ".format(operator).join(terms), limit),
        ).fetchall()

    def search_with_plan(self, query, limit=3):
        """`search`, and the plan it took to get there. The benchmark harness wants both."""
        plan = self.plan(query)
        rows = []
        for rung in plan["rungs"]:
            rung_rows = self._match(rung["operator"], rung["terms"], limit)
            rung["hits"] = len(rung_rows)
            # Each rung matches a superset of the one before it, so the first rung with enough
            # hits is the most selective answer there is and stopping loses nothing. When none
            # of them fills the limit, the last rung is the broadest and holds the rest.
            rows = rung_rows
            if len(rows) >= limit:
                plan["answered_by"] = rung
                break
        else:
            plan["answered_by"] = plan["rungs"][-1] if plan["rungs"] else None

        # bm25() is negative and better the lower it is. The response reports a positive
        # score so that "higher is better" stays true for anything reading it.
        return [(-row["rank"], row) for row in rows], plan

    def search(self, query, limit=3):
        return self.search_with_plan(query, limit=limit)[0]

    def retrieval_response(self, query, limit=3, with_plan=False):
        """The passages for a query, in the shape `docs/RETRIEVAL.md` records.

        `with_plan` adds the plan the search actually took -- which words were required, which
        were set aside as too common, and which rung answered. It is off by default because the
        response shape is a documented contract, and on for the search page, where the reader
        is the one who has to see that `how` and `do` were dropped before they can tell a bad
        match from a dropped word.
        """
        found, plan = self.search_with_plan(query, limit=limit)
        hits = []
        for rank, (score, row) in enumerate(found, start=1):
            open_ref = "{0}#L{1}-L{2}".format(
                row["artifact_path"], row["line_start"], row["line_end"]
            )
            citation = {
                "id": "C{0}".format(rank),
                # The manifest id of the work this passage is in. `path` says which file the
                # lines are in; this says which *title* that file belongs to, which is what an
                # interface needs to turn a citation into a link a reader can follow.
                "content_id": row["content_id"],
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
        response = {
            "schema": RETRIEVAL_RESPONSE_SCHEMA,
            "query": query,
            "pack": {"id": pack["id"], "version": pack["version"]},
            "hits": hits,
        }
        if with_plan:
            response["plan"] = plan
        return response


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
