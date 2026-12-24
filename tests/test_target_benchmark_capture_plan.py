from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "target_benchmark_capture_plan", ROOT / "scripts/target_benchmark_capture_plan.py"
)
target_benchmark_capture_plan = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(target_benchmark_capture_plan)


def test_p40_capture_plan_uses_selector_defaults():
    plan = target_benchmark_capture_plan.capture_plan("p40", "models/Qwen3-8B-Q4_K_M.gguf")

    assert plan["schema"] == "enable-ai/target-benchmark-capture-plan/1"
    assert plan["target"] == "Tesla P40"
    assert plan["probe"] == "tests/fixtures/hub_b_p40.json"
    assert plan["benchmark"] == "measurements/p40/gemma-4-26b-a4b-it-q4_0-cuda.jsonl"
    assert plan["backend"] == "cuda"
    assert plan["model"] == "gemma-4-26b-a4b-it-q4_0"
    assert "-ngl 99" in plan["server_command"]
    assert any("validate_benchmark_capture.py" in command for command in plan["commands"])
    assert plan["commands"][-1] == (
        "python3 scripts/target_benchmark_table.py --write docs/TARGET_BENCHMARKS.md"
    )
    json.dumps(plan)


def test_cpu_capture_plan_does_not_request_gpu_layers():
    plan = target_benchmark_capture_plan.capture_plan("pi5", "models/Qwen3-4B-Q4_K_M.gguf")

    assert plan["backend"] == "cpu"
    assert "-ngl" not in plan["server_command"]
    assert plan["benchmark"] == "measurements/pi5/qwen3-4b-q4_k_m-cpu.jsonl"


def test_capture_plan_markdown_names_fixture_edit():
    plan = target_benchmark_capture_plan.capture_plan("rk3588", "models/Qwen3-4B-Q4_K_M.gguf")
    markdown = target_benchmark_capture_plan.markdown(plan)

    assert "# RK3588 Benchmark Capture Plan" in markdown
    assert "villagewell-detect --probe-only" in markdown
    assert "`constructed: false`" in markdown
