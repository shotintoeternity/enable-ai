from __future__ import annotations

import json
from pathlib import Path

from villagewell_mesh import MESH_MESSAGE_SCHEMA
from villagewell_mesh.lora import (
    MAX_BODY_BYTES,
    LoRaQueueError,
    enqueue_message,
    handoff_queued,
    queue_status,
    receive_radio_file,
)

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/LORA_TEXT.md"


def _jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def test_lora_message_stays_queued_until_radio_handoff(tmp_path):
    spool = tmp_path / "hub-a"

    record = enqueue_message(
        spool,
        "hub-a",
        "client-1",
        "Bring workbook 2 tomorrow",
        message_id="hub-a-000001",
        created_at="2026-08-08T00:00:00Z",
    )

    assert record["message"]["schema"] == MESH_MESSAGE_SCHEMA
    assert record["status"] == "queued"
    assert queue_status(spool, now="2026-08-08T00:01:00Z")["counts"]["queued"] == 1

    radio = tmp_path / "radio.jsonl"
    result = handoff_queued(
        spool, radio, now="2026-08-08T00:02:00Z", radio_id="meshtastic-usb-0"
    )

    assert result["handed_off"] == 1
    assert _jsonl(radio)[0]["message_id"] == "hub-a-000001"
    counts = queue_status(spool, now="2026-08-08T00:03:00Z")["counts"]
    assert counts["queued"] == 0
    assert counts["sent-to-mesh"] == 1


def test_lora_receive_deduplicates_message_ids(tmp_path):
    sender = tmp_path / "hub-a"
    receiver = tmp_path / "client-1"
    radio = tmp_path / "radio.jsonl"
    enqueue_message(
        sender,
        "hub-a",
        "client-1",
        "Clinic opens at 9",
        message_id="hub-a-000002",
        created_at="2026-08-08T00:00:00Z",
    )
    handoff_queued(sender, radio, now="2026-08-08T00:01:00Z")

    first = receive_radio_file(receiver, radio, received_at="2026-08-08T00:02:00Z")
    second = receive_radio_file(receiver, radio, received_at="2026-08-08T00:03:00Z")

    assert first["received"] == 1
    assert second["received"] == 0
    assert second["duplicates"] == 1
    assert queue_status(receiver)["counts"]["received"] == 1


def test_expired_messages_are_not_handed_to_radio(tmp_path):
    spool = tmp_path / "hub-a"
    radio = tmp_path / "radio.jsonl"
    enqueue_message(
        spool,
        "hub-a",
        "client-1",
        "This is stale",
        message_id="hub-a-000003",
        created_at="2026-08-08T00:00:00Z",
        ttl_seconds=60,
    )

    result = handoff_queued(spool, radio, now="2026-08-08T00:02:00Z")

    assert result["handed_off"] == 0
    assert result["expired"] == 1
    assert not radio.exists()
    assert queue_status(spool, now="2026-08-08T00:02:00Z")["counts"]["expired"] == 1


def test_lora_text_tier_rejects_bulk_payloads(tmp_path):
    body = "x" * (MAX_BODY_BYTES + 1)

    try:
        enqueue_message(
            tmp_path / "hub-a",
            "hub-a",
            "client-1",
            body,
            message_id="too-large",
            created_at="2026-08-08T00:00:00Z",
        )
    except LoRaQueueError as exc:
        assert "LoRa text limit" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("oversized LoRa body was accepted")


def test_wp4_lora_text_task_is_marked_done_with_artifacts():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "- [x] WP4: LoRa text-tier proof of concept" in tasks
    assert "docs/LORA_TEXT.md" in tasks
    assert "villagewell-mesh lora-enqueue" in doc
    assert "make lora-text-demo" in doc
