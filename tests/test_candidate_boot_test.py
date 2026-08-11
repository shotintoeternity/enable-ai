"""The staged-candidate boot scenarios, and the fixture that stages them.

The boots themselves need qemu and an image artifact, so what is tested here is everything
around them: that the fixture writes the same state a real update bundle stages, that the
scenarios ask for evidence a boot can actually produce, and that a claim is decided against what
the console said rather than against what the scenario hoped for.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
PLAN = ROOT / "docs/OS_IMAGE.md"
USB_APPLY = ROOT / "measurements/wp1-usb-update-local-image"


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


candidate_boot_test = _load("candidate_boot_test", "scripts/candidate_boot_test.py")
stage_boot_candidate = _load("stage_boot_candidate", "scripts/stage_boot_candidate.py")
hub_firstboot_health = _load("hub_firstboot_health", "scripts/hub_firstboot_health.py")
build_os_image_artifact = _load("build_os_image_artifact", "scripts/build_os_image_artifact.py")


def _staged():
    return stage_boot_candidate.staged_state(
        hub_firstboot_health, "b", 2, "boot-test-candidate", "2026-08-11T00:00:00Z"
    )


# --- the fixture stages what a real bundle stages ----------------------------------------------


def test_the_fixture_stages_the_state_a_real_bundle_leaves_behind():
    # The USB installer proof staged this from a signed bundle. A fixture that staged anything
    # else would be testing a state no update can produce.
    applied = json.loads((USB_APPLY / "slot-state.json").read_text(encoding="utf-8"))
    staged = _staged()

    for field in ("schema", "active", "boot_candidate", "good", "attempts_remaining"):
        assert staged[field] == applied[field]
    assert staged["last_update"]["target_slot"] == "b"
    assert staged["last_update"]["status"] == "installed"


def test_the_environment_block_is_the_one_the_installer_wrote():
    # Byte-identical, not merely equivalent: GRUB reads a fixed 1024-byte block in place.
    installed = (USB_APPLY / "grubenv").read_bytes()
    block = hub_firstboot_health.grub_environment_block(
        hub_firstboot_health.grub_environment(_staged())
    )

    assert block == installed
    # And the build script projects the same state the same way, so a staged candidate cannot
    # drift from what the image was built with.
    assert block == build_os_image_artifact.grub_environment_block(
        build_os_image_artifact.grub_environment(_staged())
    )


def test_the_staged_state_is_one_the_hub_would_accept():
    assert hub_firstboot_health.validate_state(_staged())["boot_candidate"] == "b"


def test_the_fixture_borrows_the_health_check_rather_than_reimplementing_it(tmp_path):
    health = tmp_path / "enable-ai-firstboot-health"
    health.write_bytes((ROOT / "scripts/hub_firstboot_health.py").read_bytes())

    loaded = stage_boot_candidate.load_health(str(health))

    assert loaded.STATE_SCHEMA == hub_firstboot_health.STATE_SCHEMA
    assert loaded.grub_environment(_staged()) == hub_firstboot_health.grub_environment(_staged())


def test_staging_writes_both_representations_where_the_hub_keeps_them(tmp_path):
    grubenv = tmp_path / hub_firstboot_health.GRUBENV
    grubenv.parent.mkdir(parents=True)
    grubenv.write_bytes(
        hub_firstboot_health.grub_environment_block(
            hub_firstboot_health.grub_environment(hub_firstboot_health.initial_slot_state())
        )
    )
    options = stage_boot_candidate.main.__globals__["argparse"].Namespace(
        slot="b",
        attempts=2,
        version="boot-test-candidate",
        staged_at="2026-08-11T00:00:00Z",
        health=str(ROOT / "scripts/hub_firstboot_health.py"),
        root=str(tmp_path),
    )

    stage_boot_candidate.stage(options)

    record = json.loads((tmp_path / hub_firstboot_health.STATE_RECORD).read_text(encoding="utf-8"))
    assert record["boot_candidate"] == "b"
    assert record["attempts_remaining"]["b"] == 2
    # Rewritten in place, never grown: that is the only way GRUB can read it back.
    assert len(grubenv.read_bytes()) == hub_firstboot_health.GRUBENV_SIZE
    assert b"boot_candidate=b" in grubenv.read_bytes()


# --- the fixture survives being typed down a serial console ------------------------------------


def test_the_fixture_can_be_typed_into_a_guest_that_has_no_other_way_in():
    text = candidate_boot_test.fixture_text()

    assert text == (ROOT / "scripts/stage_boot_candidate.py").read_text(encoding="utf-8")
    assert text.isascii(), "a serial console is not a file transfer"
    assert "\t" not in text, "a tab is not preserved by every tty"
    # The console is widened to 200 columns before anything is typed. A longer line would wrap,
    # and a wrapped line is one the transcript cannot be read back from.
    assert max(len(line) for line in text.splitlines()) < 180
    assert "EAI_FIXTURE_EOF" not in text, "the heredoc delimiter must not appear in the body"


def test_the_guest_is_asked_to_prove_the_fixture_arrived_intact():
    digest_claims = [
        item
        for item in candidate_boot_test.STAGED_CLAIMS
        if candidate_boot_test.FIXTURE_DIGEST in item["contains"]
    ]

    assert digest_claims, "nothing checks the fixture against its hash"
    assert digest_claims[0]["where"] == "sha256sum " + candidate_boot_test.FIXTURE_REMOTE


# --- the scenarios -----------------------------------------------------------------------------


def test_every_claim_is_answered_by_something_the_boot_actually_runs():
    for name, scenario in candidate_boot_test.SCENARIOS.items():
        for spec in scenario["boots"]:
            commands = {command for command, _ in spec["commands"]}
            for item in spec["claims"]:
                where = item["where"]
                assert where == "transcript" or where in commands, (
                    f"{name}/{spec['boot']} claims {item['claim']!r} from a command it never runs"
                )
                assert item["contains"] or item["absent"], (
                    f"{name}/{spec['boot']} claims {item['claim']!r} without asking for anything"
                )


def test_a_boot_with_no_console_login_only_claims_things_the_transcript_shows():
    for name, scenario in candidate_boot_test.SCENARIOS.items():
        for spec in scenario["boots"]:
            if spec["login"]:
                continue
            assert not spec["commands"], f"{name}/{spec['boot']} cannot ask a console it never has"
            assert all(item["where"] == "transcript" for item in spec["claims"])


def test_staging_waits_for_the_boot_that_is_still_writing_the_state_it_stages():
    # The health check is ordered before multi-user.target is reached, not before the getty that
    # target wants, so a login prompt can appear while it is still running. Staging into that
    # window races it for /state/enable-ai/slot-state.json through a shared temporary name.
    for name, scenario in candidate_boot_test.SCENARIOS.items():
        first = scenario["boots"][0]

        assert first["commands"][0] == ("systemctl is-system-running --wait", "exit-status"), (
            f"{name} stages without waiting for the boot to finish"
        )


def test_each_scenario_puts_a_candidate_there_before_it_watches_one_boot():
    for name, scenario in candidate_boot_test.SCENARIOS.items():
        first = scenario["boots"][0]
        # Either the fixture stages the state an install leaves behind, or the hub's own update
        # service installs one. Nothing else may put a candidate in place.
        installs = any("enable-ai-update" in command for command, _ in first["commands"])
        assert first["send_fixture"] or installs, f"{name} watches a candidate it never put there"
        assert len(scenario["boots"]) > 1, f"{name} stages a candidate and never boots it"
        assert not any(spec["send_fixture"] for spec in scenario["boots"][1:])


def test_the_scenarios_are_the_verification_plan_rows_a_fresh_flash_leaves_open():
    assert set(candidate_boot_test.SCENARIOS) == {
        "usb-update",
        "candidate-promoted",
        "candidate-health-failure",
        "candidate-exhausted",
    }


def test_only_the_install_boot_has_the_stick_plugged_in():
    scenario = candidate_boot_test.SCENARIOS["usb-update"]

    assert scenario["media"]
    assert scenario["boots"][0]["media"]
    # An update that only survives while its media is attached has not been installed, it is
    # being read. The boot that runs the update must not be able to see the stick.
    assert not any(spec["media"] for spec in scenario["boots"][1:])
    assert not any(
        spec["media"]
        for name, other in candidate_boot_test.SCENARIOS.items()
        if name != "usb-update"
        for spec in other["boots"]
    )


def test_the_usb_update_scenario_installs_with_the_hubs_own_service():
    commands = [
        command
        for command, _ in candidate_boot_test.SCENARIOS["usb-update"]["boots"][0]["commands"]
    ]

    # Not the fixture. The point of this row is the command an operator types.
    assert any(command.startswith("enable-ai-update --from-usb") for command in commands)
    assert not candidate_boot_test.SCENARIOS["usb-update"]["boots"][0]["send_fixture"]
    # And it must refuse a bundle built for another board rather than install it.
    assert any("--architecture" in command for command in commands)


def test_the_library_is_checked_across_the_update_it_is_supposed_to_survive():
    boots = candidate_boot_test.SCENARIOS["usb-update"]["boots"]
    wrote = [command for command, _ in boots[0]["commands"] if candidate_boot_test.LIBRARY_MARKER in command]
    read = [command for command, _ in boots[1]["commands"] if candidate_boot_test.LIBRARY_MARKER in command]

    assert wrote and read, "nothing checks that /library survives a promotion"


def test_the_candidate_boot_is_read_from_what_grub_says_it_is_booting():
    # Every scenario has to distinguish the slot GRUB chose from the slot it defaults to, and
    # the menu line naming the entry is the only evidence of that a boot without a login leaves.
    for name, scenario in candidate_boot_test.SCENARIOS.items():
        claims = [item for spec in scenario["boots"] for item in spec["claims"]]
        entries = [item for item in claims if candidate_boot_test.BOOTING_B in item["contains"]]
        assert entries, f"{name} never checks which entry GRUB booted"
        for item in entries:
            assert candidate_boot_test.BOOTING_A in item["absent"]


def test_the_exhausted_scenario_spends_every_attempt_before_it_expects_a_fall_through():
    boots = candidate_boot_test.SCENARIOS["candidate-exhausted"]["boots"]
    attempts = [spec for spec in boots if spec["end"] == "until"]

    # The installer stages two attempts, so two boots have to be thrown away before the
    # bootloader is entitled to give up. One fewer and the fall-through would prove nothing.
    assert len(attempts) == candidate_boot_test.CANDIDATE_ATTEMPTS
    assert boots[-1]["claims"][0]["contains"] == [candidate_boot_test.BOOTING_A]


def test_the_exhausted_scenario_leaves_the_candidate_slot_unbootable():
    stage = candidate_boot_test.SCENARIOS["candidate-exhausted"]["boots"][0]
    commands = " ".join(command for command, _ in stage["commands"])

    # A slot with a kernel in it would boot, spend one attempt and be promoted. The empty
    # filesystem the build made is what makes this the boot-failure row.
    assert "dd if=/dev/vda2 of=/dev/vda3" not in commands


def test_the_health_failure_scenario_breaks_a_check_the_hub_actually_makes(tmp_path):
    stage = candidate_boot_test.SCENARIOS["candidate-health-failure"]["boots"][0]
    commands = [command for command, _ in stage["commands"]]

    assert "rm -f /run/candidate/etc/enable-ai/os-version" in commands

    # And that removal has to be one the health check notices. This is a candidate root that is
    # healthy in every other way: read-only root, all three data partitions mounted, and no
    # /etc/enable-ai/os-version.
    mountinfo = tmp_path / hub_firstboot_health.MOUNTINFO
    mountinfo.parent.mkdir(parents=True)
    mountinfo.write_text(
        "\n".join(
            "{0} {0} 0:0 / {1} ro,relatime shared:1 - ext4 /dev/vda3 ro".format(index, target)
            for index, target in enumerate(("/",) + hub_firstboot_health.REQUIRED_MOUNTS)
        ),
        encoding="utf-8",
    )

    failed = [
        check["check"] for check in hub_firstboot_health.run_checks(str(tmp_path))
        if not check["passed"]
    ]

    assert failed == ["os-version-readable"]


def test_a_cloned_slot_is_given_its_own_label_and_nothing_else():
    commands = [command for command, _ in candidate_boot_test.CLONE_SLOT_B]

    # The filesystem label is the one thing that is per-slot, so the clone is relabelled.
    assert "e2label /dev/vda3 root_b" in commands
    # Nothing edits the copy's contents. It used to: the image named its own root slot in
    # /etc/fstab, and a byte copy into slot B carried an instruction to mount slot A. That the
    # copy now needs no correction is what makes one root artifact deployable to either slot,
    # so an edit reappearing here would take the proof with it.
    assert not any(command.startswith("sed ") for command in commands)
    assert not any("LABEL=root_" in command for command in commands)


# --- deciding a claim ---------------------------------------------------------------------------


def _checks(**outputs):
    return [
        {"command": command, "verdict": candidate_boot_test.TRANSCRIPT,
         "exit_status": 0, "output": output}
        for command, output in outputs.items()
    ]


def test_a_claim_passes_only_when_everything_it_asks_for_is_shown():
    decided = candidate_boot_test._evaluate(
        [candidate_boot_test.claim("booted the candidate", "cmdline",
                                   contains=["root=LABEL=root_b"])],
        "",
        _checks(cmdline="BOOT_IMAGE=/vmlinuz root=LABEL=root_b ro quiet"),
    )

    assert decided[0]["passed"]


def test_a_claim_fails_when_what_must_not_be_there_is():
    decided = candidate_boot_test._evaluate(
        [candidate_boot_test.claim("no candidate staged", "env",
                                   contains=["boot_candidate="], absent=["boot_candidate=b"])],
        "",
        _checks(env="active_slot=a\nboot_candidate=b\nattempts_b=1"),
    )

    assert not decided[0]["passed"]
    assert "present but must not be: boot_candidate=b" in decided[0]["detail"]


def test_a_claim_whose_command_never_ran_is_not_quietly_true():
    # The dangerous failure: a boot that stopped early leaves no output, and an empty haystack
    # satisfies every `absent` clause there is.
    decided = candidate_boot_test._evaluate(
        [candidate_boot_test.claim("no unit failed", "systemctl --failed", absent=["loaded"])],
        "",
        [],
    )

    assert not decided[0]["passed"]
    assert "never run" in decided[0]["detail"]


def test_the_transcript_answers_claims_no_console_can():
    decided = candidate_boot_test._evaluate(
        [candidate_boot_test.claim("GRUB chose slot B", "transcript",
                                   contains=[candidate_boot_test.BOOTING_B],
                                   absent=[candidate_boot_test.BOOTING_A])],
        "Booting `Enable AI Hub OS root B'\nerror: file `/boot/vmlinuz' not found.",
        [],
    )

    assert decided[0]["passed"]


def test_command_output_is_taken_from_between_the_two_markers():
    marker = candidate_boot_test.boot_test._check_marker(0)

    class _Console:
        text = (
            "root@enable-ai-hub:~# cat /proc/cmdline; echo " + marker + "$?\r\n"
            "root=LABEL=root_b ro quiet\r\n" + marker + "0\r\n"
        )

    echoed = _Console.text.find(marker) + len(marker)
    printed = _Console.text.find(marker, echoed) + len(marker)

    assert candidate_boot_test._capture(_Console, echoed, printed, marker) == (
        "root=LABEL=root_b ro quiet"
    )


# --- the record and what it is cited for --------------------------------------------------------


RECORD = ROOT / "measurements/wp1-os-image-candidate-boot-test/candidate-boot-test.json"


@pytest.mark.skipif(not RECORD.is_file(), reason="no candidate boot test has been recorded yet")
def test_the_recorded_run_covers_every_scenario_and_says_which_image_it_booted():
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    build_record = json.loads(
        (ROOT / "measurements/wp1-os-image-arm64/build-record.json").read_text(encoding="utf-8")
    )

    assert record["schema"] == candidate_boot_test.SCHEMA
    assert record["image_sha256"] == build_record["image_sha256"]
    assert record["sha256_matches_build_record"]
    assert {scenario["scenario"] for scenario in record["scenarios"]} == set(
        candidate_boot_test.SCENARIOS
    )
    for scenario in record["scenarios"]:
        for result in scenario["boots"]:
            assert (ROOT / RECORD.parent / result["serial_log"]).is_file()


@pytest.mark.skipif(not RECORD.is_file(), reason="no candidate boot test has been recorded yet")
def test_the_recorded_run_is_cited_where_the_claims_are_made():
    plan = PLAN.read_text(encoding="utf-8")
    tasks = TASKS.read_text(encoding="utf-8")

    assert "measurements/wp1-os-image-candidate-boot-test" in plan
    assert "candidate_boot_test.py" in plan
    # The row this run exists to close must not still be listed as open work.
    assert "os-image-candidate-boot-test" in tasks
