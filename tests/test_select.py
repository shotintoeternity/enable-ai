"""What each supported machine selects, and why.

These tests are the evidence for WP2's central claim before the hardware exists to confirm it:
that backend selection is a real decision procedure with defensible answers, not a wrapper
that hopes CUDA is installed.

They assert on *reasoning* as well as outcome. A test that only checked the backend string
would pass for a selector that guessed correctly by accident, and the failure mode this
project actually has to avoid is a hub in the field making a choice nobody can explain.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from villagewell_detect.probe import load
from villagewell_detect.select import (
    CANDIDATES,
    MODEL_TIERS,
    ROCM_SHIPPED_TARGETS,
    select_backend,
)

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return load(FIXTURES / f"{name}.json")


def selection(name, **kwargs):
    return select_backend(fixture(name), **kwargs)


def reason_for(result, backend):
    return next(c for c in result["considered"] if c["backend"] == backend)


# --- the matrix -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("hub_b_p40", "cuda"),
        ("hub_b_mi50_stock_rocm", "vulkan"),
        ("hub_b_mi50_custom_rocm", "rocm"),
        ("hub_a_rk3588", "cpu"),
        ("hub_a_pi5", "cpu"),
        ("client_laptop_cpu", "cpu"),
        ("legacy_laptop_no_avx2", "cpu"),
        ("dev_mac_metal", "metal"),
    ],
)
def test_selects_expected_backend(name, expected):
    assert selection(name)["backend"] == expected


def test_every_fixture_is_labelled_as_constructed():
    """No fixture may quietly claim to be a measurement.

    The repository's argument rests on the difference between a design target and a number
    somebody recorded. A fixture that lost its provenance block would be an assumption wearing
    a measurement's clothes, and this is the cheapest possible guard against that.
    """
    for path in FIXTURES.glob("*.json"):
        data = json.loads(path.read_text())
        block = data.get("_fixture")
        assert block, f"{path.name} has no _fixture provenance block"
        assert "constructed" in block, f"{path.name} does not say whether it was constructed"
        assert block.get("built_from"), f"{path.name} does not say what it was built from"
        if block["constructed"]:
            assert block.get("captured_on_real_hardware") is False
        else:
            # The other direction matters just as much. A fixture claiming to be a capture has
            # to say when, so the claim can be checked against a machine that existed on a date.
            assert block.get("captured_on_real_hardware") is True
            assert block.get("captured"), f"{path.name} claims a capture but gives no date"


# --- the AMD case, which is the whole argument for having this logic at all -----------------


def test_mi50_rejects_rocm_when_amd_did_not_build_for_it():
    result = selection("hub_b_mi50_stock_rocm")
    rocm = reason_for(result, "rocm")

    assert rocm["eligible"] is False
    assert "gfx906" in rocm["reason"]
    assert "6.4" in rocm["reason"] or "5.7" in rocm["reason"]
    assert result["backend"] == "vulkan"


def test_mi50_uses_rocm_when_the_runtime_was_built_for_it():
    """Same card, same driver stack, opposite answer. The rule is conditional, not a blanket."""
    result = selection("hub_b_mi50_custom_rocm")

    assert result["backend"] == "rocm"
    assert reason_for(result, "rocm")["eligible"] is True
    assert "not in AMD's shipped set" in reason_for(result, "rocm")["reason"]


def test_gfx906_is_not_in_the_shipped_target_set():
    assert "gfx906" not in ROCM_SHIPPED_TARGETS


# --- the NPU case, which is where the project has to be honest ------------------------------


def test_rk3588_reports_its_npu_as_present_and_unused():
    result = selection("hub_a_rk3588")
    codes = [w["code"] for w in result["warnings"]]

    assert "npu_present_unused" in codes
    warning = next(w for w in result["warnings"] if w["code"] == "npu_present_unused")
    assert "no upstream backend" in warning["detail"]
    assert result["backend"] == "cpu"


def test_mali_vulkan_is_offered_but_not_chosen():
    """Panfrost enumerates, so Vulkan is *eligible*. We have never measured it, so it does not win."""
    result = selection("hub_a_rk3588")
    vulkan = reason_for(result, "vulkan")

    assert vulkan["eligible"] is True
    assert vulkan["eligible_but_unvalidated"] is True
    assert result["backend"] == "cpu"


def test_mali_vulkan_can_be_forced_and_the_override_is_recorded():
    result = selection("hub_a_rk3588", force="vulkan")

    assert result["backend"] == "vulkan"
    assert result["forced"] is True
    assert any(w["code"] == "forced_backend" for w in result["warnings"])


# --- CUDA -----------------------------------------------------------------------------------


def test_p40_is_flagged_as_pre_volta():
    result = selection("hub_b_p40")

    assert result["backend"] == "cuda"
    assert "tensor cores" in reason_for(result, "cuda")["reason"]


def test_cuda_is_rejected_without_the_driver_library():
    probe = fixture("hub_b_p40")
    probe["libraries"]["libcuda"] = False
    result = select_backend(probe)

    assert result["backend"] == "vulkan"
    assert "no CUDA driver library" in reason_for(result, "cuda")["reason"]


def test_cuda_is_rejected_below_the_minimum_compute_capability():
    probe = fixture("hub_b_p40")
    probe["accelerators"][0]["cuda_compute_capability"] = "3.5"
    probe["accelerators"][0]["name"] = "Tesla K40"
    result = select_backend(probe)

    assert result["backend"] == "vulkan"
    assert "compute capability" in reason_for(result, "cuda")["reason"]


def test_the_largest_card_wins_when_several_are_present():
    probe = fixture("hub_b_p40")
    probe["accelerators"].append(
        {
            "vendor": "nvidia",
            "index": 1,
            "name": "GeForce GTX 1060",
            "vram_bytes": 6 * 1024**3,
            "cuda_compute_capability": "6.1",
            "driver": "535.183.01",
            "vulkan": True,
        }
    )
    result = select_backend(probe)

    assert result["device"] == "Tesla P40"
    assert result["device_index"] == 0


# --- model sizing ---------------------------------------------------------------------------


def test_p40_takes_the_largest_tier_fully_offloaded():
    plan = selection("hub_b_p40")["model_plan"]

    assert plan["params"] == "26B-A4B"
    assert plan["fits"] == "fully"
    assert plan["budget_pool"] == "vram"
    assert plan["runtime_required_bytes"] == plan["admission"]["min_available_bytes"]


def test_cpu_inference_is_capped_below_what_memory_alone_would_allow():
    """A 16 GB RK3588 has room for 8B and no hope of running it at a usable speed."""
    plan = selection("hub_a_rk3588")["model_plan"]

    assert plan["params"] == "4B"
    assert "bandwidth-bound" in plan["capped"]


def test_the_cap_does_not_apply_to_gpu_backends():
    plan = selection("hub_b_p40")["model_plan"]

    assert plan["params"] == "26B-A4B"
    assert "capped" not in plan


def test_pi5_takes_the_4b_tier_from_system_ram():
    """HARDWARE.md's Hub A design target is a 4B model at Q4. The sizing has to agree with it."""
    plan = selection("hub_a_pi5")["model_plan"]

    assert plan["params"] == "4B"
    assert plan["fits"] == "fully"
    assert plan["budget_pool"] == "system_ram"


