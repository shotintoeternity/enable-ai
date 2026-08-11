from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
PLAN = ROOT / "docs/OS_IMAGE.md"
RECORD = ROOT / "measurements/wp1-os-image-boot-test/boot-test.json"
BUILD_RECORD = ROOT / "measurements/wp1-os-image-arm64/build-record.json"

SPEC = importlib.util.spec_from_file_location(
    "boot_test_os_image", ROOT / "scripts/boot_test_os_image.py"
)
boot_test_os_image = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(boot_test_os_image)


AS_BUILT_TRANSCRIPT = """
UEFI firmware (version edk2-stable202408-prebuilt.qemu.org)
BdsDxe: starting Boot0001 "UEFI Misc Device"
GNU GRUB  version 2.06
error: no such device: root_a.
error: file `/boot/vmlinuz-6.1.0-50-arm64' not found.
error: you need to load the kernel first.
"""

EMERGENCY_TRANSCRIPT = """
UEFI firmware (version edk2-stable202408-prebuilt.qemu.org)
GNU GRUB  version 2.06
[    0.057570] Early cacheinfo failed, ret = -2
[FAILED] Failed to mount boot-efi.mount - /boot/efi.
[FAILED] Failed to mount state.mount - /state.
You are in emergency mode.
Cannot open access to console, the root account is locked.
"""

HEALTHY_TRANSCRIPT = """
UEFI firmware (version edk2-stable202408-prebuilt.qemu.org)
GNU GRUB  version 2.06
[    0.057570] Early cacheinfo failed, ret = -2
[  OK  ] Finished enable-ai-firstboot-health.service - Enable AI first boot health mark.
enable-ai-hub login:
"""

# What a healthy boot of the fixed image actually prints. `quiet` puts systemd's status column
# in auto mode, so a boot with nothing to complain about says nothing at all between the kernel
# and the getty banner, and the health unit's verdict only appears once the console is asked.
QUIET_HEALTHY_TRANSCRIPT = """
UEFI firmware (version edk2-stable202408-prebuilt.qemu.org)
GNU GRUB  version 2.06
Booting `Enable AI Hub OS root A'
[    0.032139] Early cacheinfo failed, ret = -2

Debian GNU/Linux 12 enable-ai-hub ttyAMA0

enable-ai-hub login: root
Password:
root@enable-ai-hub:~# systemctl status --no-pager enable-ai-firstboot-health
Aug 10 23:49:48 enable-ai-hub enable-ai-firstboot-health[255]: run-health-checks: passed
"""


def test_ansi_escapes_are_stripped_before_matching():
    raw = "\x1b[2J\x1b[01;01H\x1b[0m\x1b[37m\x1b[40mGNU GRUB  version 2.06"
    assert boot_test_os_image._clean(raw) == "GNU GRUB  version 2.06"


def test_firmware_and_systemctl_escapes_are_stripped_too():
    # edk2 sets the screen mode with a private-parameter CSI, and systemctl wraps unit paths in
    # OSC-8 hyperlinks. Both land in the transcript once the console is driven and read back.
    raw = (
        "\x1b[=3hBdsDxe: loading\n"
        "Loaded: loaded (\x1b]8;;file://hub/etc/systemd/system/u.service\x07"
        "/etc/systemd/system/u.service\x1b]8;;\x07; enabled)"
    )

    assert boot_test_os_image._clean(raw) == (
        "BdsDxe: loading\nLoaded: loaded (/etc/systemd/system/u.service; enabled)"
    )


def test_as_built_failure_is_reported_as_a_bootloader_fault():
    reached, failures = boot_test_os_image._analyse(AS_BUILT_TRANSCRIPT)

    assert reached["uefi_firmware"]
    assert reached["grub_started"]
    assert not reached["kernel_started"]
    assert not reached["userspace_started"]
    assert "GRUB could not resolve the root_a filesystem label" in failures


def test_emergency_mode_counts_as_reaching_userspace_and_still_failing():
    reached, failures = boot_test_os_image._analyse(EMERGENCY_TRANSCRIPT)

    # `quiet` suppresses the usual kernel banner, so a printk timestamp has to be enough.
    assert reached["kernel_started"]
    assert reached["userspace_started"]
    assert not reached["health_unit_ran"]
    assert not reached["login_prompt"]
    assert "the state partition did not mount" in failures
    assert "systemd dropped to emergency mode instead of rolling back" in failures
    assert "the emergency shell is unreachable: the root account is locked" in failures


def test_a_healthy_boot_reaches_every_stage_with_no_faults():
    reached, failures = boot_test_os_image._analyse(HEALTHY_TRANSCRIPT)

    assert all(reached[stage] for stage, _ in boot_test_os_image.STAGES)
    assert failures == []


def test_a_quiet_healthy_boot_reaches_every_stage_too():
    reached, failures = boot_test_os_image._analyse(QUIET_HEALTHY_TRANSCRIPT)

    assert all(reached[stage] for stage, _ in boot_test_os_image.STAGES)
    assert failures == []


def test_typing_the_unit_name_is_not_evidence_that_the_unit_ran():
    # The console checks name the health unit on the command line, and the tty echoes what was
    # typed. If that counted, every driven run would report the unit ran whatever it did.
    typed = "root@enable-ai-hub:~# systemctl show -p Result enable-ai-firstboot-health\n"

    reached, _ = boot_test_os_image._analyse(typed)

    assert not reached["health_unit_ran"]


