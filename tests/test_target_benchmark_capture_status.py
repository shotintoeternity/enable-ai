from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "target_benchmark_capture_status", ROOT / "scripts/target_benchmark_capture_status.py"
)
target_benchmark_capture_status = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(target_benchmark_capture_status)


def test_capture_status_reports_open_real_targets_and_measured_control():
    rows = target_benchmark_capture_status.capture_status_rows()
    by_id = {row["target_id"]: row for row in rows}

    assert by_id["p40"]["status"] == "open"
    assert by_id["p40"]["fixture"] == "constructed"
    assert by_id["p40"]["benchmark"] == "missing"
    assert "constructed fixture" in by_id["p40"]["reason"]
    assert "benchmark JSONL is missing" in by_id["p40"]["reason"]

    assert by_id["x86_cpu"]["status"] == "measured"
    assert by_id["x86_cpu"]["fixture"] == "captured"
    assert by_id["x86_cpu"]["rows"] == 5
    assert by_id["x86_cpu"]["next_action"] == "regenerate docs with make target-benchmark-doc"

    json.dumps(rows)


def test_incomplete_real_targets_excludes_the_x86_control():
    rows = target_benchmark_capture_status.capture_status_rows()

    assert target_benchmark_capture_status.incomplete_real_targets(rows) == [
        "p40",
        "mi50",
        "rk3588",
        "pi5",
    ]


def test_capture_status_markdown_names_next_capture_command():
    markdown = target_benchmark_capture_status.markdown_table(
        target_benchmark_capture_status.capture_status_rows()
    )

    assert "| Tesla P40 |" in markdown
    assert "`make target-benchmark-capture-plan TARGET=p40" in markdown
    assert "| CPU-only x86 |" in markdown
    assert "measured" in markdown
