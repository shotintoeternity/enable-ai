"""Filesystem-backed LoRa text queue proof of concept.

The real radio adapter is intentionally outside this module. The proof of concept writes
validated message envelopes to a JSONL handoff file, which makes queue and receipt behaviour
testable without a Meshtastic device attached.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import MESH_HANDOFF_SCHEMA, MESH_MESSAGE_SCHEMA, MESH_QUEUE_RECORD_SCHEMA

MAX_BODY_BYTES = 180
DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60
MESSAGE_KINDS = ("chat", "receipt", "beacon", "bundle-hint")


class LoRaQueueError(ValueError):
    """Raised when a LoRa queue operation would create an invalid local state."""


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_time(value):
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise LoRaQueueError(f"invalid timestamp: {value!r}")
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc).replace(microsecond=0)


def format_time(value):
    return parse_time(value).isoformat().replace("+00:00", "Z")


def ensure_spool(spool):
    root = Path(spool)
    for name in ("inbox", "outbox", "radio"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def outbox_path(spool):
    return Path(spool) / "outbox" / "messages.jsonl"


def inbox_path(spool):
    return Path(spool) / "inbox" / "messages.jsonl"


def _read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    records = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                records.append(json.loads(stripped))
            except json.JSONDecodeError as exc:
                raise LoRaQueueError(f"{path}:{line_number}: invalid JSONL record") from exc
    return records


def _write_jsonl(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")))
            handle.write("\n")
    temporary.replace(path)


def _append_jsonl(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")))
        handle.write("\n")


def _message_index(records):
    return {record["message"]["message_id"]: record for record in records}


def _body_size(body):
    return len(body.encode("utf-8"))


def validate_envelope(envelope):
    required = {
        "schema",
        "message_id",
        "from",
        "to",
        "created_at",
        "expires_at",
        "kind",
        "body",
    }
    missing = sorted(required - set(envelope))
    if missing:
        raise LoRaQueueError(f"missing envelope fields: {', '.join(missing)}")
    if envelope["schema"] != MESH_MESSAGE_SCHEMA:
        raise LoRaQueueError(f"unsupported message schema: {envelope['schema']}")
    if envelope["kind"] not in MESSAGE_KINDS:
        raise LoRaQueueError(f"unsupported LoRa message kind: {envelope['kind']}")
    for field in ("message_id", "from", "to"):
        if not isinstance(envelope[field], str) or not envelope[field].strip():
            raise LoRaQueueError(f"{field} must be a non-empty string")
    if not isinstance(envelope["body"], str) or not envelope["body"].strip():
        raise LoRaQueueError("body must be non-empty UTF-8 text")
    if _body_size(envelope["body"]) > MAX_BODY_BYTES:
        raise LoRaQueueError(
            f"body is {_body_size(envelope['body'])} bytes; LoRa text limit is {MAX_BODY_BYTES}"
        )
    created = parse_time(envelope["created_at"])
    expires = parse_time(envelope["expires_at"])
    if expires <= created:
        raise LoRaQueueError("expires_at must be after created_at")
    return dict(envelope)


def create_envelope(
    from_id,
    to_id,
    body,
    *,
    message_id=None,
    kind="chat",
    created_at=None,
    ttl_seconds=DEFAULT_TTL_SECONDS,
):
    created = parse_time(created_at) if created_at else utc_now()
    if ttl_seconds <= 0:
        raise LoRaQueueError("ttl_seconds must be positive")
    envelope = {
        "schema": MESH_MESSAGE_SCHEMA,
        "message_id": message_id or f"{from_id}-{created.strftime('%Y%m%d%H%M%S')}",
        "from": from_id,
        "to": to_id,
        "created_at": format_time(created),
        "expires_at": format_time(created + timedelta(seconds=ttl_seconds)),
        "kind": kind,
        "body": body,
    }
    return validate_envelope(envelope)


def enqueue_message(spool, from_id, to_id, body, **kwargs):
    root = ensure_spool(spool)
    envelope = create_envelope(from_id, to_id, body, **kwargs)
    records = _read_jsonl(outbox_path(root))
    if envelope["message_id"] in _message_index(records):
        raise LoRaQueueError(f"duplicate message_id: {envelope['message_id']}")
    record = {
        "schema": MESH_QUEUE_RECORD_SCHEMA,
        "status": "queued",
        "queued_at": envelope["created_at"],
        "sent_at": None,
        "acked_at": None,
        "expired_at": None,
        "handoffs": [],
        "message": envelope,
    }
    records.append(record)
    _write_jsonl(outbox_path(root), records)
    return record


def _is_expired(record, now):
    return parse_time(record["message"]["expires_at"]) <= now


def handoff_queued(spool, radio_out, *, now=None, radio_id="jsonl-radio"):
    root = ensure_spool(spool)
    now = parse_time(now) if now else utc_now()
    records = _read_jsonl(outbox_path(root))
    handed_off = []
    expired = []
    retained = []

    for record in records:
        if record["status"] == "acknowledged":
            retained.append(record)
            continue
        if _is_expired(record, now):
            record["status"] = "expired"
            record["expired_at"] = format_time(now)
            expired.append(record["message"]["message_id"])
            retained.append(record)
            continue
        if record["status"] == "queued":
            record["status"] = "sent-to-mesh"
            record["sent_at"] = format_time(now)
            record["handoffs"].append({"radio_id": radio_id, "sent_at": format_time(now)})
            handed_off.append(record["message"])
        retained.append(record)

    if handed_off:
        for envelope in handed_off:
            _append_jsonl(radio_out, envelope)
    _write_jsonl(outbox_path(root), retained)
    return {
        "schema": MESH_HANDOFF_SCHEMA,
        "radio_id": radio_id,
        "handed_off": len(handed_off),
        "expired": len(expired),
        "message_ids": [message["message_id"] for message in handed_off],
        "expired_message_ids": expired,
    }


def receive_radio_file(spool, radio_in, *, received_at=None):
    root = ensure_spool(spool)
    received_at = format_time(received_at or utc_now())
    records = _read_jsonl(inbox_path(root))
    seen = set(_message_index(records))
    received = []
    duplicates = 0
    for envelope in _read_jsonl(radio_in):
        envelope = validate_envelope(envelope)
        if envelope["message_id"] in seen:
            duplicates += 1
            continue
        seen.add(envelope["message_id"])
        record = {
            "schema": MESH_QUEUE_RECORD_SCHEMA,
            "status": "received",
            "received_at": received_at,
            "message": envelope,
        }
        records.append(record)
        received.append(envelope["message_id"])
    _write_jsonl(inbox_path(root), records)
    return {
        "schema": MESH_HANDOFF_SCHEMA,
        "received": len(received),
        "duplicates": duplicates,
        "message_ids": received,
    }


def acknowledge_message(spool, message_id, *, acked_at=None):
    root = ensure_spool(spool)
    acked_at = format_time(acked_at or utc_now())
    records = _read_jsonl(outbox_path(root))
    changed = False
    for record in records:
        if record["message"]["message_id"] == message_id:
            record["status"] = "acknowledged"
            record["acked_at"] = acked_at
            changed = True
            break
    if not changed:
        raise LoRaQueueError(f"unknown message_id: {message_id}")
    _write_jsonl(outbox_path(root), records)
    return {"schema": MESH_HANDOFF_SCHEMA, "acknowledged": message_id}


def queue_status(spool, *, now=None):
    root = ensure_spool(spool)
    now = parse_time(now) if now else utc_now()
    outbox = _read_jsonl(outbox_path(root))
    inbox = _read_jsonl(inbox_path(root))
    counts = {
        "queued": 0,
        "sent-to-mesh": 0,
        "acknowledged": 0,
        "expired": 0,
        "received": len(inbox),
    }
    for record in outbox:
        status = record["status"]
        if status != "expired" and _is_expired(record, now):
            status = "expired"
        counts[status] = counts.get(status, 0) + 1
    return {
        "schema": MESH_HANDOFF_SCHEMA,
        "outbox_path": str(outbox_path(root)),
        "inbox_path": str(inbox_path(root)),
        "counts": counts,
    }
