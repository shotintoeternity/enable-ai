from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "target_benchmark_table", ROOT / "scripts/target_benchmark_table.py"
)
target_benchmark_table = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(target_benchmark_table)


def test_target_table_covers_the_wp2_hardware_rows():
    rows = target_benchmark_table.table_rows()

    assert [row["target"] for row in rows] == [
        "Tesla P40",
        "Instinct MI50",
        "RK3588",
        "Raspberry Pi 5",
        "CPU-only x86",
    ]
    assert [row["backend"] for row in rows] == ["cuda", "vulkan", "cpu", "cpu", "cpu"]
    assert [row["model"] for row in rows] == [
        "gemma-4-26b-a4b-it-q4_0",
        "qwen3-8b-q4_k_m",
        "qwen3-4b-q4_k_m",
        "qwen3-4b-q4_k_m",
        "qwen3-4b-q4_k_m",
    ]


def test_only_jsonl_benchmark_rows_count_as_measured():
    rows = target_benchmark_table.table_rows()
    by_target = {row["target"]: row for row in rows}

    assert by_target["Tesla P40"]["provenance"] == "constructed fixture"
    assert by_target["Tesla P40"]["quick_rate"] is None
    assert by_target["Instinct MI50"]["provenance"] == "constructed fixture"
    assert by_target["RK3588"]["retrieved_rate"] is None
    assert by_target["Raspberry Pi 5"]["thinking_wall"] is None

    x86 = by_target["CPU-only x86"]
    assert x86["provenance"] == "measured"
    assert x86["benchmark"] == "measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl"
    assert x86["quick_rate"] == pytest.approx(7.262773131582819)
    assert x86["retrieved_rate"] == pytest.approx(6.387460138256575)
    assert x86["thinking_wall"] == pytest.approx(156.23333025400007)


def test_markdown_table_labels_missing_measurements():
    markdown = target_benchmark_table.markdown_table(target_benchmark_table.table_rows())

    assert "| Tesla P40 |" in markdown
    assert "`missing` | constructed fixture" in markdown
    assert "not measured | not measured | not measured" in markdown
    assert "| CPU-only x86 |" in markdown
    assert "7.26 tok/s" in markdown


def test_markdown_document_includes_refresh_command():
    document = target_benchmark_table.markdown_document(target_benchmark_table.table_rows())

    assert document.startswith("# Target Benchmark Table")
    assert "python3 scripts/target_benchmark_table.py --document" in document
    assert "scripts/target_benchmark_capture_plan.py p40" in document
    assert "make target-benchmark-capture-status" in document
    assert "| Tesla P40 |" in document
