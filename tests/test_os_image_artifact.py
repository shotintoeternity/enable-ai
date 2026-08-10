from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/OS_IMAGE.md"
README = ROOT / "README.md"
SCRIPT = ROOT / "scripts/build_os_image_artifact.py"
BUILD_RECORD = ROOT / "measurements/wp1-os-image-arm64/build-record.json"
BUILD_LOG = ROOT / "measurements/wp1-os-image-arm64/build.log"

SPEC = importlib.util.spec_from_file_location("build_os_image_artifact", SCRIPT)
build_os_image_artifact = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(build_os_image_artifact)


def test_os_image_builder_plan_matches_ab_layout():
    plan = build_os_image_artifact.build_plan("2026.08.09", "arm64")

    assert plan["schema"] == "enable-ai/os-image-build-plan/1"
    assert plan["boot"]["firmware"] == "UEFI"
    assert plan["boot"]["active_root_label"] == "root_a"
    assert [partition["name"] for partition in plan["partitions"]] == [
        "boot",
        "root_a",
        "root_b",
        "state",
        "library",
    ]
    assert plan["artifacts"]["image"] == "enable-ai-hub-os-2026.08.09-arm64.img"
    assert "debootstrap" in plan["required_tools"]
    assert "grub-mkstandalone" in plan["required_tools"]


def test_os_image_builder_plan_cli_outputs_json():
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--version",
            "2026.08.09",
            "--architecture",
            "arm64",
            "--plan-only",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )

    plan = json.loads(result.stdout)
    assert plan["schema"] == "enable-ai/os-image-build-plan/1"
    assert plan["debian_release"] == "bookworm"
    assert plan["partition_table"] == "gpt"


def test_os_image_builder_writes_boot_mount_and_health_files(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09")

    assert (rootfs / "state").is_dir()
    assert (rootfs / "library").is_dir()
    fstab = (rootfs / "etc/fstab").read_text(encoding="utf-8")
    assert "LABEL=state /state ext4 rw,nofail,x-systemd.before=local-fs.target 0 2" in fstab
    assert "LABEL=library /library ext4 rw,nofail,x-systemd.before=local-fs.target 0 2" in fstab
    health = rootfs / "usr/local/sbin/enable-ai-firstboot-health"
    assert health.stat().st_mode & 0o111
    enabled = rootfs / "etc/systemd/system/multi-user.target.wants/enable-ai-firstboot-health.service"
    assert enabled.is_symlink()
    assert enabled.readlink() == Path("../enable-ai-firstboot-health.service")


def test_a_failed_data_mount_reaches_the_health_check_instead_of_emergency_mode(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09")

    fstab = (rootfs / "etc/fstab").read_text(encoding="utf-8")
    # The root slot stays required: a root that will not mount is the bootloader's problem.
    assert "LABEL=root_a / ext4 ro,errors=remount-ro 0 1" in fstab
    for line in fstab.splitlines():
        if not line or line.split()[1] == "/":
            continue
        options = line.split()[3]
        assert "nofail" in options, line
        # nofail alone unorders the mount from local-fs.target, which would let the health
        # check run before the mount was even attempted.
        assert "x-systemd.before=local-fs.target" in options, line

    health = (rootfs / "usr/local/sbin/enable-ai-firstboot-health").read_text(encoding="utf-8")
    # Every mount point exists in the read-only root, so `test -d` passes on an unmounted hub.
    assert "test -d /state" not in health
    assert "test -d /library" not in health
    for target in ("/boot/efi", "/state", "/library"):
        assert f"mountpoint -q {target}" in health


def test_wp1_os_image_artifact_is_recorded_with_build_path():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")
    build_record = json.loads(BUILD_RECORD.read_text(encoding="utf-8"))

    assert "- [x] WP1: First ARM64 Debian image artifact" in tasks
    assert "scripts/build_os_image_artifact.py" in tasks
    assert "measurements/wp1-os-image-arm64/build-record.json" in tasks
    assert "measurements/wp1-os-image-arm64/build.log" in tasks
    assert "scripts/build_os_image_artifact.py" in doc
    assert "make os-image-plan" in doc
    assert "measurements/wp1-os-image-arm64/build-record.json" in doc
    assert "built-not-boot-tested" in doc
    assert "3de1ed956d8ac3e9c3c9e3da981f0f8a19594cc72232e2590c7a69588d3c942c" in doc
    assert "scripts/build_os_image_artifact.py" in readme
    assert build_record["schema"] == "enable-ai/os-image-build/1"
    assert build_record["image_sha256"] == "3de1ed956d8ac3e9c3c9e3da981f0f8a19594cc72232e2590c7a69588d3c942c"
    assert "parted -s dist/enable-ai-hub-os-2026.08.09-arm64.img mklabel gpt" in BUILD_LOG.read_text(
        encoding="utf-8"
    )
