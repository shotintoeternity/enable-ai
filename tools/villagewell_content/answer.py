"""Build retrieval-grounded model requests and answer records."""

from __future__ import annotations

import json
import time
import urllib.request

from villagewell_runtime.admission import MODE_PROFILES, request_settings_for_mode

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


def request_body(query, retrieval, model, mode="quick", max_tokens=None, stream=False,
                 language=None):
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
                    "do not answer the question, reply with exactly {0} and nothing "
                    "else.{1}".format(INSUFFICIENT_SENTINEL, _in_language(language))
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
        "stream": bool(stream),
    }
    if "chat_template_kwargs" in settings:
        body["chat_template_kwargs"] = settings["chat_template_kwargs"]
    return body


#: The label over an answer no book on this hub backs up **used to live here**, as
#: `UNSOURCED_NOTICE = "From the model"`. It moved to `villagewell_web.words` on 19 August 2026,
#: with the rest of the interface's own sentences, for two reasons that are the same reason:
#: a reader sees it, and this module is not where the words a reader sees are kept -- so it
#: could not be translated while it was here, and it said *model* to somebody who has no
#: reason to know there is one. It is now `from_model`, in twelve languages.
#:
#: How a grounded pass reports that the library does not cover the question.
#:
#: **A token, not a sentence, and that is the whole point.** This used to be detected by
#: matching the English phrase the prompt asked for -- which worked exactly as long as every
#: answer was in English. Told to answer in Arabic, a model translates its refusal too, and
#: `we have nothing on this` comes back to the reader presented as an answer the books support.
#: A model asked for an exact token reproduces it whatever language the rest of the answer is
#: in, so the detector stops depending on the answer's language.
INSUFFICIENT_SENTINEL = "INSUFFICIENT_SOURCES"

#: The English phrase the prompt asked for before the sentinel existed. Still matched, because
#: a model that ignores the token and writes the sentence is reporting the same thing, and
#: because an index or a transcript built before this change still reads correctly.
INSUFFICIENT_PHRASE = "does not contain enough information"


#: Every language the interface offers, named for a prompt rather than for a reader. The page
#: never prints these -- it names a language in its own script, because somebody who cannot
#: read the interface cannot read `Arabic` written in English either -- but a model is not that
#: reader, and asking it in English for an answer in Bengali is what actually works.
LANGUAGE_NAMES = {
    "en": "English", "es": "Spanish", "fr": "French", "pt": "Portuguese", "ar": "Arabic",
    "hi": "Hindi", "bn": "Bengali", "zh": "Chinese", "ru": "Russian", "sw": "Swahili",
    "id": "Indonesian", "ur": "Urdu",
    # The 46 languages the hub offers with its words only (more_languages.CORE). Their
    # writing is unchecked and the page says so; answering in English helped nobody.
    # Added 23 December 2026, after a Vietnamese question got an English answer.
    "ja": "Japanese",
    "de": "German",
    "ko": "Korean",
    "vi": "Vietnamese",
    "tr": "Turkish",
    "it": "Italian",
    "fa": "Persian",
    "pl": "Polish",
    "uk": "Ukrainian",
    "ta": "Tamil",
    "te": "Telugu",
    "mr": "Marathi",
    "pa": "Punjabi",
    "gu": "Gujarati",
    "kn": "Kannada",
    "ml": "Malayalam",
    "ne": "Nepali",
    "si": "Sinhala",
    "my": "Burmese",
    "th": "Thai",
    "km": "Khmer",
    "ms": "Malay",
    "tl": "Tagalog",
    "jv": "Javanese",
    "ha": "Hausa",
    "yo": "Yoruba",
    "ig": "Igbo",
    "am": "Amharic",
    "so": "Somali",
    "zu": "Zulu",
    "xh": "Xhosa",
    "sn": "Shona",
    "ny": "Chichewa",
    "rw": "Kinyarwanda",
    "om": "Oromo",
    "mg": "Malagasy",
    "ht": "Haitian Creole",
    "he": "Hebrew",
    "el": "Greek",
    "ro": "Romanian",
    "nl": "Dutch",
    "az": "Azerbaijani",
    "uz": "Uzbek",
    "kk": "Kazakh",
    "ps": "Pashto",
    "ku": "Kurdish",
}


def _in_language(language):
    """The sentence that tells a model which language to answer in, or nothing at all.

    English gets nothing rather than an instruction. It is the default the prompts were written
    and measured in, and an unnecessary clause is prompt tokens a reader waits for.
    """
    name = LANGUAGE_NAMES.get((language or "").strip().lower())
    if not name or name == "English":
        return ""
    return (
        " Write your entire answer in {0}, whatever language the question or the sources are "
        "in.".format(name)
    )


def direct_request_body(query, model, mode="quick", max_tokens=None, stream=False, history=(),
                        language=None):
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
    which is why `villagewell_web.ask` trims a thread rather than resending all of it.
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
                    # The last three sentences are from the first iPhone try, 23 December
                    # 2026: asked about Howard Zinn it named him as the author of Silent
                    # Spring, and when the reader objected it defended the claim and told
                    # them to consult a professional.
                    "You are the assistant on an offline hub. Answer the question clearly and "
                    "practically, in a few short paragraphs. You have no sources in front of "
                    "you, so do not invent citations or quote books. Name a book, an author, "
                    "a date or a number only if you are sure of it; otherwise say you are not "
                    "sure. If the reader says you got something wrong, think again, and if "
                    "they are right, say plainly that you made a mistake and give the right "
                    "answer. Suggest professional help only for health, legal or safety "
                    "questions.{0}".format(_in_language(language))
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
    body = (text or "")
    return INSUFFICIENT_SENTINEL in body or INSUFFICIENT_PHRASE in body.lower()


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
