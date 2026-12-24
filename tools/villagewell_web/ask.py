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
from urllib.parse import quote

from villagewell_content.answer import (
    NO_SOURCE_FOUND_MESSAGE,
    call_endpoint,
    direct_request_body,
    request_body,
    response_text,
    says_insufficient,
    stream_endpoint,
)
from villagewell_content.index import index_tokens, tokens
from villagewell_content.store import ContentIndex, ContentIndexError

from .words import DEFAULT_LANGUAGE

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

#: How many passages a reader searching for themselves is shown.
#:
#: `AnswerDesk.limit` is 3 because that is what fits in the prompt of a 4B model without
#: pushing the wait past the 25 seconds the two-answer design exists to keep off the critical
#: path. A reader is not a prompt: they are scanning for the one passage that is about their
#: problem, and a page that offers three of 49 million chunks reads as a broken search rather
#: than a selective one. Ten is what a phone screen can scroll without paging, and retrieval
#: costs the same either way -- the LIMIT is inside the FTS5 query, so the work is in walking
#: the posting list, not in the rows returned.
SEARCH_RESULTS = 10

#: Which of the two answers on the page a follow-up can continue. There are two answers to a
#: question here -- the model's and the library's -- and a follow-up to one is not a follow-up
#: to the other, so a thread has to name which it is on.
FOLLOWABLE = ("model", "books")

#: How much of a conversation is carried back into the model, oldest turns dropped first.
#:
#: This is a limit on the *wait*, not on the context window. `-c 4096` with 512 tokens of
#: generation would hold roughly 3,500 tokens of prompt, but every one of them is re-read on
#: every turn: measured on the build machine's four CPU cores a prompt is processed at
#: 26.7 tok/s, so 4,000 characters -- about a thousand tokens -- is already 37 seconds before
#: a follow-up's first word. Letting a thread grow to the context window would mean a reader's
#: sixth question took two minutes to start answering.
#:
#: The newest turn is always kept whole, even when it is over budget on its own. A follow-up
#: with the thing it is following removed from it is not a follow-up.
MAX_HISTORY_CHARS = 4000


def ask_url(question, after=None, on=None):
    """The address of one question, which is also the address of one turn in a conversation.

    A thread is a URL and nothing else. There is no session, no cookie and no state on the
    reader's side: the query string names the question and the turn it answers, so the
    scriptless four-second reload, a bookmark and the back button all land on the same record
    rather than asking the model again.
    """
    parts = ["q={0}".format(quote(question, safe=""))]
    if after and on in FOLLOWABLE:
        parts.append("after={0}".format(quote(after, safe="")))
        parts.append("on={0}".format(quote(on, safe="")))
    return "/ask?{0}".format("&".join(parts))


def trim_thread(thread, budget=MAX_HISTORY_CHARS):
    """The turns of a conversation that still fit, newest first, oldest dropped."""
    kept = []
    used = 0
    for turn in reversed(thread):
        cost = len(turn["question"]) + len(turn["answer"])
        if kept and used + cost > budget:
            break
        kept.append(turn)
        used += cost
    kept.reverse()
    return kept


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
            index = ContentIndex(path, pack_root=pack["root"])
        except ContentIndexError:
            # A refused index is a build problem, not a reader's problem. The library page
            # still lists the pack; it just cannot be searched.
            continue
        # **An index with nothing in it is not an index.** A music pack is a real pack with a
        # real manifest and no text in it at all, so a build that indexes every pack it is
        # given produces an empty one -- and an empty index is not harmless. It answers every
        # question with nothing, and `/search` then prints a second copy of *what the hub
        # searched for* under the name of a pack that could never have answered, because two
        # indexes with different term statistics are two plans. A reader made to read the
        # same sentence twice concludes the second one says something different.
        if _chunk_count(index) == 0:
            index.close()
            continue
        indexes.append(index)
    return indexes


def _chunk_count(index):
    try:
        return index.connection.execute("SELECT count(*) FROM chunk").fetchone()[0]
    except Exception:  # noqa: BLE001 - a shape this build does not know is not searchable
        return 0


