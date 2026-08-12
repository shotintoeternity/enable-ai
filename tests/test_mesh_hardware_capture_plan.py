from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "mesh_hardware_capture_plan", ROOT / "scripts/mesh_hardware_capture_plan.py"
)
mesh_hardware_capture_plan = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(mesh_hardware_capture_plan)


def test_lora_hardware_capture_plan_records_radio_evidence_paths():
    plan = mesh_hardware_capture_plan.capture_plan("lora-text")

    assert plan["schema"] == "enable-ai/mesh-hardware-capture-plan/1"
    assert plan["scenario"] == "lora-text"
    assert plan["run_id"] == "wp4-lora-real-radio"
    assert plan["sender"] == "hub-a"
    assert plan["receiver"] == "client-1"
    assert "measurements/wp4-lora-real-radio/radio/sender-out.jsonl" in plan["evidence"]
    assert "measurements/wp4-lora-real-radio/radio/receiver-in.jsonl" in plan["evidence"]
    assert any("lora-handoff" in command for command in plan["commands"])
    assert any("lora-receive" in command for command in plan["commands"])
    assert any("real radio adapter" in criterion for criterion in plan["success_criteria"])
    json.dumps(plan)


def test_data_sync_hardware_capture_plan_interrupts_then_resumes():
    plan = mesh_hardware_capture_plan.capture_plan(
        "data-sync",
        bundle_id="content-pack-demo",
        source="examples/content-packs/demo-public-domain/index.sqlite3",
    )

    assert plan["scenario"] == "data-sync"
    assert plan["bundle_id"] == "content-pack-demo"
    assert plan["run_id"] == "wp4-data-interrupted-link"
    assert any("--max-blocks 1" in command for command in plan["commands"])
    assert any("resumed-pull.json" in path for path in plan["evidence"])
    assert any("real data-tier link" in criterion for criterion in plan["success_criteria"])


def test_mesh_hardware_capture_plan_markdown_is_a_field_runbook():
    plan = mesh_hardware_capture_plan.capture_plan("data-sync")
    markdown = mesh_hardware_capture_plan.markdown(plan)

    assert "# WP4 data-sync Hardware Capture Plan" in markdown
    assert "Run these commands from the repository root during the field capture" in markdown
    assert "`measurements/wp4-data-interrupted-link/logs/first-interrupted-pull.json`" in markdown
    assert "Break the data-tier link now" in markdown
