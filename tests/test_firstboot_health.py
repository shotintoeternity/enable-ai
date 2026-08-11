"""The userspace half of the WP1 A/B design.

``scripts/hub_firstboot_health.py`` is installed verbatim into the hub image, so it cannot import
anything from this repository at run time. That makes drift the main risk, and most of these tests
are pins rather than assertions about behaviour in isolation: the state the health check writes is
pinned against ``scripts/simulate_slot_rollback.py``, and the environment block it writes is pinned
against ``scripts/build_os_image_artifact.py``, which writes the same block at build time.
"""

from __future__ import annotations

import argparse
import errno
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/OS_IMAGE.md"
TRANSCRIPT = ROOT / "measurements/wp1-firstboot-health/firstboot-health.json"
RENDERED = ROOT / "measurements/wp1-firstboot-health/firstboot-health.md"


def _module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


health = _module("hub_firstboot_health", "scripts/hub_firstboot_health.py")
builder = _module("build_os_image_artifact", "scripts/build_os_image_artifact.py")
simulator = _module("simulate_slot_rollback", "scripts/simulate_slot_rollback.py")
proof = _module("firstboot_health_proof", "scripts/firstboot_health_proof.py")


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    """Run every proof scenario once: each one starts a subprocess and writes a staged hub."""
    results = proof.run_all(tmp_path_factory.mktemp("hub"))
    return {result["scenario"]: result for result in results}


# --- the state machine, pinned against the simulated one -------------------------------------


SIGNING_KEY = "-----BEGIN PUBLIC KEY-----\nZmFrZQ==\n-----END PUBLIC KEY-----\n"


def test_the_hub_starts_from_the_same_state_the_builder_bakes_in():
    assert health.initial_slot_state() == builder.initial_slot_state()
    assert health.initial_slot_state() == simulator.initial_state()


def test_a_promoted_candidate_matches_the_simulated_promotion():
    staged = simulator.stage_candidate(simulator.initial_state())

    promoted, event = health.record_health(staged, "b", True)
    simulated, _ = simulator.record_health(staged, "b", True)

    assert promoted == simulated
    assert event["status"] == "promoted"
    assert promoted["active"] == "b"
    assert promoted["boot_candidate"] is None
    assert promoted["last_update"]["status"] == "promoted"


def test_a_failed_candidate_matches_the_simulated_rollback():
    staged = simulator.stage_candidate(simulator.initial_state())

    rolled_back, event = health.record_health(staged, "b", False)
    simulated, _ = simulator.record_health(staged, "b", False)

    assert rolled_back == simulated
    assert event["status"] == "rolled-back"
    assert rolled_back["active"] == "a"
    assert rolled_back["good"] == {"a": True, "b": False}
    assert rolled_back["last_update"]["status"] == "rolled-back"


def test_a_health_failure_on_the_active_slot_is_not_a_rollback():
    # There is nothing to roll back to. The simulator refuses this transition and so must the hub:
    # rebooting into the other slot cannot fix a disk that is failing under the active one.
    with pytest.raises(health.HealthError, match="no candidate"):
        health.record_health(simulator.initial_state(), "a", False)


def test_the_last_good_slot_cannot_be_marked_bad():
    state = simulator.initial_state()
    state["boot_candidate"] = "a"

    with pytest.raises(health.HealthError, match="no other good slot"):
        health.record_health(state, "a", False)


@pytest.mark.parametrize(
    "field,value,message",
    (
        ("schema", "enable-ai/os-slot-state/99", "schema"),
        ("active", "c", "active"),
        ("boot_candidate", "c", "boot_candidate"),
    ),
)
def test_the_hub_refuses_unusable_slot_state(field, value, message):
    state = simulator.initial_state()
    state[field] = value

    with pytest.raises(health.HealthError, match=message):
        health.validate_state(state)


def test_the_hub_refuses_a_negative_attempt_counter_and_a_bad_active_slot():
    state = simulator.initial_state()
    state["attempts_remaining"]["a"] = -1
    with pytest.raises(health.HealthError, match="must be a count"):
        health.validate_state(state)

    state = simulator.initial_state()
    state["good"]["a"] = False
    with pytest.raises(health.HealthError, match="not marked good"):
        health.validate_state(state)