def test_a_failed_health_unit_is_recognised_through_systemd_ellipsis():
    # What the console actually printed on the candidate boot of the health-failure scenario.
    # systemd fits the unit id and the description into the console width by cutting the id, so
    # the unit's Description is never on the line whole and matching it would find nothing.
    printed = "[FAILED] Failed to start enable-ai-… Enable AI first boot health mark."

    _, failures = boot_test_os_image._analyse(printed)

    assert "the first-boot health check failed" in failures


def test_a_healthy_health_unit_is_not_mistaken_for_a_failed_one():
    printed = "[  OK  ] Finished enable-ai-firstboot-health.service - Enable AI first boot health"

    _, failures = boot_test_os_image._analyse(printed)

    assert failures == []


def test_image_must_match_the_build_record(tmp_path):
    image = tmp_path / "hub.img"
    image.write_bytes(b"not the recorded artifact")
    record = tmp_path / "build-record.json"
    record.write_text(json.dumps({"image_sha256": "0" * 64}), encoding="utf-8")

    with pytest.raises(boot_test_os_image.BootTestError, match="does not match the build record"):
        boot_test_os_image._verify_image(image, record)


def test_grub_config_loads_the_modules_the_boot_test_found_missing():
    build_script = (ROOT / "scripts/build_os_image_artifact.py").read_text(encoding="utf-8")

    assert '"insmod part_gpt"' in build_script
    assert '"insmod ext2"' in build_script


def test_every_fstab_target_has_a_mount_point_in_the_root_slot():
    build_script = (ROOT / "scripts/build_os_image_artifact.py").read_text(encoding="utf-8")

    assert '(rootfs / "state").mkdir' in build_script
    assert '(rootfs / "library").mkdir' in build_script
    assert '(rootfs / "boot/efi").mkdir' in build_script


def test_exit_status_is_the_verdict_only_where_the_command_was_chosen_for_it():
    verdict = boot_test_os_image.EXIT_STATUS
    login = {
        "checks": [
            {"command": "findmnt /state", "verdict": verdict, "exit_status": 1},
            {"command": "findmnt /library", "verdict": verdict, "exit_status": 0},
            # A oneshot that finished and left is `inactive`, which systemctl status reports as
            # exit 3. That is the healthy case, so it must not be counted as a refusal.
            {
                "command": "systemctl status",
                "verdict": boot_test_os_image.TRANSCRIPT,
                "exit_status": 3,
            },
        ]
    }

    assert [check["command"] for check in boot_test_os_image.refused_checks(login)] == [
        "findmnt /state"
    ]


def test_console_checks_prove_the_things_the_boot_flow_promises():
    commands = " ".join(command for command, _ in boot_test_os_image.CONSOLE_CHECKS)

    # The mounts whose failure is what the nofail decision and the health check exist to catch.
    for target in ("/boot/efi", "/state", "/library"):
        assert f"findmnt -no SOURCE,TARGET,OPTIONS {target}" in commands
    # The slot the bootloader selected, the record the health check wrote, and the block GRUB
    # will read next boot.
    assert "cat /proc/cmdline" in commands
    assert "/state/enable-ai/slot-state.json" in commands
    assert "/boot/efi/grubenv" in commands
    # The prompt answering these questions started after the health check, not beside it. Asked
    # of both gettys, and of the ordering systemd resolved rather than the text of a unit file.
    assert "systemctl show -p After serial-getty@ttyAMA0 | grep -q enable-ai" in commands
    assert "systemctl show -p After getty@tty1 | grep -q enable-ai" in commands


def test_the_image_to_boot_defaults_to_the_one_the_build_record_names(tmp_path):
    record = tmp_path / "build-record.json"
    record.write_text(json.dumps({"artifacts": {"image": "hub-2026.08.10-arm64.img"}}))

    assert boot_test_os_image.default_image(record).name == "hub-2026.08.10-arm64.img"


def test_a_missing_build_record_names_no_image_to_boot(tmp_path):
    with pytest.raises(boot_test_os_image.BootTestError, match="no artifact to boot"):
        boot_test_os_image.default_image(tmp_path / "absent.json")


def test_recorded_boot_test_reports_an_image_that_boots_and_can_be_logged_into():
    record = json.loads(RECORD.read_text(encoding="utf-8"))

    assert record["schema"] == "enable-ai/os-image-boot-test/1"
    assert record["emulated"] is True
    assert record["sha256_matches_build_record"] is True

    for run in record["runs"]:
        assert run["booted_to_userspace"], run["mode"]
        assert run["failures"] == [], run["mode"]
        assert run["stages_reached"]["login_prompt"], run["mode"]
        assert run["stages_reached"]["health_unit_ran"], run["mode"]
        login = run["console_login"]
        assert login["logged_in"], run["mode"]
        assert boot_test_os_image.refused_checks(login) == [], run["mode"]


def test_the_recorded_boot_test_booted_the_recorded_build():
    build = json.loads(BUILD_RECORD.read_text(encoding="utf-8"))
    record = json.loads(RECORD.read_text(encoding="utf-8"))

    assert record["image"] == build["artifacts"]["image"]
    assert record["image_sha256"] == build["image_sha256"]


def test_boot_test_findings_are_written_down():
    tasks = TASKS.read_text(encoding="utf-8")
    plan = PLAN.read_text(encoding="utf-8")

    assert "- [x] WP1: Boot-test the ARM64 image artifact under qemu" in tasks
    assert "scripts/boot_test_os_image.py" in tasks
    assert "make os-image-boot-test" in plan
    assert "## Boot Test Results" in plan
