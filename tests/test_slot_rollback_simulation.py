from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
PLAN = ROOT / "docs/OS_IMAGE.md"
TRANSCRIPT = ROOT / "measurements/wp1-ab-rollback-simulation/rollback-simulation.json"
TRANSCRIPT_MD = ROOT / "measurements/wp1-ab-rollback-simulation/rollback-simulation.md"

SPEC = importlib.util.spec_from_file_location(
    "simulate_slot_rollback", ROOT / "scripts/simulate_slot_rollback.py"
)
simulate_slot_rollback = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(simulate_slot_rollback)

APPLY_SPEC = importlib.util.spec_from_file_location(
    "apply_update_bundle_to_image", ROOT / "scripts/apply_update_bundle_to_image.py"
)
apply_update_bundle_to_image = importlib.util.module_from_spec(APPLY_SPEC)
assert APPLY_SPEC.loader is not None
APPLY_SPEC.loader.exec_module(apply_update_bundle_to_image)


def test_healthy_update_promotes_the_candidate_and_keeps_the_old_slot_good():
    result = simulate_slot_rollback.simulate("healthy-update")

    assert result["final_status"] == "promoted"
    assert result["active_slot"] == "b"
    assert result["good_slots"] == ["a", "b"]
    assert result["final_state"]["boot_candidate"] is None
    assert result["final_state"]["last_update"]["status"] == "promoted"
    json.dumps(result)


def test_health_failure_marks_the_candidate_bad_and_keeps_the_previous_slot_active():
    result = simulate_slot_rollback.simulate("health-failure")

    assert result["final_status"] == "rolled-back"
    assert result["active_slot"] == "a"
    assert result["good_slots"] == ["a"]
    assert result["final_state"]["boot_candidate"] is None
    assert result["final_state"]["attempts_remaining"] == {"a": 0, "b": 0}

    statuses = [event["status"] for event in result["events"]]
    assert "rolled-back" in statuses
    rollback = [event for event in result["events"] if event["status"] == "rolled-back"][0]
    assert rollback["step"] == "health-check"
    assert rollback["fallback_slot"] == "a"


def test_boot_failure_exhausts_attempts_before_returning_to_the_previous_good_slot():
    result = simulate_slot_rollback.simulate("boot-failure")

    assert result["final_status"] == "rolled-back"
    assert result["active_slot"] == "a"

    selections = [event for event in result["events"] if event["step"] == "select-slot"]
    assert [event["slot"] for event in selections] == ["b", "b", "a"]
    assert [event["attempts_remaining"]["b"] for event in selections] == [1, 0, 0]

    exhausted = [event for event in result["events"] if event["step"] == "exhaust-boot-attempts"]
    assert len(exhausted) == 1
    assert exhausted[0]["slot"] == "b"
    assert exhausted[0]["fallback_slot"] == "a"


def test_boot_attempt_is_charged_before_the_kernel_starts():
    state = simulate_slot_rollback.stage_candidate(simulate_slot_rollback.initial_state())
    assert state["attempts_remaining"]["b"] == 2

    selected, after_boot, _ = simulate_slot_rollback.boot(state)

    assert selected == "b"
    assert after_boot["attempts_remaining"]["b"] == 1


def test_staged_candidate_state_matches_the_usb_installer():
    manifest = {
        "bundle_id": "enable-ai-hub-os-2026.08.09-local-usb-proof",
        "version": "2026.08.09-local-proof",
    }
    installer_state = apply_update_bundle_to_image._staged_slot_state(
        "a", "b", manifest, "2026-08-09T00:00:00Z"
    )

    simulated_state = simulate_slot_rollback.stage_candidate(
        simulate_slot_rollback.initial_state(),
        bundle_id=manifest["bundle_id"],
        version=manifest["version"],
        applied_at="2026-08-09T00:00:00Z",
    )

    assert simulated_state == installer_state


def test_freshly_built_slot_state_matches_the_simulation_starting_state():
    # The build script writes this record onto the image and the simulator starts from it, so
    # the two are hand-maintained copies of one thing and could drift.
    assert (
        apply_update_bundle_to_image.build_os_image_artifact.initial_slot_state()
        == simulate_slot_rollback.initial_state()
    )


def test_simulation_starts_from_the_recorded_installer_slot_state():
    recorded = ROOT / "measurements/wp1-usb-update-local-image/slot-state.json"
    state = simulate_slot_rollback.load_state(recorded)

    assert state["boot_candidate"] == "b"
    assert state["attempts_remaining"]["b"] == 2