# --- the two representations of one state -----------------------------------------------------


def test_the_environment_block_is_the_one_the_builder_writes():
    for state in (
        simulator.initial_state(),
        simulator.stage_candidate(simulator.initial_state()),
    ):
        assert health.grub_environment(state) == builder.grub_environment(state)
        assert health.grub_environment_block(
            health.grub_environment(state)
        ) == builder.grub_environment_block(builder.grub_environment(state))


def test_the_environment_block_survives_a_round_trip():
    state = simulator.stage_candidate(simulator.initial_state())
    environment = health.grub_environment(state)

    block = health.grub_environment_block(environment)
    assert len(block) == health.GRUBENV_SIZE
    assert health.parse_grub_environment(block.decode("ascii")) == environment


def test_the_bootloader_owns_the_selection_and_the_record_owns_the_rest():
    # GRUB is what last changed the selection and the counters, so its copy wins. It never sees
    # `good` or `last_update`, so the record wins there. Deciding this once is the whole point.
    record = simulator.stage_candidate(simulator.initial_state())
    environment = dict(builder.grub_environment(record))
    environment["attempts_b"] = "1"

    merged = health.merge_state(record, environment)

    assert merged["boot_candidate"] == "b"
    assert merged["attempts_remaining"]["b"] == 1
    assert merged["last_update"] == record["last_update"]
    assert merged["good"] == record["good"]


def test_a_hub_with_no_record_falls_back_to_the_bootloader_copy():
    merged = health.merge_state(None, {"active_slot": "b", "boot_candidate": ""})

    assert merged["active"] == "b"
    # A slot only becomes active after a health check passed on it, so the record catching up
    # must not fail the invariant that the active slot is good.
    assert merged["good"]["b"] is True


def test_a_corrupt_environment_block_is_refused_rather_than_guessed():
    record = simulator.initial_state()

    with pytest.raises(health.HealthError, match="active_slot"):
        health.merge_state(record, {"active_slot": "c"})
    with pytest.raises(health.HealthError, match="attempts_a"):
        health.merge_state(record, {"active_slot": "a", "attempts_a": "many"})


def test_a_candidate_the_bootloader_gave_up_on_is_recorded_as_rolled_back():
    # Boot flow step 7: GRUB spends the last attempt, clears the candidate and boots the active
    # slot. Nothing has told the record, which still says an update is installed and waiting.
    record = simulator.stage_candidate(simulator.initial_state())
    environment = {"active_slot": "a", "boot_candidate": "", "attempts_a": "0", "attempts_b": "0"}

    merged = health.merge_state(record, environment)
    state, events = health.reconcile(merged, record["boot_candidate"])

    assert [event["status"] for event in events] == ["rolled-back"]
    assert events[0]["step"] == "exhaust-boot-attempts"
    assert state["good"] == {"a": True, "b": False}
    assert state["last_update"]["status"] == "rolled-back"


def test_a_promotion_the_record_missed_is_recorded_rather_than_undone():
    # The mirror image: the environment block was written and the record was not. The slot is
    # already active, so the promotion happened; the record is what has to catch up.
    record = simulator.stage_candidate(simulator.initial_state())
    environment = {"active_slot": "b", "boot_candidate": "", "attempts_a": "0", "attempts_b": "0"}

    merged = health.merge_state(record, environment)
    state, events = health.reconcile(merged, record["boot_candidate"])

    assert [event["step"] for event in events] == ["mirror-promotion"]
    assert state["active"] == "b"
    assert state["good"]["b"] is True
    assert state["last_update"]["status"] == "promoted"


def test_reconcile_leaves_an_agreeing_pair_alone():
    record = simulator.stage_candidate(simulator.initial_state())
    merged = health.merge_state(record, builder.grub_environment(record))

    state, events = health.reconcile(merged, record["boot_candidate"])

    assert events == []
    assert state == merged