def question_key(question, after=None, on=None, language=None):
    """What a question is filed under, derived from nothing but its own address.

    The turn it answers is part of the key, so the same words asked twice in two different
    conversations are two records rather than one, and the same words asked again in the same
    conversation -- which is what a reload is -- are the record that already exists.

    **The language is part of it too**, and it has to be. A record holds a written answer and
    is handed to everybody who asks those words; without the language in the key, whoever asked
    first decides what language every later reader is answered in, and a reader who picked
    Kiswahili gets somebody else's Spanish. That is the same trap the refusal sentence fell
    into -- anything a record carries is shared by readers who chose differently.
    """
    # English normalises to empty, so an English request and a bare `desk.ask()` share one
    # record and the keys of every English question are what they were before languages
    # existed. Only a reader who chose something else gets a record of their own.
    chosen = (language or "").strip().lower()
    parts = [
        question.strip().lower(),
        after or "",
        on or "",
        "" if chosen in ("", DEFAULT_LANGUAGE) else chosen,
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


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

    def look_up(self, words, limit=SEARCH_RESULTS):
        """The same retrieval, run for a reader instead of for a model.

        Three differences from `find`, and each of them is the row's reasoning rather than a
        preference. It returns **ten** passages and not three, because three is what fits in a
        4B model's prompt and a page that shows three results reads as broken. It returns the
        **plan** each index took, because the planner sets aside the ordinary words of a
        sentence and a reader who cannot see that cannot tell a bad match from a dropped word.
        And it never goes near `self.endpoint`: there is no model in this path at all, which is
        what makes it answer in milliseconds rather than in half a minute.

        Returns the merged hits and an account of what was searched for, which the page shows.
        """
        typed = tokens(words)
        searchable = index_tokens(words)
        account = {
            "typed": typed,
            # Words the tokeniser never puts to the index at all: `how`, `do`, `a`, and any
            # single letter. This drop happens before the planner sees the question, so it is
            # invisible in every plan, and it is the one a reader is most likely to be
            # surprised by -- they typed a sentence and only two words of it were searched.
            "everyday": [term for term in typed if term not in searchable],
            "packs": [],
        }
        hits = []
        for index in self.indexes:
            response = index.retrieval_response(words, limit=limit, with_plan=True)
            pack = response["pack"]
            account["packs"].append({"pack": pack, "plan": response["plan"]})
            for hit in response["hits"]:
                hit["pack"] = pack
                hits.append(hit)

        hits.sort(key=lambda hit: hit["score"], reverse=True)
        hits = hits[:limit]
        for rank, hit in enumerate(hits, start=1):
            hit["rank"] = rank
            hit["citation"]["id"] = "C{0}".format(rank)
        return hits, account

    # -- asking ----------------------------------------------------------------

    def thread_after(self, after, on):
        """The conversation a follow-up is joining, copied out of the turn it follows.

        The history is **materialised into the new record** rather than left as a pointer.
        Records are evicted oldest-first, and the oldest record in a long conversation is that
        conversation's own first turn, so a thread built out of pointers would come apart from
        the back while the reader was still in it. Copying costs a few kilobytes and means a
        turn holds everything needed to render and re-ask it.

        Returns the turns and whether something was asked for that is no longer here.
        """
        if not after or on not in FOLLOWABLE:
            return [], False
        parent = self.get(after)
        if parent is None:
            return [], True
        answer = parent.get("answer") if on == "model" else parent.get("library_answer")
        if not answer:
            return [], True
        thread = list(parent.get("thread") or [])
        thread.append(
            {
                "question": parent["question"],
                "answer": answer,
                "on": on,
                "url": parent.get("url"),
            }
        )
        return trim_thread(thread), False

    def ask(self, question, after=None, on=None, language=None):
        """Start answering, and return what is known right now. Never blocks on the model."""
        question = (question or "").strip()
        if not question:
            return None
        on = on if on in FOLLOWABLE else None
        after = (after or "").strip() if on else None

        key = question_key(question, after=after, on=on, language=language)
        with self._lock:
            record = self._records.get(key)
            if record is not None:
                return dict(record)

        thread, forgotten = self.thread_after(after, on)
        # A follow-up does not go near the books. Decided on 17 August 2026, at the owner's
        # direction, and it removes a guess rather than a feature: "what about for a child?"
        # has nothing of its own to search for, so the hub had been searching the conversation
        # on the reader's behalf -- inventing terms, never showing them, and charging a
        # forty-second grounded pass for the result. Searching the library is a thing a reader
        # should do deliberately and see the terms of. See docs/WEB_INTERFACE.md.
        retrieval_query = None if thread else question
        hits = self.find(retrieval_query) if retrieval_query else []
        record = {
            "key": key,
            "question": question,
            "url": ask_url(question, after=after, on=on),
            # The turns behind this one, oldest first. Empty for a first question. This is both
            # what the model is given and what the page shows, deliberately the same list: a
            # reader should be able to see the conversation the hub is actually working from.
            "thread": thread,
            "following": on if thread else None,
            "parent": after if thread else None,
            # A follow-up whose earlier turn has been forgotten. Answered as a new question,
            # and the page says so rather than quietly pretending it understood.
            "forgotten": forgotten,
            "retrieval_query": retrieval_query,
            "hits": hits,
            "answer": None,
            "partial": "",
            "first_token_seconds": None,
            "asked_at": time.time(),
            "wall_seconds": None,
            "model": self.model,
            "mode": self.mode,
            # What the model is asked to answer in. Carried on the record because the passes
            # run on a worker thread long after the request that chose it has gone.
            "language": language,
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

        The two are deliberately serialised rather than run together: four CPU cores are
        compute-bound on either of these prompts on its own, so overlapping them would not make
        either finish sooner, and it would put a second reader behind both.
        """
        record = self.get(key)
        if record is None:
            return
        self._direct_pass(key, record)

        record = self.get(key)
        if record is None or record.get("library_status") != "working":
            return
        self._library_pass(key, record)

    def _library_pass(self, key, record):
        """Ask the same question again, with the passages in front of the model.

        Not streamed. Nobody watches this one arrive -- it appears under the first answer when
        it is done -- so there is nothing to be gained by reading it a token at a time.
        """
        retrieval = {"query": record["retrieval_query"], "hits": record["hits"]}
        body = request_body(
            record["question"], retrieval, self.model, mode=self.mode,
            language=record.get("language"),
        )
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

    def _direct_pass(self, key, record):
        body = direct_request_body(
            record["question"],
            self.model,
            mode=self.mode,
            # The only prompt on this hub that carries a conversation. It is also the one whose
            # first word a reader is watching for, which is why the thread is trimmed.
            history=record["thread"],
            language=record.get("language"),
        )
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
