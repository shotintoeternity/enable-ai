"""The answering half of the interface: an answer now, and the library's answer behind it.

A question is asked of the model twice, and the order is a measurement rather than a taste.

Putting three retrieved passages in front of a 4B model costs ~690 tokens of prompt, which on
the build machine's four CPU cores is **25.5 seconds before the first word** -- 72% of the
whole wait, with nothing on screen for any of it. The same model, same machine, same question
with no passages starts writing in about **one second**. Finding the passages, meanwhile, costs
**46 milliseconds** over the whole archive: retrieval is not the slow part and has not been for
a while.

So the hub answers straight away from what the model knows, and says plainly that is what it
did. The grounded pass runs behind it and appears underneath when it lands, because that is the
answer a reader can check -- and on the questions the library really covers, it is the better
one.

What this deliberately does not do is decide up front whether the library covers a question.
Nothing cheap can: across the archive a good match and a bad one score the same, so the only
judge is the model reading the passages, and that judgement costs the 25 seconds this design
exists to keep off the critical path. `docs/WEB_INTERFACE.md` records the reversal and why.
"""

from __future__ import annotations

import hashlib
import threading
import time

from enable_ai_content.answer import (
    NO_SOURCE_FOUND_MESSAGE,
    call_endpoint,
    direct_request_body,
    request_body,
    response_text,
    says_insufficient,
    stream_endpoint,
)
from enable_ai_content.store import ContentIndex, ContentIndexError

#: What an index is called inside a pack directory, per docs/RETRIEVAL.md.
INDEX_FILENAME = "index.sqlite3"

#: How many asked questions to keep. Each holds a few passages and a paragraph, so this is
#: kilobytes; it exists so that a hub left running for a month does not accumulate every
#: question anybody ever asked.
MAX_REMEMBERED = 64

#: Long enough for a slow model on a slow machine, short enough that a wedged endpoint does
#: not hold a thread forever. The 61 s measured on four CPU cores is the number this has to
#: clear with room to spare.
ANSWER_TIMEOUT_SECONDS = 300


def open_indexes(packs):
    """Open the index inside each pack that has one.

    A pack without an index is not an error: a hub can carry a collection that has been copied
    but not yet indexed, and the rest of the library should still answer.
    """
    indexes = []
    for pack in packs:
        path = pack["root"] / INDEX_FILENAME
        if not path.is_file():
            continue
        try:
            indexes.append(ContentIndex(path, pack_root=pack["root"]))
        except ContentIndexError:
            # A refused index is a build problem, not a reader's problem. The library page
            # still lists the pack; it just cannot be searched.
            continue
    return indexes


def question_key(question):
    return hashlib.sha256(question.strip().lower().encode("utf-8")).hexdigest()[:16]


