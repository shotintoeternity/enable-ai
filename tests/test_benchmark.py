from __future__ import annotations

import json

from villagewell_detect import benchmark
from villagewell_detect.probe import load
from villagewell_detect.select import select_backend

FIXTURES = "tests/fixtures"


def test_benchmark_cases_are_stable_and_cache_busted():
    cases = list(benchmark.benchmark_cases("qwen3-8b-q4_k_m"))

    assert [case["id"] for case in cases] == [
        "short_question_direct",
        "short_question_direct",
        "short_question_direct",
        "retrieved_context_direct",
        "short_question_thinking",
    ]
    assert cases[0]["thinking"] is False
    assert cases[-1]["thinking"] is True
    assert "[qwen3-8b-q4_k_m short_question_direct run 1]" in cases[0]["prompt"]


def test_direct_request_disables_thinking():
    case = next(benchmark.benchmark_cases("model"))
    body = benchmark.request_body(case)

    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_thinking_request_leaves_model_default_enabled():
    case = [case for case in benchmark.benchmark_cases("model") if case["thinking"]][0]
    body = benchmark.request_body(case)

    assert "chat_template_kwargs" not in body
    assert body["max_tokens"] == benchmark.THINKING_CAP


def test_benchmark_keeps_quick_and_thinking_paths():
    cases = list(benchmark.benchmark_cases("model"))

    assert any(not case["thinking"] for case in cases)
    assert any(case["thinking"] for case in cases)


def test_response_metrics_extracts_llama_server_timings():
    response = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"content": "answer", "reasoning_content": "scratchpad"},
            }
        ],
        "timings": {
            "prompt_n": 51,
            "prompt_per_second": 200.5,
            "predicted_n": 120,
            "predicted_per_second": 17.25,
        },
    }

    assert benchmark.response_metrics(response) == {
        "finish_reason": "stop",
        "content_chars": 6,
        "reasoning_chars": 10,
        "prompt_tokens": 51,
        "prompt_tokens_per_second": 200.5,
        "generated_tokens": 120,
        "generated_tokens_per_second": 17.25,
    }


def test_benchmark_plan_is_self_contained_and_json_serialisable():
    probe = load(f"{FIXTURES}/dev_mac_metal.json")
    selection = select_backend(probe)
    model = benchmark.model_artifact("qwen3-8b-q4_k_m")
    plan = benchmark.benchmark_plan(probe, selection, model)

    assert plan["schema"] == benchmark.BENCHMARK_PLAN_SCHEMA
    assert plan["model"] == {"label": "qwen3-8b-q4_k_m"}
    assert plan["selection"]["backend"] == "metal"
    assert plan["probe"]["schema"] == "enable-ai/probe/1"
    assert len(plan["cases"]) == 5
    json.dumps(plan)


def test_model_artifact_records_file_hash(tmp_path):
    model_file = tmp_path / "model.gguf"
    model_file.write_bytes(b"tiny fixture")

    artifact = benchmark.model_artifact("tiny", model_file)

    assert artifact == {
        "label": "tiny",
        "path": str(model_file),
        "file": "model.gguf",
        "size_bytes": 12,
        "sha256": "5504ac824b2eebbf04b576ac32572ed1053e5081a3f3899fd944bc84799dacba",
    }


def test_benchmark_row_is_self_contained(monkeypatch):
    probe = load(f"{FIXTURES}/dev_mac_metal.json")
    selection = select_backend(probe)
    case = next(benchmark.benchmark_cases("qwen3-8b-q4_k_m"))
    response = {
        "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
        "timings": {"prompt_n": 10, "predicted_n": 2, "predicted_per_second": 12.0},
    }
    monkeypatch.setattr(
        benchmark,
        "machine_state",
        lambda: {"os": "test", "load_1": 0, "power_source": "ac"},
    )

    row = benchmark.benchmark_row(
        {"label": "qwen3-8b-q4_k_m", "sha256": "abc"},
        "http://127.0.0.1:8081",
        "llama-server -m model.gguf --port 8081",
        probe,
        selection,
        case,
        response,
        0.5,
    )

    assert row["schema"] == benchmark.BENCHMARK_ROW_SCHEMA
    assert row["model"]["sha256"] == "abc"
    assert row["server"]["command_line"] == "llama-server -m model.gguf --port 8081"
    assert row["case"]["id"] == "short_question_direct"
    assert row["selection"]["backend"] == "metal"
    assert row["probe"]["host"]["model"] == "Mac16,12"
    assert row["metrics"]["generated_tokens_per_second"] == 12.0
    json.dumps(row)
