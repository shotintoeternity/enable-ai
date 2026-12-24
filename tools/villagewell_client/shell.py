"""Filesystem-backed client shell for an OpenAI-compatible hub endpoint."""

from __future__ import annotations

import json
import re
import socket
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from villagewell_runtime.admission import MODE_PROFILES, request_settings_for_mode

from . import CLIENT_REQUEST_SCHEMA, CLIENT_SYNC_SCHEMA

REQUEST_STATUSES = ("queued", "sending", "answered", "failed")
REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ClientShellError(ValueError):
    """Raised when a client-shell operation would create invalid local state."""


class ClientEndpointError(OSError):
    """Raised when the hub endpoint cannot finish a request."""

    def __init__(self, message, *, partial_answer=""):
        super().__init__(message)
        self.partial_answer = partial_answer


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_time(value):
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ClientShellError(f"invalid timestamp: {value!r}")
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc).replace(microsecond=0)


def format_time(value):
    return parse_time(value).isoformat().replace("+00:00", "Z")


def ensure_spool(spool):
    root = Path(spool)
    for name in ("outbox", "answered"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def request_path(spool, request_id):
    _validate_request_id(request_id)
    return Path(spool) / "outbox" / f"{request_id}.json"


def answered_path(spool, request_id):
    _validate_request_id(request_id)
    return Path(spool) / "answered" / f"{request_id}.json"


def _validate_request_id(request_id):
    if not isinstance(request_id, str) or not REQUEST_ID.match(request_id):
        raise ClientShellError(f"invalid request_id: {request_id!r}")
    return request_id


def _write_json(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def _read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def _iter_records(spool):
    root = ensure_spool(spool)
    paths = sorted((root / "outbox").glob("*.json")) + sorted(
        (root / "answered").glob("*.json")
    )
    return [_read_json(path) for path in paths]


def _record_path_for_status(spool, record):
    if record["status"] == "answered":
        return answered_path(spool, record["request_id"])
    return request_path(spool, record["request_id"])


def _save_record(spool, record):
    root = ensure_spool(spool)
    destination = _record_path_for_status(root, record)
    _write_json(destination, record)
    if record["status"] == "answered":
        queued = request_path(root, record["request_id"])
        if queued.exists():
            queued.unlink()
    return record


def _response_text(response):
    choice = (response.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    return message.get("content") or ""


def build_chat_body(prompt, model, mode="quick", stream=True):
    if mode not in MODE_PROFILES:
        raise ClientShellError(f"unknown mode: {mode}")
    if not prompt or not prompt.strip():
        raise ClientShellError("prompt must be non-empty text")
    settings = request_settings_for_mode(mode)
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": settings["max_tokens"],
        "stream": bool(stream),
    }
    if "chat_template_kwargs" in settings:
        body["chat_template_kwargs"] = settings["chat_template_kwargs"]
    return body


def queue_prompt(
    spool,
    prompt,
    *,
    model="qwen3-4b-quick",
    mode="quick",
    request_id=None,
    conversation_id="default",
    created_at=None,
    stream=True,
):
    root = ensure_spool(spool)
    created = format_time(created_at or utc_now())
    request_id = request_id or f"req-{uuid.uuid4().hex}"
    path = request_path(root, request_id)
    if path.exists() or answered_path(root, request_id).exists():
        raise ClientShellError(f"duplicate request_id: {request_id}")
    record = {
        "schema": CLIENT_REQUEST_SCHEMA,
        "request_id": request_id,
        "conversation_id": conversation_id,
        "created_at": created,
        "updated_at": created,
        "status": "queued",
        "attempts": 0,
        "last_error": None,
        "partial_answer": "",
        "answer": None,
        "request": build_chat_body(prompt, model, mode=mode, stream=stream),
        "model_response": None,
        "wall_seconds": None,
    }
    return _save_record(root, record)


def _streaming_chat_response(response):
    answer = []
    chunk_count = 0
    finish_reason = None
    try:
        for raw_line in response:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line or line.startswith(":"):
                continue
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            chunk_count += 1
            choice = (chunk.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            if delta.get("content"):
                answer.append(delta["content"])
            if choice.get("finish_reason"):
                finish_reason = choice["finish_reason"]
    except (OSError, TimeoutError, json.JSONDecodeError) as exc:
        raise ClientEndpointError(str(exc), partial_answer="".join(answer)) from exc
    return {
        "choices": [{"message": {"content": "".join(answer)}, "finish_reason": finish_reason}],
        "streamed": True,
        "chunk_count": chunk_count,
    }


def call_chat_completion(base_url, body, timeout=120):
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if body.get("stream"):
                payload = _streaming_chat_response(response)
            else:
                payload = json.load(response)
    except ClientEndpointError:
        raise
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise ClientEndpointError(str(exc)) from exc
    return payload, time.monotonic() - start


def sync_once(spool, endpoint, *, now=None, timeout=120):
    root = ensure_spool(spool)
    synced = []
    failed = []
    skipped = []
    now = format_time(now or utc_now())
    for path in sorted((root / "outbox").glob("*.json")):
        record = _read_json(path)
        if record["status"] not in ("queued", "failed", "sending"):
            skipped.append(record["request_id"])
            continue
        record["status"] = "sending"
        record["attempts"] += 1
        record["updated_at"] = now
        _save_record(root, record)
        try:
            response, wall_seconds = call_chat_completion(endpoint, record["request"], timeout=timeout)
        except ClientEndpointError as exc:
            record["status"] = "failed"
            record["last_error"] = str(exc)
            record["partial_answer"] = exc.partial_answer
            record["updated_at"] = now
            _save_record(root, record)
            failed.append(record["request_id"])
            continue
        record["status"] = "answered"
        record["last_error"] = None
        record["partial_answer"] = ""
        record["answer"] = _response_text(response)
        record["model_response"] = response
        record["wall_seconds"] = wall_seconds
        record["updated_at"] = now
        _save_record(root, record)
        synced.append(record["request_id"])
    return {
        "schema": CLIENT_SYNC_SCHEMA,
        "endpoint": endpoint,
        "synced": len(synced),
        "failed": len(failed),
        "skipped": len(skipped),
        "synced_request_ids": synced,
        "failed_request_ids": failed,
        "skipped_request_ids": skipped,
        "counts": client_status(root)["counts"],
    }


def client_status(spool):
    records = _iter_records(spool)
    counts = {status: 0 for status in REQUEST_STATUSES}
    for record in records:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    return {
        "schema": CLIENT_SYNC_SCHEMA,
        "spool": str(ensure_spool(spool)),
        "counts": counts,
        "requests": [
            {
                "request_id": record["request_id"],
                "conversation_id": record["conversation_id"],
                "status": record["status"],
                "attempts": record["attempts"],
                "updated_at": record["updated_at"],
                "has_partial_answer": bool(record.get("partial_answer")),
            }
            for record in records
        ],
    }


def load_record(spool, request_id):
    root = ensure_spool(spool)
    for path in (request_path(root, request_id), answered_path(root, request_id)):
        if path.exists():
            return _read_json(path)
    raise ClientShellError(f"unknown request_id: {request_id}")


def render_record(record):
    text = record.get("answer") or record.get("partial_answer") or ""
    if not text:
        text = f"{record['status']}: {record.get('last_error') or 'waiting for hub'}"
    return text
