from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
PLAN = ROOT / "docs/OS_IMAGE.md"
RECORD = ROOT / "measurements/wp1-os-image-boot-test/boot-test.json"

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
[  OK  ] Finished enable-ai-firstboot-health.service.
enable-ai-hub login:
"""


def test_ansi_escapes_are_stripped_before_matching():
    raw = "\x1b[2J\x1b[01;01H\x1b[0m\x1b[37m\x1b[40mGNU GRUB  version 2.06"
    assert boot_test_os_image._clean(raw) == "GNU GRUB  version 2.06"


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


def test_recorded_boot_test_reports_an_image_that_does_not_boot():
    record = json.loads(RECORD.read_text(encoding="utf-8"))

    assert record["schema"] == "enable-ai/os-image-boot-test/1"
    assert record["emulated"] is True
    assert record["sha256_matches_build_record"] is True

    runs = {run["mode"]: run for run in record["runs"]}
    assert not runs["as-built"]["booted_to_userspace"]
    assert not runs["grub-modules"]["booted_to_userspace"]
    assert runs["as-built"]["failures"]


def test_boot_test_findings_are_written_down():
    tasks = TASKS.read_text(encoding="utf-8")
    plan = PLAN.read_text(encoding="utf-8")

    assert "- [x] WP1: Boot-test the ARM64 image artifact under qemu" in tasks
    assert "scripts/boot_test_os_image.py" in tasks
    assert "make os-image-boot-test" in plan
    assert "## Boot Test Results" in plan
