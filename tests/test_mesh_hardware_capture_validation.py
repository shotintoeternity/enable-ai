from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from villagewell_mesh.lora import enqueue_message, handoff_queued, queue_status, receive_radio_file
from villagewell_mesh.sync import create_bundle, pull_bundle, rebuild_catalog


ROOT = Path(__file__).resolve().parents[1]

PLAN_SPEC = importlib.util.spec_from_file_location(
    "mesh_hardware_capture_plan", ROOT / "scripts/mesh_hardware_capture_plan.py"
)
mesh_hardware_capture_plan = importlib.util.module_from_spec(PLAN_SPEC)
assert PLAN_SPEC.loader is not None
PLAN_SPEC.loader.exec_module(mesh_hardware_capture_plan)

VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "validate_mesh_hardware_capture", ROOT / "scripts/validate_mesh_hardware_capture.py"
)
validate_mesh_hardware_capture = importlib.util.module_from_spec(VALIDATOR_SPEC)
assert VALIDATOR_SPEC.loader is not None
VALIDATOR_SPEC.loader.exec_module(validate_mesh_hardware_capture)


def _write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_plan(tmp_path, plan):
    plan_path = tmp_path / "plan.json"
    _write_json(plan_path, plan)
    return plan_path


def _lora_fixture(tmp_path):
    plan = mesh_hardware_capture_plan.capture_plan(
        "lora-text",
        output_root=tmp_path,
        run_id="wp4-lora-real-radio",
        message_id="field-message-001",
        created_at="2026-08-09T00:00:00Z",
    )
    root = Path(plan["evidence_root"])
    sender_spool = root / plan["sender"]
    receiver_spool = root / plan["receiver"]
    logs = root / "logs"
    radio = root / "radio"
    radio.mkdir(parents=True)

    enqueue_message(
        sender_spool,
        plan["sender"],
        plan["receiver"],
        "Enable AI LoRa field smoke test",
        message_id=plan["message_id"],
        created_at="2026-08-09T00:00:00Z",
    )
    _write_json(
        logs / "sender-before-handoff.json",
        queue_status(sender_spool, now="2026-08-09T00:00:00Z"),
    )
    _write_json(
        logs / "sender-handoff.json",
        handoff_queued(
            sender_spool,
            radio / "sender-out.jsonl",
            now="2026-08-09T00:01:00Z",
            radio_id="meshtastic-radio-a",
        ),
    )
    (radio / "receiver-in.jsonl").write_text(
        (radio / "sender-out.jsonl").read_text(encoding="utf-8"), encoding="utf-8"
    )
    _write_json(
        logs / "receiver-receive.json",
        receive_radio_file(
            receiver_spool,
            radio / "receiver-in.jsonl",
            received_at="2026-08-09T00:02:00Z",
        ),
    )
    _write_json(logs / "receiver-after-receive.json", queue_status(receiver_spool))
    return _write_plan(tmp_path, plan)


def _data_sync_fixture(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("alpha beta gamma delta epsilon zeta eta theta", encoding="utf-8")
    plan = mesh_hardware_capture_plan.capture_plan(
        "data-sync",
        output_root=tmp_path,
        run_id="wp4-data-interrupted-link",
        bundle_id="content-pack-field-smoke",
        source=source,
        block_size=8,
        created_at="2026-08-09T00:00:00Z",
    )
    root = Path(plan["evidence_root"])
    sender_spool = root / plan["sender"]
    receiver_spool = root / plan["receiver"]
    logs = root / "logs"
    logs.mkdir(parents=True)

    create_bundle(
        sender_spool,
        source,
        bundle_id=plan["bundle_id"],
        kind="content-pack",
        version="2026.08.09",
        block_size=8,
        created_at="2026-08-09T00:00:00Z",
    )
    _write_json(
        logs / "first-interrupted-pull.json",
        pull_bundle(
            receiver_spool,
            sender_spool,
            plan["bundle_id"],
            max_blocks=1,
            now="2026-08-09T00:01:00Z",
        ),
    )
    _write_json(
        logs / "resumed-pull.json",
        pull_bundle(
            receiver_spool,
            sender_spool,
            plan["bundle_id"],
            now="2026-08-09T00:02:00Z",
        ),
    )
    _write_json(logs / "receiver-catalog.json", rebuild_catalog(receiver_spool))
    return _write_plan(tmp_path, plan)


def test_lora_hardware_capture_evidence_validates(tmp_path):
    plan_path = _lora_fixture(tmp_path)

    result = validate_mesh_hardware_capture.validate_capture(plan_path)

    assert result["schema"] == "enable-ai/mesh-hardware-capture-validation/1"
    assert result["scenario"] == "lora-text"
    assert result["message_id"] == "field-message-001"
    assert result["radio_id"] == "meshtastic-radio-a"
    assert result["evidence_files"] == 8


def test_lora_capture_rejects_local_jsonl_radio_id(tmp_path):
    plan_path = _lora_fixture(tmp_path)
    root = tmp_path / "wp4-lora-real-radio"
    handoff = json.loads((root / "logs/sender-handoff.json").read_text(encoding="utf-8"))
    handoff["radio_id"] = "jsonl-radio"
    _write_json(root / "logs/sender-handoff.json", handoff)

    with pytest.raises(validate_mesh_hardware_capture.MeshCaptureError, match="real radio"):
        validate_mesh_hardware_capture.validate_capture(plan_path)


def test_data_sync_hardware_capture_evidence_validates(tmp_path):
    plan_path = _data_sync_fixture(tmp_path)

    result = validate_mesh_hardware_capture.validate_capture(plan_path)

    assert result["scenario"] == "data-sync"
    assert result["bundle_id"] == "content-pack-field-smoke"
    assert result["first_status"] == "partial"
    assert result["first_copied_blocks"] == 1
    assert result["resumed_requested_blocks"] > 0


def test_data_sync_capture_rejects_run_without_interruption(tmp_path):
    plan_path = _data_sync_fixture(tmp_path)
    root = tmp_path / "wp4-data-interrupted-link"
    resumed = json.loads((root / "logs/resumed-pull.json").read_text(encoding="utf-8"))
    _write_json(root / "logs/first-interrupted-pull.json", resumed)

    with pytest.raises(validate_mesh_hardware_capture.MeshCaptureError, match="before completion"):
        validate_mesh_hardware_capture.validate_capture(plan_path)


def test_mesh_hardware_capture_validation_task_is_marked_done():
    tasks = (ROOT / "TASKS.md").read_text(encoding="utf-8")
    sync = (ROOT / "docs/SYNC.md").read_text(encoding="utf-8")

    assert "- [x] WP4: Field capture evidence validator" in tasks
    assert "make mesh-hardware-capture-validate" in sync
