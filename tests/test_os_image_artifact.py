from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest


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


SIGNING_KEY = "-----BEGIN PUBLIC KEY-----\nZmFrZQ==\n-----END PUBLIC KEY-----\n"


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

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    assert (rootfs / "state").is_dir()
    assert (rootfs / "library").is_dir()
    fstab = (rootfs / "etc/fstab").read_text(encoding="utf-8")
    assert "LABEL=state /state ext4 rw,nofail,x-systemd.before=local-fs.target 0 2" in fstab
    assert "LABEL=library /library ext4 rw,nofail,x-systemd.before=local-fs.target 0 2" in fstab
    # Nothing in the image names its own root slot, so the same bytes are correct in either one.
    assert "root_a" not in fstab and "root_b" not in fstab
    health = rootfs / "usr/local/sbin/enable-ai-firstboot-health"
    assert health.stat().st_mode & 0o111
    enabled = rootfs / "etc/systemd/system/multi-user.target.wants/enable-ai-firstboot-health.service"
    assert enabled.is_symlink()
    assert enabled.readlink() == Path("../enable-ai-firstboot-health.service")


def test_a_failed_data_mount_reaches_the_health_check_instead_of_emergency_mode(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    fstab = (rootfs / "etc/fstab").read_text(encoding="utf-8")
    # The root slot is not in fstab at all -- a root that will not mount is the bootloader's
    # problem, and naming it here would name a slot. It is mounted by the initramfs from the
    # kernel command line, which carries the same options the fstab entry used to.
    assert " / " not in fstab
    for line in fstab.splitlines():
        if not line:
            continue
        options = line.split()[3]
        assert "nofail" in options, line
        # nofail alone unorders the mount from local-fs.target, which would let the health
        # check run before the mount was even attempted.
        assert "x-systemd.before=local-fs.target" in options, line

    # Every mount point exists in the read-only root, so testing for the directory passes on an
    # unmounted hub. The health check reads /proc/self/mountinfo instead; what it does with a
    # failure is pinned in tests/test_firstboot_health.py.
    health = (rootfs / "usr/local/sbin/enable-ai-firstboot-health").read_text(encoding="utf-8")
    assert "proc/self/mountinfo" in health
    assert 'REQUIRED_MOUNTS = ("/boot/efi", "/state", "/library")' in health


APPLY_SPEC = importlib.util.spec_from_file_location(
    "apply_update_bundle_to_image", ROOT / "scripts/apply_update_bundle_to_image.py"
)
apply_update_bundle_to_image = importlib.util.module_from_spec(APPLY_SPEC)
assert APPLY_SPEC.loader is not None
APPLY_SPEC.loader.exec_module(apply_update_bundle_to_image)


def _config(architecture="arm64"):
    return build_os_image_artifact.grub_config(
        "vmlinuz-6.1.0-50-arm64", "initrd.img-6.1.0-50-arm64", architecture
    )


def test_grub_environment_block_is_the_fixed_size_grub_rewrites_in_place():
    block = build_os_image_artifact.grub_environment_block(
        build_os_image_artifact.grub_environment(build_os_image_artifact.initial_slot_state())
    )

    assert len(block) == 1024
    assert block.startswith(b"# GRUB Environment Block\n")
    assert block.rstrip(b"#").endswith(b"\n")
    text = block.decode("ascii")
    assert "active_slot=a" in text
    assert "boot_candidate=\n" in text
    assert "attempts_a=0" in text and "attempts_b=0" in text


def test_grub_environment_block_refuses_to_overflow():
    oversized = {f"key_{index}": "x" * 32 for index in range(64)}

    with pytest.raises(build_os_image_artifact.BuildError, match="1024-byte"):
        build_os_image_artifact.grub_environment_block(oversized)


def test_grub_environment_mirrors_the_state_the_installer_stages():
    # The bootloader and the JSON record are two views of one state. This is the seam where
    # they could drift, so it is pinned against the installer's own staged state.
    staged = apply_update_bundle_to_image._staged_slot_state(
        "a",
        "b",
        {"bundle_id": "id", "version": "1", "target_slot": "b"},
        "2026-08-09T00:00:00Z",
    )

    environment = build_os_image_artifact.grub_environment(staged)

    assert environment["active_slot"] == "a"
    assert environment["boot_candidate"] == "b"
    assert environment["attempts_b"] == "2"
    assert environment["attempts_a"] == "0"
    # GRUB decrements with a comparison ladder, so a staged counter above its ceiling would
    # silently clamp to zero and roll back on the candidate's first boot.
    assert staged["attempts_remaining"]["b"] <= build_os_image_artifact.MAX_BOOT_ATTEMPTS


def test_grub_config_boots_either_slot():
    config = _config()

    assert "menuentry 'Enable AI Hub OS root A' --id slot_a {" in config
    assert "menuentry 'Enable AI Hub OS root B' --id slot_b {" in config
    assert "search --no-floppy --label root_b --set=root" in config
    assert "linux /vmlinuz root=LABEL=root_b ro rootflags=errors=remount-ro quiet " in config
    assert 'set default="slot_$selected"' in config


def test_every_kernel_entry_carries_the_root_mount_options_fstab_used_to():
    # The `/` line left fstab so that one artifact is correct in either slot. The options it
    # carried have to go somewhere, or a rebuild quietly downgrades a filesystem error from
    # remount-read-only to whatever mkfs.ext4 defaulted to.
    for architecture in ("arm64", "x86_64"):
        entries = [
            line.strip()
            for line in _config(architecture).splitlines()
            if line.strip().startswith("linux ")
        ]

        assert len(entries) == 4
        for entry in entries:
            assert " ro rootflags=errors=remount-ro " in entry, entry


def test_grub_config_reads_its_environment_from_the_esp_not_the_memdisk():
    config = _config()

    # grub-mkstandalone puts this config in a memdisk, so $prefix cannot hold writable state.
    assert "insmod loadenv" in config
    assert "insmod fat" in config
    assert "search --no-floppy --label EAIBOOT --set=envdev" in config
    assert "load_env --file ($envdev)/grubenv" in config
    commands = [line for line in config.splitlines() if not line.strip().startswith("#")]
    assert not [line for line in commands if "$prefix" in line]


def test_grub_config_charges_a_boot_attempt_before_the_kernel_starts():
    config = _config()

    saves = config.index("save_env --file ($envdev)/grubenv attempts_a")
    assert saves < config.index("linux /")
    assert "set selected=a" in config and "set selected=b" in config


def test_grub_config_rolls_back_a_candidate_that_used_every_attempt():
    config = _config()

    for slot in ("a", "b"):
        exhausted = config.index(f'if [ "$attempts_{slot}" = "0" ]; then')
        cleared = config.index("set boot_candidate=\n", exhausted)
        assert cleared > exhausted
        assert "save_env --file ($envdev)/grubenv boot_candidate" in config[exhausted:]


def test_decrement_ladder_covers_every_countable_attempt():
    ladder = "\n".join(build_os_image_artifact._decrement_ladder("attempts_a", ""))

    for value in range(2, build_os_image_artifact.MAX_BOOT_ATTEMPTS + 1):
        assert f'[ "$attempts_a" = "{value}" ]; then\n  set attempts_a={value - 1}' in ladder
    # Anything else, including a counter above the ceiling, fails toward rollback.
    assert ladder.endswith("else\n  set attempts_a=0\nfi")


# --- the local maintenance console -------------------------------------------------------------


def test_every_kernel_entry_puts_a_console_on_the_serial_port_and_the_screen():
    for architecture, device in (("arm64", "ttyAMA0"), ("x86_64", "ttyS0"), ("amd64", "ttyS0")):
        config = _config(architecture)
        entries = [line.strip() for line in config.splitlines() if line.strip().startswith("linux ")]

        assert len(entries) == 4  # two slots, each with a symlink entry and a filename fallback
        for entry in entries:
            # The serial console comes last, so it owns /dev/console: that is the one
            # systemd-getty-generator turns into a login prompt on a headless hub.
            assert entry.endswith(f"console=tty1 console={device},115200"), entry


def test_an_architecture_with_no_known_serial_console_is_refused():
    with pytest.raises(build_os_image_artifact.BuildError, match="serial console"):
        build_os_image_artifact.grub_config("vmlinuz", "initrd.img", "riscv64")


def test_the_root_account_is_given_a_password_the_emergency_prompt_accepts():
    # The line debootstrap leaves behind: `*` is not a hash, so no password matches it, and
    # sulogin reports "the root account is locked" -- what the boot test recorded.
    debootstrapped = "root:*:20668:0:99999:7:::\ndaemon:*:20668:0:99999:7:::\n"

    shadow = build_os_image_artifact.set_root_password(debootstrapped, "$6$abcdefgh$hashhash")

    assert shadow.splitlines()[0] == "root:$6$abcdefgh$hashhash:20668:0:99999:7:::"
    # Only root's field changes; every other account keeps the lock debootstrap gave it.
    assert shadow.splitlines()[1] == "daemon:*:20668:0:99999:7:::"
    assert shadow.endswith("\n")


def test_a_plaintext_password_is_refused_rather_than_written_as_a_hash():
    # /etc/shadow would accept this, and then match nothing the operator ever types.
    with pytest.raises(build_os_image_artifact.BuildError, match="not a plaintext password"):
        build_os_image_artifact.set_root_password("root:*:20668:0:99999:7:::\n", "hunter2")


def test_a_hash_that_would_corrupt_the_shadow_line_is_refused():
    with pytest.raises(build_os_image_artifact.BuildError, match="/etc/shadow cannot hold"):
        build_os_image_artifact.set_root_password(
            "root:*:20668:0:99999:7:::\n", "$6$salt$hash:0:0"
        )


def test_a_rootfs_with_no_root_entry_is_refused():
    with pytest.raises(build_os_image_artifact.BuildError, match="no root entry"):
        build_os_image_artifact.set_root_password("daemon:*:20668:0:99999:7:::\n", "$y$j9T$s$h")


def test_the_build_refuses_to_produce_an_image_nobody_can_log_into():
    parser_args = argparse.Namespace(root_password_hash=None, root_password_hash_file=None)

    with pytest.raises(build_os_image_artifact.BuildError, match="unrecoverable"):
        build_os_image_artifact.root_password_hash(parser_args)


def test_the_credential_can_be_read_from_a_file_so_it_stays_out_of_ps(tmp_path):
    hash_file = tmp_path / "root-password-hash"
    hash_file.write_text("$y$j9T$salt$hash\n", encoding="utf-8")

    value = build_os_image_artifact.root_password_hash(
        argparse.Namespace(root_password_hash=None, root_password_hash_file=str(hash_file))
    )

    assert value == "$y$j9T$salt$hash"


def test_the_image_enables_a_getty_on_the_screen_it_boots_on(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    # Debian's getty.target.wants ships getty-static.service, which starts tty2-tty6 only, and
    # the preset that would enable getty@tty1 does not run in a debootstrap chroot.
    link = rootfs / "etc/systemd/system/getty.target.wants/getty@tty1.service"
    assert link.is_symlink()
    assert str(link.readlink()) == "/lib/systemd/system/getty@.service"


def test_no_login_prompt_appears_before_the_health_check_has_a_verdict(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    units = rootfs / "etc/systemd/system"
    # Both templates, because both produce a login prompt: the screen and whatever serial device
    # systemd-getty-generator invents from console=. A drop-in on the template reaches every
    # instance, so no board's device name has to be known here. Pinned exactly rather than
    # searched, because the file has to say After= and nothing stronger: a health check that
    # fails must still leave a console to find out why, which Requires= would take away.
    for template in ("getty@.service", "serial-getty@.service"):
        dropin = units / (template + ".d/10-after-enable-ai-firstboot-health.conf")
        assert dropin.is_file(), template
        assert dropin.read_text(encoding="utf-8") == (
            "[Unit]\nAfter=enable-ai-firstboot-health.service\n"
        ), template


def test_the_health_check_does_not_try_to_order_itself_before_the_gettys(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(rootfs, "2026.08.09", SIGNING_KEY)

    units_dir = rootfs / "etc/systemd/system"
    text = (units_dir / "enable-ai-firstboot-health.service").read_text(encoding="utf-8")
    # `Before=getty.target` is the same defect as `Before=multi-user.target` one step sideways:
    # it orders the check before the target, not before the gettys the target wants. The
    # ordering belongs on the getty units, which is what the test above checks.
    assert "Before=getty.target" not in text
    assert (units_dir / "getty@.service.d").is_dir()


def test_the_shadow_file_is_written_with_permissions_that_do_not_leak_the_hash(tmp_path):
    rootfs = tmp_path / "rootfs"
    (rootfs / "etc").mkdir(parents=True)
    (rootfs / "etc/shadow").write_text("root:*:20668:0:99999:7:::\n", encoding="utf-8")

    build_os_image_artifact._install_root_password(rootfs, "$6$abcdefgh$hashhash")

    shadow = rootfs / "etc/shadow"
    assert "root:$6$abcdefgh$hashhash:" in shadow.read_text(encoding="utf-8")
    assert shadow.stat().st_mode & 0o777 == 0o640


def test_the_plan_names_the_console_the_operator_gets():
    plan = build_os_image_artifact.build_plan("2026.08.09", "arm64")

    assert plan["console"]["kernel_arguments"] == "console=tty1 console=ttyAMA0,115200"
    assert plan["console"]["serial_device"] == "ttyAMA0"
    assert plan["console"]["virtual_terminal_getty"] == "getty@tty1.service"
    # A build is given a credential or it does not run; there is no default password to leak.
    assert plan["console"]["root_login"] == "root-password-hash-required"


def test_build_writes_the_config_and_the_environment_block_together(tmp_path, monkeypatch):
    monkeypatch.setattr(build_os_image_artifact, "_run", lambda *args, **kwargs: None)

    build_os_image_artifact._build_grub_efi(
        tmp_path, "arm64", "vmlinuz-6.1.0-50-arm64", "initrd.img-6.1.0-50-arm64", None
    )

    assert "menuentry 'Enable AI Hub OS root B'" in (tmp_path / "grub.cfg").read_text()
    assert len((tmp_path / "grubenv").read_bytes()) == 1024


def test_wp1_maintenance_console_is_recorded_with_the_decisions_behind_it():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "- [x] WP1: Make the local maintenance console reachable" in tasks
    assert "## Local Maintenance Console" in doc
    # The two commands an operator has to run, and the two refusals that keep a build from
    # producing a console that looks configured and accepts nothing.
    assert "openssl passwd -6" in doc
    assert "mkpasswd -m yescrypt" in doc
    assert "SYSTEMD_SULOGIN_FORCE" in doc
    assert "read-only root slot, so\n`passwd` will fail on a running hub" in doc
    # The doc's build command has to stay runnable: the credential is not optional.
    assert "--root-password-hash-file /run/enable-ai-root-hash" in doc


def test_wp1_login_prompt_race_is_recorded_as_closed_with_both_halves():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "- [x] WP1: Close the window between the login prompt and the health check" in tasks
    # The section that described the defect has to describe the fix, not still call it open.
    assert "### The login prompt can beat the health check" in doc
    assert "10-after-enable-ai-firstboot-health.conf" in doc
    assert "After=enable-ai-firstboot-health.service" in doc
    assert "slot-state.json.new.257" in doc
    assert "it is an open row in" not in doc
    # Both halves, and the reason the ordering is not on the health check's own unit.
    assert "Before=getty.target" in doc
    assert "systemctl show -p After serial-getty@ttyAMA0" in doc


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
    assert "scripts/build_os_image_artifact.py" in readme
    assert build_record["schema"] == "enable-ai/os-image-build/1"
    # The record, the doc, the README and the command log all have to name one artifact. The
    # previous image was superseded by a rebuild, and a sha256 pinned in four places is how a
    # stale one gets noticed.
    image = build_record["artifacts"]["image"]
    digest = build_record["image_sha256"]
    assert image in doc
    assert image in readme
    assert digest in doc
    assert digest in readme
    assert f"parted -s dist/{image} mklabel gpt" in BUILD_LOG.read_text(encoding="utf-8")