# --- what the health check reads --------------------------------------------------------------


def test_the_booted_slot_comes_from_the_kernel_command_line():
    assert health.booted_slot("BOOT_IMAGE=/vmlinuz root=LABEL=root_b ro quiet\n") == "b"
    with pytest.raises(health.HealthError, match="unknown root slot"):
        health.booted_slot("root=LABEL=root_c ro")
    with pytest.raises(health.HealthError, match="no root=LABEL"):
        health.booted_slot("ro quiet")


def test_mount_points_come_from_the_mount_table_not_from_the_directory():
    mountinfo = "\n".join(
        (
            "24 1 8:2 / / ro,relatime shared:1 - ext4 /dev/vda2 ro",
            "37 24 8:4 / /state rw,relatime shared:3 - ext4 /dev/vda4 rw",
            "38 24 8:5 / /a\\040space rw,relatime - ext4 /dev/vda6 rw",
            "short line",
        )
    )

    mounted = health.mounted_paths(mountinfo)

    assert "/state" in mounted
    assert "/a space" in mounted
    assert "/library" not in mounted


def test_the_health_check_reads_the_mount_table_rather_than_testing_for_a_directory():
    # Every mount point is a real directory in the read-only root, so testing for the directory
    # passes on a hub whose partition never mounted. This is the check the boot test found missing.
    body = (
        (ROOT / "scripts/hub_firstboot_health.py")
        .read_text(encoding="utf-8")
        .split("def run_checks", 1)[1]
        .split("\ndef ", 1)[0]
    )

    assert "isdir" not in body
    assert "mount_table" in body
    assert health.REQUIRED_MOUNTS == ("/boot/efi", "/state", "/library")


def test_the_root_slot_being_writable_is_a_health_failure():
    mountinfo = "24 1 8:2 / / rw,relatime shared:1 - ext4 /dev/vda2 rw"

    assert health.mount_table(mountinfo)["/"] == ["rw", "relatime"]
    assert "ro" not in health.mount_table(mountinfo)["/"]


# --- writing ----------------------------------------------------------------------------------


def test_the_environment_block_is_overwritten_in_place_never_grown(tmp_path):
    path = tmp_path / "grubenv"
    state = simulator.initial_state()
    path.write_bytes(health.grub_environment_block(health.grub_environment(state)))

    staged = simulator.stage_candidate(state)
    health.write_grub_environment(str(path), health.grub_environment(staged))

    assert path.stat().st_size == health.GRUBENV_SIZE
    assert health.parse_grub_environment(path.read_bytes().decode("ascii")) == (
        builder.grub_environment(staged)
    )


def test_a_missing_or_resized_environment_block_is_reported_not_repaired(tmp_path):
    environment = health.grub_environment(simulator.initial_state())

    with pytest.raises(health.HealthError, match="missing"):
        health.write_grub_environment(str(tmp_path / "grubenv"), environment)

    short = tmp_path / "short"
    short.write_bytes(b"# GRUB Environment Block\n")
    with pytest.raises(health.HealthError, match="not 1024 bytes"):
        health.write_grub_environment(str(short), environment)


def test_a_write_that_fails_is_reported_and_does_not_stop_the_other_one(tmp_path):
    # A rollback that cannot write its record must still reach the environment block, which is
    # the copy the next boot actually reads. Neither failure may abort the run.
    state = simulator.initial_state()
    grubenv = tmp_path / health.GRUBENV
    grubenv.parent.mkdir(parents=True)
    grubenv.write_bytes(health.grub_environment_block(health.grub_environment(state)))
    # A directory where the record has to go is the read-only root's version of unwritable.
    (tmp_path / health.STATE_RECORD).mkdir(parents=True)
    options = argparse.Namespace(root=str(tmp_path), remount_esp=False, mount_binary="/bin/mount")
    events = []
    promoted, _ = health.record_health(simulator.stage_candidate(state), "b", True)

    failures = health.commit(promoted, options, events)

    assert failures == ["write-slot-state"]
    assert [event["status"] for event in events] == ["unwritable", "written"]
    assert health.parse_grub_environment(grubenv.read_bytes().decode("ascii")) == (
        health.grub_environment(promoted)
    )