def test_a_slot_that_is_not_good_and_not_the_candidate_is_never_selected():
    state = simulate_slot_rollback.initial_state()
    state["active"] = "b"

    with pytest.raises(simulate_slot_rollback.SlotStateError, match="not marked good"):
        simulate_slot_rollback.boot(state)


def test_the_last_good_slot_cannot_be_marked_bad():
    state = simulate_slot_rollback.stage_candidate(simulate_slot_rollback.initial_state())
    state["good"]["a"] = False
    state["active"] = "b"
    state["good"]["b"] = True

    with pytest.raises(simulate_slot_rollback.SlotStateError, match="no other good slot"):
        simulate_slot_rollback._mark_candidate_bad(state, "b")


def test_a_failed_health_check_without_a_candidate_is_not_a_silent_rollback():
    state = simulate_slot_rollback.initial_state()

    with pytest.raises(simulate_slot_rollback.SlotStateError, match="no candidate"):
        simulate_slot_rollback.record_health(state, "a", False)


def test_a_candidate_cannot_be_staged_into_the_active_slot():
    with pytest.raises(simulate_slot_rollback.SlotStateError, match="active slot"):
        simulate_slot_rollback.stage_candidate(
            simulate_slot_rollback.initial_state(), target_slot="a"
        )


def test_state_with_a_negative_attempt_counter_is_rejected():
    state = simulate_slot_rollback.initial_state()
    state["attempts_remaining"]["b"] = -1

    with pytest.raises(simulate_slot_rollback.SlotStateError, match="attempts_remaining"):
        simulate_slot_rollback.validate_state(state)


def test_markdown_transcript_names_the_verification_row_and_refuses_to_claim_a_boot():
    text = simulate_slot_rollback.markdown(simulate_slot_rollback.simulate("boot-failure"))

    assert "# WP1 A/B rollback simulation: Boot failure" in text
    assert "verification row `Boot failure`" in text
    assert "No kernel was started and no image was written." in text
    assert "| Step | Slot | Status | Detail |" in text


def test_cli_writes_every_scenario_to_a_deterministic_transcript(tmp_path):
    output = tmp_path / "rollback-simulation.json"

    assert simulate_slot_rollback.main(["all", "--output", str(output)]) == 0

    written = json.loads(output.read_text(encoding="utf-8"))
    assert [entry["scenario"] for entry in written] == [
        "healthy-update",
        "health-failure",
        "boot-failure",
    ]
    assert all(entry["schema"] == simulate_slot_rollback.SCHEMA for entry in written)
    assert all(entry["simulation"] is True for entry in written)

    second = tmp_path / "again.json"
    assert simulate_slot_rollback.main(["all", "--output", str(second)]) == 0
    assert second.read_text(encoding="utf-8") == output.read_text(encoding="utf-8")


def test_recorded_transcript_matches_the_current_simulation():
    results = simulate_slot_rollback.simulate_all()

    assert json.loads(TRANSCRIPT.read_text(encoding="utf-8")) == results
    assert TRANSCRIPT_MD.read_text(encoding="utf-8").strip() == (
        simulate_slot_rollback.markdown_all(results).strip()
    )


def test_wp1_rollback_simulation_task_is_marked_done():
    tasks = TASKS.read_text(encoding="utf-8")
    plan = PLAN.read_text(encoding="utf-8")

    assert "- [x] WP1: Local A/B slot state machine and rollback simulation" in tasks
    assert "scripts/simulate_slot_rollback.py" in tasks
    assert "make slot-rollback-simulate" in plan
    # The rollback rows have since been booted, not only simulated: a candidate staged into slot
    # B is promoted, one that fails its health check is rolled back, and one that never reaches a
    # kernel exhausts its attempts. The simulator stays because it is what the hub's copy of the
    # state machine is pinned against, and because it covers the transitions without a boot.
    assert "- [x] WP1: Boot-test the rows the fresh-flash boot did not reach" in tasks
    assert "make os-image-candidate-boot-test" in plan
    # Both halves of the A/B design now exist, so a promotion happens in the code the hub runs
    # as well as in the simulator. The simulator stays: it is what the hub's copy is pinned to.
    assert "- [x] WP1: Userspace half of the A/B design" in tasks
    assert "make firstboot-health-proof" in plan
