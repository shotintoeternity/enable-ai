"""Build retrieval-grounded model requests and answer records."""

from __future__ import annotations

import json
import time
import urllib.request

from enable_ai_runtime.admission import MODE_PROFILES, request_settings_for_mode

from . import GROUNDED_ANSWER_SCHEMA
from .index import retrieval_response

NO_SOURCE_FOUND_MESSAGE = (
    "The local library does not contain enough information to answer that question."
)


def _context_block(retrieval):
    lines = []
    for hit in retrieval["hits"]:
        citation = hit["citation"]
        lines.append(
            f"[{citation['id']}] {citation['title']} - {citation['section']} "
            f"({citation['open']})\n{hit['text']}"
        )
    return "\n\n".join(lines)


def _earlier_questions_block(prior_questions):
    """What a follow-up carries into the grounded pass, and deliberately all it carries.

    A grounded answer's whole claim is that it was written from the passages underneath it. The
    model's own earlier answer was written from nothing, so putting it in this prompt would let
    an unsourced paragraph be laundered into a sourced one under a citation. **An unsourced
    answer never enters the prompt of the answer that claims to be sourced.**

    The earlier *questions* are a different thing: they are what the reader typed, and without
    them "what about for a child?" is not a question at all. They are also cheap -- a dozen
    tokens against the ~690 the passages cost -- which matters, because prompt processing is
    72% of this pass's wait. See docs/WEB_INTERFACE.md.
    """
    if not prior_questions:
        return ""
    asked = "\n".join(f"- {question}" for question in prior_questions)
    return (
        "Earlier questions in this conversation, for context only:\n"
        f"{asked}\n\n"
    )


def request_body(
    query, retrieval, model, mode="quick", max_tokens=None, stream=False, prior_questions=()
):
    if mode not in MODE_PROFILES:
        raise ValueError(f"unknown mode: {mode}")

    settings = request_settings_for_mode(mode)
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Answer using only the local sources provided by the hub. Cite every "
                    "factual claim with bracketed citation ids such as [C1]. If the sources "
                    "do not answer the question, say that the local library does not contain "
                    "enough information."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"{_earlier_questions_block(prior_questions)}"
                    f"Question:\n{query}\n\n"
                    f"Local sources:\n{_context_block(retrieval)}"
                ),
            },
        ],
        "max_tokens": max_tokens or settings["max_tokens"],
        "temperature": 0.2,
        "stream": bool(stream),
    }
    if "chat_template_kwargs" in settings:
        body["chat_template_kwargs"] = settings["chat_template_kwargs"]
    return body


#: What the hub says above an answer it wrote without a book behind it.
UNSOURCED_NOTICE = "Answered from the model, not from a book on this hub."

#: How a grounded pass reports that the library does not cover the question. The system prompt
#: above asks for this wording, so this is the phrase to look for rather than a guess.
INSUFFICIENT_PHRASE = "does not contain enough information"


def direct_request_body(query, model, mode="quick", max_tokens=None, stream=False, history=()):
    """A question asked of the model alone, with no passages in front of it.

    This exists because of a measurement rather than a preference. Putting three retrieved
    passages in the prompt costs ~690 tokens of prompt processing, which on the build machine's
    four CPU cores is **25.5 seconds before the first word appears** -- 72% of the whole wait.
    The same model asked the same question with no passages starts writing in about a second.

    So the hub answers twice: once from the model straight away, so a reader is not looking at
    a blank page for half a minute, and once from the library behind it, which is the answer
    that can be cited. `docs/WEB_INTERFACE.md` records why that order and not the other one.

    `history` is a conversation's earlier turns, oldest first, as `{"question", "answer"}`
    pairs. This is the one prompt on the hub that carries them, and every one of those
    characters is paid for again at 26.7 tokens a second before the next word appears --
    which is why `enable_ai_web.ask` trims a thread rather than resending all of it.
    """
    if mode not in MODE_PROFILES:
        raise ValueError(f"unknown mode: {mode}")

    settings = request_settings_for_mode(mode)
    turns = []
    for turn in history:
        turns.append({"role": "user", "content": turn["question"]})
        turns.append({"role": "assistant", "content": turn["answer"]})
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are the assistant on an offline hub. Answer the question clearly and "
                    "practically, in a few short paragraphs. You have no sources in front of "
                    "you, so do not invent citations or quote books. If the question needs "
                    "professional help, say so."
                ),
            },
            *turns,
            {"role": "user", "content": query},
        ],
        "max_tokens": max_tokens or settings["max_tokens"],
        "temperature": 0.3,
        "stream": bool(stream),
    }
    if "chat_template_kwargs" in settings:
        body["chat_template_kwargs"] = settings["chat_template_kwargs"]
    return body