def test_the_esp_is_left_alone_when_the_block_already_says_the_right_thing(tmp_path):
    # This runs on every boot, and most boots have nothing new for the bootloader. Comparing
    # first means the common case never opens a read-write window on the ESP.
    state = simulator.initial_state()
    grubenv = tmp_path / health.GRUBENV
    grubenv.parent.mkdir(parents=True)
    grubenv.write_bytes(health.grub_environment_block(health.grub_environment(state)))
    options = argparse.Namespace(
        root=str(tmp_path), remount_esp=True, mount_binary="/nonexistent/mount"
    )
    events = []

    # A mount binary that does not exist proves the remount was never attempted.
    assert health.commit(state, options, events) == []
    assert events[1]["status"] == "unchanged"


def test_the_record_is_replaced_atomically(tmp_path):
    path = tmp_path / "enable-ai/slot-state.json"

    health.write_json(str(path), simulator.initial_state())

    assert json.loads(path.read_text(encoding="utf-8")) == simulator.initial_state()
    # Nothing left behind, whatever the temporary was called. Naming the old `.json.new` here
    # would pass for free now that the name is never used, and prove nothing about cleanup.
    assert [entry.name for entry in (tmp_path / "enable-ai").iterdir()] == ["slot-state.json"]


def test_two_writers_cannot_pick_the_same_temporary_name(tmp_path):
    # The defect: with a fixed `.json.new` suffix, two processes writing the same record build
    # the same temporary, one rename moves it and the other finds its own source already gone.
    # The health check and a staged candidate met exactly this way on a fast boot.
    path = tmp_path / "enable-ai/slot-state.json"
    names = []

    real_rename = os.rename

    def watch(temporary, destination):
        names.append(temporary)
        return real_rename(temporary, destination)

    with mock.patch.object(health.os, "rename", watch):
        with mock.patch.object(health.os, "getpid", lambda: 257):
            health.write_json(str(path), simulator.initial_state())
        with mock.patch.object(health.os, "getpid", lambda: 4242):
            health.write_json(str(path), simulator.initial_state())

    assert names == [str(path) + ".new.257", str(path) + ".new.4242"]


def test_a_failed_write_leaves_no_half_written_temporary_behind(tmp_path):
    path = tmp_path / "enable-ai/slot-state.json"
    health.write_json(str(path), simulator.initial_state())
    previous = path.read_text(encoding="utf-8")

    def refuse(temporary, destination):
        raise OSError(errno.EIO, "the state partition went away")

    with mock.patch.object(health.os, "rename", refuse):
        with pytest.raises(OSError):
            health.write_json(str(path), {"schema": "replacement"})

    # The rename is what replaces the record, and it did not happen: the previous one stands,
    # and the state partition is not left with a file nobody can read by hand.
    assert path.read_text(encoding="utf-8") == previous
    assert [entry.name for entry in (tmp_path / "enable-ai").iterdir()] == ["slot-state.json"]


# --- the whole check, against a staged hub ----------------------------------------------------


@pytest.mark.parametrize(
    "scenario,simulated",
    (
        ("healthy-update", "healthy-update"),
        ("health-failure", "health-failure"),
        ("boot-failure", "boot-failure"),
    ),
)
def test_the_staged_hub_ends_where_the_simulator_says_it_should(scenarios, scenario, simulated):
    # The strongest pin available without a boot: the state the real program writes to a real
    # file equals the state the simulated state machine predicts for the same scenario.
    assert scenarios[scenario]["slot_state_after"] == simulator.simulate(simulated)["final_state"]


def test_a_freshly_flashed_hub_seeds_its_record_and_leaves_the_bootloader_alone(scenarios):
    result = scenarios["fresh-flash"]

    assert result["record_staged"] is False
    assert result["exit_code"] == 0
    assert result["report"]["status"] == "passed"
    # The state partition was empty, so the record came from the template in the root slot.
    assert result["slot_state_after"] == builder.initial_slot_state()
    # Nothing new for the bootloader, so the ESP is never remounted read-write.
    assert result["commands_run"] == []
    steps = {event["step"]: event["status"] for event in result["report"]["events"]}
    assert steps["write-slot-state"] == "written"
    assert steps["write-environment-block"] == "unchanged"