def test_a_4gb_donated_laptop_still_gets_the_smallest_tier():
    """The reason the 1.7B tier exists. An earlier flat KV reserve priced it off this machine."""
    plan = selection("legacy_laptop_no_avx2")["model_plan"]

    assert plan["params"] == "1.7B"
    assert plan["fits"] == "fully"


def test_a_machine_too_small_for_anything_is_told_so():
    probe = fixture("legacy_laptop_no_avx2")
    probe["memory"]["total_bytes"] = 2 * 1024**3
    plan = select_backend(probe)["model_plan"]

    assert plan["fits"] == "no"
    assert "under-specified" in plan["warning"]
    assert "reject hub inference" in plan["admission"]["policy"]


def test_model_plan_records_runtime_admission_policy():
    plan = selection("hub_a_pi5")["model_plan"]

    assert plan["runtime_required_bytes"] > plan["reserved_bytes"]
    assert plan["admission"]["min_available_bytes"] == plan["runtime_required_bytes"]
    assert "next smaller installed model tier" in plan["admission"]["policy"]


def test_model_tiers_are_ordered_largest_first():
    """_plan_model walks the list and takes the first that fits, so order is load-bearing."""
    sizes = [tier["weights_bytes"] for tier in MODEL_TIERS]
    assert sizes == sorted(sizes, reverse=True)


def test_every_tier_reserves_less_than_it_weighs():
    """A reserve larger than the weights would mean the estimate is guessing, not sizing."""
    for tier in MODEL_TIERS:
        assert 0 < tier["reserve_bytes"] < tier["weights_bytes"], tier["id"]


# --- CPU ------------------------------------------------------------------------------------


def test_a_cpu_without_avx2_says_so_plainly():
    result = selection("legacy_laptop_no_avx2")

    assert result["backend"] == "cpu"
    assert "Treat this machine as a client, not a hub" in reason_for(result, "cpu")["reason"]


def test_arm_dotprod_counts_as_fast():
    result = selection("hub_a_pi5")
    assert "asimddp" in reason_for(result, "cpu")["reason"]


def test_cpu_is_never_rejected():
    """The last resort has to be unconditional, or a hub can fail to start at all."""
    for path in FIXTURES.glob("*.json"):
        result = select_backend(load(path))
        assert reason_for(result, "cpu")["eligible"] is True, path.name


# --- the contract ---------------------------------------------------------------------------


def test_preference_order_is_stable():
    assert [name for name, _ in CANDIDATES] == ["metal", "cuda", "rocm", "vulkan", "cpu"]


def test_every_backend_is_reported_on_for_every_machine():
    """The report is the deliverable. A silently omitted candidate is a hole in the reasoning."""
    expected = {name for name, _ in CANDIDATES}
    for path in FIXTURES.glob("*.json"):
        result = select_backend(load(path))
        assert {c["backend"] for c in result["considered"]} == expected, path.name
        for entry in result["considered"]:
            assert entry["reason"], f"{path.name}: {entry['backend']} gave no reason"


def test_forcing_an_ineligible_backend_fails_loudly():
    with pytest.raises(ValueError, match="cannot force cuda"):
        selection("hub_a_pi5", force="cuda")


def test_selection_is_json_serialisable():
    """It gets written to the hub's first-boot log and read over a bad link."""
    for path in FIXTURES.glob("*.json"):
        json.dumps(select_backend(load(path)))


def test_a_32_gb_cpu_box_gets_the_mixture_of_experts_and_a_16_gb_one_does_not():
    # Chosen 23 December 2026: Gemma 4 26B-A4B reads 3.8B parameters a token, so the CPU
    # ceiling (what a token reads) allows it; memory decides whether the box can hold it.
    from villagewell_detect.select import _plan_model

    gib = 1024 ** 3
    assert _plan_model({"backend": "cpu", "memory_bytes": 32 * gib})["model"] == "gemma-4-26b-a4b-it-q4_0"
    assert _plan_model({"backend": "cpu", "memory_bytes": 16 * gib})["model"] == "qwen3-4b-q4_k_m"
