from __future__ import annotations

from pathlib import Path

from villagewell_detect.probe import load
from villagewell_detect.select import GIB, select_backend
from villagewell_runtime import REQUEST_ADMISSION_SCHEMA
from villagewell_runtime.admission import (
    MODE_PROFILES,
    admit_request,
    model_alias,
    request_settings_for_mode,
)

FIXTURES = Path(__file__).parent / "fixtures"


def selection(name):
    return select_backend(load(FIXTURES / f"{name}.json"))


def state_for(result, available_gib, queued_cost=0, seconds_per_cost_unit=6.0):
    pool = result["model_plan"]["budget_pool"]
    return {
        f"{pool}_available_bytes": int(available_gib * GIB),
        "queued_cost": queued_cost,
        "seconds_per_cost_unit": seconds_per_cost_unit,
    }


def test_quick_mode_is_admitted_with_thinking_disabled():
    result = selection("hub_a_pi5")

    decision = admit_request(result, "quick", state_for(result, available_gib=8))

    assert decision["schema"] == REQUEST_ADMISSION_SCHEMA
    assert decision["status"] == "admitted"
    assert decision["admitted_mode"] == "quick"
    assert decision["model_alias"] == "qwen3-4b-quick"
    assert decision["request_settings"]["max_tokens"] == 512
    assert decision["request_settings"]["chat_template_kwargs"] == {
        "enable_thinking": False
    }
    assert "available now" in decision["feedback"]


def test_think_mode_keeps_thinking_enabled():
    result = selection("hub_a_pi5")

    decision = admit_request(result, "think", state_for(result, available_gib=8))

    assert decision["status"] == "admitted"
    assert decision["admitted_mode"] == "think"
    assert decision["model_alias"] == "qwen3-4b-think"
    assert decision["request_settings"]["max_tokens"] == 1024
    assert "chat_template_kwargs" not in decision["request_settings"]


def test_deep_think_requires_idle_queue_headroom():
    result = selection("hub_b_p40")

    decision = admit_request(result, "deep-think", state_for(result, available_gib=24))

    assert decision["status"] == "admitted"
    assert decision["admitted_mode"] == "deep-think"
    assert decision["model_alias"] == "gemma-4-26b-a4b-it-q4_0-deep-think"
    assert decision["admission"]["extra_headroom_bytes"] == GIB


def test_deep_think_downgrades_to_think_under_queue_pressure():
    result = selection("hub_b_p40")

    decision = admit_request(result, "deep-think", state_for(result, 24, queued_cost=3))

    assert decision["status"] == "downgraded"
    assert decision["reason_code"] == "mode_downgrade"
    assert decision["admitted_mode"] == "think"
    assert decision["model_alias"] == "gemma-4-26b-a4b-it-q4_0-think"
    assert "admitted as Think" in decision["feedback"]


def test_admission_tries_next_smaller_model_before_rejecting():
    result = selection("hub_b_p40")

    decision = admit_request(result, "quick", state_for(result, available_gib=5))

    assert decision["status"] == "downgraded"
    assert decision["reason_code"] == "memory_downgrade"
    assert decision["model"] == "qwen3-4b-q4_k_m"
    assert decision["model_alias"] == "qwen3-4b-quick"
    assert decision["admission"]["pool"] == "vram"


def test_admission_rejects_before_the_smallest_model_would_swap():
    result = selection("hub_a_pi5")

    decision = admit_request(result, "quick", state_for(result, available_gib=1))

    assert decision["status"] == "rejected"
    assert decision["reason_code"] == "memory_reject"
    assert decision["model"] is None
    assert "short on memory" in decision["feedback"]


def test_queue_rejects_when_even_quick_would_wait_too_long():
    result = selection("hub_a_pi5")

    decision = admit_request(result, "think", state_for(result, 8, queued_cost=20))

    assert decision["status"] == "rejected"
    assert decision["reason_code"] == "queue_reject"
    assert "busy" in decision["feedback"]


def test_installed_models_limit_fallbacks():
    result = selection("hub_b_p40")

    decision = admit_request(
        result,
        "quick",
        state_for(result, available_gib=5),
        installed_models=["qwen3-8b-q4_k_m"],
    )

    assert decision["status"] == "rejected"
    assert decision["reason_code"] == "memory_reject"


def test_model_aliases_are_stable_public_names():
    assert model_alias("qwen3-1.7b-q4_k_m", "deep-think") == "qwen3-1.7b-deep-think"


def test_answer_mode_settings_come_from_admission_profiles():
    assert set(MODE_PROFILES) == {"quick", "think", "deep-think"}
    assert request_settings_for_mode("deep-think")["max_tokens"] == 2048