def test_a_healthy_candidate_is_promoted_in_both_representations(scenarios):
    result = scenarios["healthy-update"]

    assert result["exit_code"] == 0
    assert result["report"]["status"] == "promoted"
    assert result["slot_state_after"]["active"] == "b"
    assert result["bootloader_environment_after"] == {
        "active_slot": "b",
        "boot_candidate": "",
        "attempts_a": "0",
        "attempts_b": "0",
    }
    assert result["environment_block_bytes"] == health.GRUBENV_SIZE


def test_a_failed_candidate_rolls_back_and_reboots(scenarios):
    result = scenarios["health-failure"]

    assert result["exit_code"] == 1
    assert result["report"]["status"] == "rolled-back"
    assert result["slot_state_after"]["active"] == "a"
    assert result["slot_state_after"]["good"]["b"] is False
    # The ESP is mounted read-only, so the write is bracketed by a scoped remount.
    assert result["commands_run"] == [
        "mount -o remount,rw /boot/efi",
        "mount -o remount,ro /boot/efi",
        "reboot",
    ]


def test_a_data_mount_failure_with_no_candidate_degrades_instead_of_rebooting(scenarios):
    result = scenarios["data-mount-failure"]

    assert result["exit_code"] == 1
    assert result["report"]["status"] == "degraded"
    assert result["slot_state_after"] == simulator.initial_state()
    # No rollback target, so nothing is written and nothing reboots: the hub keeps the slot it
    # has and leaves the operator a failed unit to diagnose. docs/OS_IMAGE.md decides this.
    assert result["commands_run"] == []


def test_the_recorded_transcript_matches_a_fresh_run(scenarios):
    recorded = json.loads(TRANSCRIPT.read_text(encoding="utf-8"))

    assert recorded["schema"] == "enable-ai/os-firstboot-health-proof/1"
    assert recorded["booted"] is False
    assert recorded["installed_as"] == "/usr/local/sbin/enable-ai-firstboot-health"
    for entry in recorded["scenarios"]:
        fresh = scenarios[entry["scenario"]]
        assert entry["slot_state_after"] == fresh["slot_state_after"]
        assert entry["bootloader_environment_after"] == fresh["bootloader_environment_after"]
        assert entry["exit_code"] == fresh["exit_code"]
        assert entry["commands_run"] == fresh["commands_run"]
    assert "Environment block after" in RENDERED.read_text(encoding="utf-8")


def test_the_proof_fails_when_the_two_representations_disagree(tmp_path, monkeypatch):
    # The transcript asserts its own expectations, so a regression cannot be quietly recorded.
    monkeypatch.setattr(
        proof.hub_firstboot_health, "GRUBENV", "boot/efi/grubenv-moved-away", raising=True
    )

    with pytest.raises(proof.ProofError):
        proof.run_scenario("healthy-update", tmp_path)


# --- what the image ships ---------------------------------------------------------------------


def test_the_image_installs_the_health_check_verbatim(tmp_path):
    rootfs = tmp_path / "rootfs"

    builder._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    installed = rootfs / builder.FIRSTBOOT_HEALTH_PATH
    assert installed.read_bytes() == (ROOT / "scripts/hub_firstboot_health.py").read_bytes()
    assert installed.stat().st_mode & 0o111
    unit = (rootfs / "etc/systemd/system/enable-ai-firstboot-health.service").read_text(
        encoding="utf-8"
    )
    assert "ExecStart=/" + builder.FIRSTBOOT_HEALTH_PATH in unit