def says_insufficient(text):
    """Whether a grounded answer is the model reporting that the library does not cover this.

    The judgement is the model's, made while reading the passages, because nothing cheaper
    works: measured over the whole archive, a good match and a bad one score the same. A
    snake-bite question pulls a Victorian novel at 23.48 and a splinting question pulls
    `Backwoods Surgery & Medicine` at 23.82, so a threshold on the retrieval score would keep
    the wrong one of that pair. See docs/RETRIEVAL.md.
    """
    return INSUFFICIENT_PHRASE in (text or "").lower()


def call_endpoint(base_url, body, timeout=600):
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.load(response)
    return payload, time.monotonic() - start


def stream_endpoint(base_url, body, timeout=600):
    """Yield the answer a piece at a time, as the model writes it.

    An OpenAI-compatible endpoint asked for `stream: true` replies in server-sent events: one
    `data: {json}` line per delta, and a final `data: [DONE]`. Reading them needs nothing but
    the standard library, which is the constraint that matters here -- the package this lives
    in declares no runtime dependencies and the hub image keeps that promise.

    `timeout` is charged per read rather than to the whole answer. A model that has gone quiet
    mid-sentence is the same failure as one that never started, and a reader waiting on a
    wedged endpoint should not wait longer just because it managed a few words first.
    """
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(dict(body, stream=True)).encode(),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                # Comments, keep-alives and the blank line between events. Nothing to do.
                continue
            data = line[len("data:") :].strip()
            if data == "[DONE]":
                return
            try:
                event = json.loads(data)
            except ValueError:
                # A half-written event is not worth failing an answer over; the next one will
                # either arrive or the read will time out.
                continue
            choice = (event.get("choices") or [{}])[0]
            piece = (choice.get("delta") or {}).get("content")
            if piece:
                yield piece


def response_text(response):
    choice = (response.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    return message.get("content") or ""


def grounded_answer(
    index,
    query,
    model,
    mode="quick",
    limit=3,
    endpoint=None,
    max_tokens=None,
):
    retrieval = retrieval_response(index, query, limit=limit)
    citations = [hit["citation"] for hit in retrieval["hits"]]
    if not citations:
        return {
            "schema": GROUNDED_ANSWER_SCHEMA,
            "query": query,
            "mode": mode,
            "model": model,
            "status": "no_source_found",
            "retrieval": retrieval,
            "citations": [],
            "request": None,
            "answer": NO_SOURCE_FOUND_MESSAGE,
            "model_response": None,
            "wall_seconds": None,
        }

    body = request_body(query, retrieval, model, mode=mode, max_tokens=max_tokens)
    result = {
        "schema": GROUNDED_ANSWER_SCHEMA,
        "query": query,
        "mode": mode,
        "model": model,
        "status": "ready",
        "retrieval": retrieval,
        "citations": citations,
        "request": body,
        "answer": None,
        "model_response": None,
        "wall_seconds": None,
    }
    if endpoint:
        response, wall_seconds = call_endpoint(endpoint, body)
        result["answer"] = response_text(response)
        result["model_response"] = response
        result["wall_seconds"] = wall_seconds
    return result
