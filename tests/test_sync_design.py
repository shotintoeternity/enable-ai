from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / "docs/SYNC.md"
TASKS = ROOT / "TASKS.md"


def test_sync_design_records_store_and_forward_spool():
    sync = SYNC.read_text(encoding="utf-8")

    assert "Status as of 8 August 2026: sync design for WP4" in sync
    assert "LORA_TEXT.md" in sync
    assert "enable-ai/sync-bundle/1" in sync
    assert "/var/lib/enable-ai/sync/" in sync
    assert "catalog.json" in sync
    assert "partial bundles" in sync
    assert "worth\nforwarding" in sync
    assert "complete" in sync


def test_sync_design_resumes_missing_blocks_instead_of_restarting():
    sync = SYNC.read_text(encoding="utf-8")

    assert "Resume Rules" in sync
    assert "requests only missing or corrupt blocks" in sync
    assert "any later peer" in sync
    assert "advertising the same block\nhashes" in sync
    assert "manifest_sha256" in sync
    assert "Corrupt block" in sync


def test_sync_design_separates_lora_text_from_bulk_data():
    sync = SYNC.read_text(encoding="utf-8")

    assert "LoRa carries text envelopes, not library data" in sync
    assert "enable-ai/mesh-message/1" in sync
    assert "outbox/messages.jsonl" in sync
    assert "sent to mesh" in sync
    assert "802.11s/batman-adv" in sync


def test_wp4_sync_design_task_is_marked_done_with_artifact_link():
    tasks = TASKS.read_text(encoding="utf-8")

    assert "- [x] WP4: Store-and-forward sync design for intermittent links" in tasks
    assert "docs/SYNC.md" in tasks
