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


def request_body(query, retrieval, model, mode="quick", max_tokens=None):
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
                    f"Question:\n{query}\n\n"
                    f"Local sources:\n{_context_block(retrieval)}"
                ),
            },
        ],
        "max_tokens": max_tokens or settings["max_tokens"],
        "temperature": 0.2,
        "stream": False,
    }
    if "chat_template_kwargs" in settings:
        body["chat_template_kwargs"] = settings["chat_template_kwargs"]
    return body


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