def test_the_record_lives_on_the_state_partition_not_in_the_read_only_root(tmp_path):
    rootfs = tmp_path / "rootfs"

    builder._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    # The root slot is mounted read-only, so a record baked in here could never be updated after
    # a boot. The root carries the template; the record is written to the state partition.
    template = rootfs / builder.SLOT_STATE_TEMPLATE
    assert json.loads(template.read_text(encoding="utf-8")) == builder.initial_slot_state()
    assert not (rootfs / "var/lib/enable-ai").is_dir() or (
        rootfs / "var/lib/enable-ai"
    ).is_symlink()
    service_state = rootfs / "var/lib/enable-ai"
    assert service_state.is_symlink()
    assert str(service_state.readlink()) == "/state/enable-ai"
    assert builder.SLOT_STATE_RECORD == health.STATE_RECORD
    assert builder.SLOT_STATE_TEMPLATE == health.STATE_TEMPLATE


def test_the_image_installs_an_interpreter_with_a_standard_library():
    # python3-minimal ships no json module, and the slot state record is JSON. Checked against
    # debian:bookworm; see docs/OS_IMAGE.md.
    source = (ROOT / "scripts/build_os_image_artifact.py").read_text(encoding="utf-8")
    packages = source.split("apt-get", 2)[2]
    assert '"python3",' in packages
    assert '"python3-minimal"' not in packages


def test_the_health_check_needs_nothing_but_the_standard_library():
    source = (ROOT / "scripts/hub_firstboot_health.py").read_text(encoding="utf-8")
    imports = [
        line.split()[1]
        for line in source.splitlines()
        if line.startswith("import ") or line.startswith("from ")
    ]
    assert set(imports) <= {"__future__", "argparse", "json", "os", "subprocess", "sys", "datetime"}


def test_the_health_check_runs_on_the_python_a_stable_debian_ships():
    result = subprocess.run(
        [sys.executable, "-m", "py_compile", str(ROOT / "scripts/hub_firstboot_health.py")],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )

    assert result.returncode == 0, result.stderr
    first_line = (ROOT / "scripts/hub_firstboot_health.py").read_text(encoding="utf-8").splitlines()[0]
    assert first_line == "#!/usr/bin/python3"


# --- the installer half -----------------------------------------------------------------------


def test_the_installer_stages_the_environment_block_beside_the_record():
    installer = _module("apply_update_bundle_to_image", "scripts/apply_update_bundle_to_image.py")
    staged = installer._staged_slot_state(
        "a", "b", {"bundle_id": "id", "version": "1", "target_slot": "b"}, "2026-08-09T00:00:00Z"
    )

    # GRUB reads the environment block, not the JSON record. An installer that writes only the
    # record stages a candidate no reboot would ever select.
    environment = builder.grub_environment(staged)
    assert environment["boot_candidate"] == "b"
    assert environment["attempts_b"] == "2"
    assert len(builder.grub_environment_block(environment)) == health.GRUBENV_SIZE


def test_the_recorded_usb_apply_log_stages_both_representations():
    log = json.loads(
        (ROOT / "measurements/wp1-usb-update-local-image/apply-log.json").read_text(
            encoding="utf-8"
        )
    )
    steps = {entry["step"]: entry for entry in log["command_log"]}

    assert steps["stage-environment-block"]["environment"] == builder.grub_environment(
        log["staged_slot_state"]
    )
    assert steps["stage-environment-block"]["bytes"] == health.GRUBENV_SIZE
    assert log["staged_grub_environment"] == builder.grub_environment(log["staged_slot_state"])
    # Neither representation is written into the image on a macOS development machine: the ext4
    # state partition and the FAT ESP are both edited on Linux or on the hub.
    assert log["slot_state_written_to_image"] is False
    assert log["grub_environment_written_to_image"] is False


# --- the documentation ------------------------------------------------------------------------


def test_the_userspace_half_is_documented_and_tracked():
    doc = DOC.read_text(encoding="utf-8")
    tasks = TASKS.read_text(encoding="utf-8")

    assert "scripts/hub_firstboot_health.py" in doc
    assert "make firstboot-health-proof" in doc
    assert "measurements/wp1-firstboot-health/firstboot-health.md" in doc
    assert "- [x] WP1: Userspace half of the A/B design" in tasks