class AnswerDesk:
    """Holds the open indexes, and whatever has been asked recently.

    One of these is built per interface. It owns the model endpoint because the pages must be
    able to say, truthfully, that no model is attached -- which is the normal state of a hub
    whose accelerator has not arrived yet, and is not an error.
    """

    def __init__(self, indexes, endpoint=None, model="qwen3-4b-q4_k_m", mode="quick", limit=3):
        self.indexes = list(indexes)
        self.endpoint = endpoint
        self.model = model
        self.mode = mode
        self.limit = limit
        self._records = {}
        self._lock = threading.Lock()

    @property
    def searchable(self):
        return bool(self.indexes)

    def close(self):
        for index in self.indexes:
            index.close()

    # -- retrieval -------------------------------------------------------------

    def find(self, question):
        """The passages, from every pack that has an index, best first.

        `docs/RETRIEVAL.md` keeps one index per pack, so several packs are searched one at a
        time and merged on score. The citation ids are assigned after the merge, because each
        index numbers its own hits from C1 and a reader must not see two of them.
        """
        hits = []
        for index in self.indexes:
            response = index.retrieval_response(question, limit=self.limit)
            pack = response["pack"]
            for hit in response["hits"]:
                hit["pack"] = pack
                hits.append(hit)

        hits.sort(key=lambda hit: hit["score"], reverse=True)
        hits = hits[: self.limit]
        for rank, hit in enumerate(hits, start=1):
            hit["rank"] = rank
            hit["citation"]["id"] = "C{0}".format(rank)
        return hits

    # -- asking ----------------------------------------------------------------

    def ask(self, question):
        """Start answering, and return what is known right now. Never blocks on the model."""
        question = (question or "").strip()
        if not question:
            return None

        key = question_key(question)
        with self._lock:
            record = self._records.get(key)
            if record is not None:
                return dict(record)

        hits = self.find(question)
        record = {
            "key": key,
            "question": question,
            "hits": hits,
            "answer": None,
            "partial": "",
            "first_token_seconds": None,
            "asked_at": time.time(),
            "wall_seconds": None,
            "model": self.model,
            "mode": self.mode,
            # The second pass, over the passages. "skipped" when there is nothing to read.
            "library_status": "working" if (hits and self.endpoint) else "skipped",
            "library_answer": None,
            "library_seconds": None,
        }

        if not self.endpoint:
            # No model attached: the passages are the whole of what the hub can offer, and if
            # there are none of those either then it has nothing at all.
            record["status"] = "no_model" if hits else "no_source"
            record["answer"] = None if hits else NO_SOURCE_FOUND_MESSAGE
        else:
            record["status"] = "working"

        with self._lock:
            self._records[key] = record
            self._forget_oldest()

        if record["status"] == "working":
            thread = threading.Thread(target=self._work, args=(key,), daemon=True)
            thread.start()

        return dict(record)

    def get(self, key):
        with self._lock:
            record = self._records.get(key)
            return dict(record) if record else None

    def _forget_oldest(self):
        while len(self._records) > MAX_REMEMBERED:
            oldest = min(self._records, key=lambda k: self._records[k]["asked_at"])
            del self._records[oldest]

    def _keep(self, key, **fields):
        """Write to the record the desk is holding, if it is still holding it.

        A long answer can outlive its own record: `_forget_oldest` drops the oldest question
        once sixty-four have been asked, and on a busy hub that can happen while the model is
        still writing this one. Returns False when the record has gone, which is the signal to
        stop -- nobody is waiting for it any more.
        """
        with self._lock:
            stored = self._records.get(key)
            if stored is None:
                return False
            stored.update(fields)
            return True

    def _work(self, key):
        """Answer twice, in the order a reader can use.

        First from the model alone, which starts writing in about a second. Then from the
        passages, which takes half a minute and is the answer that can be cited.

        The two are deliberately serialised rather than run together: `llama-server` on a hub
        is given one slot, so overlapping them would not make either finish sooner, and it
        would put a second reader behind both.
        """
        record = self.get(key)
        if record is None:
            return
        self._direct_pass(key, record["question"])

        record = self.get(key)
        if record is None or record.get("library_status") != "working":
            return
        self._library_pass(key, record)

    def _library_pass(self, key, record):
        """Ask the same question again, with the passages in front of the model.

        Not streamed. Nobody watches this one arrive -- it appears under the first answer when
        it is done -- so there is nothing to be gained by reading it a token at a time.
        """
        retrieval = {"query": record["question"], "hits": record["hits"]}
        body = request_body(record["question"], retrieval, self.model, mode=self.mode)
        started = time.monotonic()
        try:
            payload, _ = call_endpoint(self.endpoint, body, timeout=ANSWER_TIMEOUT_SECONDS)
            text = response_text(payload).strip()
        except Exception as exc:  # noqa: BLE001 -- a reader can act on none of these
            self._keep(
                key,
                library_status="failed",
                library_error="{0}: {1}".format(type(exc).__name__, exc),
            )
            return

        seconds = time.monotonic() - started
        if not text:
            self._keep(key, library_status="failed", library_seconds=seconds)
        elif says_insufficient(text):
            # The model has read the passages and said they do not answer the question. That
            # judgement is the only one available: the retrieval score cannot make it, because
            # a good match and a bad one score the same across this archive.
            self._keep(key, library_status="uncovered", library_seconds=seconds)
        else:
            self._keep(
                key, library_status="ready", library_answer=text, library_seconds=seconds
            )

    def _direct_pass(self, key, question):
        body = direct_request_body(question, self.model, mode=self.mode)
        started = time.monotonic()
        pieces = []
        try:
            for piece in stream_endpoint(
                self.endpoint, body, timeout=ANSWER_TIMEOUT_SECONDS
            ):
                if not pieces:
                    # The first word is the interesting timing on this hardware, and it is the
                    # number this pass exists to protect: with the passages in the prompt it was
                    # 25.5 s, without them it is about one.
                    if not self._keep(key, first_token_seconds=time.monotonic() - started):
                        return
                pieces.append(piece)
                # Partial text is written back as it arrives rather than at the end, which is
                # the whole point: a reader refreshing mid-answer, or a phone that dropped and
                # came back, gets what has been written so far instead of nothing.
                if not self._keep(key, partial="".join(pieces)):
                    return
            answer = "".join(pieces).strip()
            wall_seconds = time.monotonic() - started
            status = "ready" if answer else "failed"
        except Exception as exc:  # noqa: BLE001 -- any failure here is the same to a reader
            # The model is a convenience over the library, so a model that cannot be reached
            # downgrades the page rather than breaking it. The reason is kept for the log
            # rather than shown to a reader, who cannot act on it.
            #
            # Whatever arrived before the failure is kept and shown: half an answer a reader
            # can judge beats a blank space, as long as the page says it is half an answer.
            answer = "".join(pieces).strip() or None
            wall_seconds = time.monotonic() - started if answer else None
            status = "interrupted" if answer else "failed"
            self._keep(key, error="{0}: {1}".format(type(exc).__name__, exc))

        self._keep(key, answer=answer, wall_seconds=wall_seconds, status=status)
