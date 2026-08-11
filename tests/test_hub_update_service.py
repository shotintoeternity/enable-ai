"""The update service that runs on a hub, and the bundle builder that feeds it.

The install itself needs a block device and a booted hub, so what is tested here is everything
that decides what the install will do: which slot it picks, which device it writes to, which
media it refuses to touch, what state it stages, and -- with a real key and real openssl -- that
a bundle this project builds is one this project's validator accepts.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


hub_update_service = _load("hub_update_service", "scripts/hub_update_service.py")
build_update_bundle = _load("build_update_bundle", "scripts/build_update_bundle.py")
validate_update_bundle = _load("validate_update_bundle", "scripts/validate_update_bundle.py")
hub_firstboot_health = _load("hub_firstboot_health", "scripts/hub_firstboot_health.py")
build_os_image_artifact = _load("build_os_image_artifact", "scripts/build_os_image_artifact.py")

needs_openssl = pytest.mark.skipif(
    shutil.which("openssl") is None, reason="openssl is what signs and verifies a bundle"
)


# --- which slot, which device -------------------------------------------------------------------


def test_the_update_goes_into_the_slot_the_hub_is_not_running_from():
    cmdline = "BOOT_IMAGE=/vmlinuz root=LABEL=root_b ro rootflags=errors=remount-ro quiet"

    active = hub_update_service.booted_slot(cmdline)

    assert active == "b"
    assert hub_update_service.other_slot(active) == "a"


def test_a_kernel_command_line_that_names_no_slot_is_refused():
    with pytest.raises(hub_update_service.UpdateError, match="no root=LABEL"):
        hub_update_service.booted_slot("BOOT_IMAGE=/vmlinuz root=/dev/vda2 ro")


@pytest.mark.parametrize(
    "partition,disk",
    [
        ("/dev/vda2", "/dev/vda"),
        ("/dev/sda1", "/dev/sda"),
        ("/dev/nvme0n1p2", "/dev/nvme0n1"),
        ("/dev/mmcblk0p1", "/dev/mmcblk0"),
    ],
)
def test_the_disk_the_hub_boots_from_is_recognised_from_its_partition(partition, disk):
    assert hub_update_service.base_device(partition) == disk


def test_the_media_scan_never_offers_the_disk_the_hub_is_running_from(monkeypatch):
    # Mounting and reading the hub's own root slot as if it were a USB stick would at best find
    # nothing and at worst install a hub's own root back over its other slot.
    listing = "vda disk\nvda1 part\nvda2 part\nvda3 part\nvdb disk\nvdb1 part\n"
    monkeypatch.setattr(
        hub_update_service,
        "_run",
        lambda command, check=True: type("R", (), {"stdout": listing, "returncode": 0})(),
    )

    devices = hub_update_service.candidate_devices(exclude="/dev/vda")

    assert devices == ["/dev/vdb", "/dev/vdb1"]


def test_the_root_device_is_read_out_of_the_mount_table():
    mountinfo = (
        "23 1 254:2 / / ro,relatime shared:1 - ext4 /dev/vda2 ro,errors=remount-ro\n"
        "24 23 254:4 / /state rw,relatime shared:2 - ext4 /dev/vda4 rw\n"
    )

    assert hub_update_service._root_source(mountinfo) == "/dev/vda2"


# --- what it stages ------------------------------------------------------------------------------


def _staged():
    return hub_update_service.staged_state(
        hub_firstboot_health,
        "a",
        "b",
        {"bundle_id": "boot-test", "version": "2026.08.11"},
        "2026-08-11T00:00:00Z",
        2,
    )


def test_the_installer_stages_the_state_the_workstation_path_stages():
    # apply_update_bundle_to_image.py has been the only thing that could stage an update. The
    # hub's own installer has to arrive at the same record, or a bundle would mean one thing
    # installed from a workstation and another installed from a stick.
    applied = json.loads(
        (ROOT / "measurements/wp1-usb-update-local-image/slot-state.json").read_text(
            encoding="utf-8"
        )
    )
    staged = _staged()

    for field in ("schema", "active", "boot_candidate", "good", "attempts_remaining"):
        assert staged[field] == applied[field]


def test_the_staged_candidate_reaches_the_bootloader_not_just_the_record():
    # A record with no matching environment block stages an update no reboot would select.
    block = hub_firstboot_health.grub_environment_block(
        hub_firstboot_health.grub_environment(_staged())
    )

    assert block == build_os_image_artifact.grub_environment_block(
        build_os_image_artifact.grub_environment(_staged())
    )
    assert b"boot_candidate=b" in block
    assert b"attempts_b=2" in block


def test_the_attempt_budget_cannot_exceed_what_the_bootloader_can_count_down_from():
    # GRUB decrements with a comparison ladder with a fixed ceiling. A larger budget clamps to
    # zero there, which would roll the candidate back on its first boot instead of its third.
    assert _staged()["attempts_remaining"]["b"] <= build_os_image_artifact.MAX_BOOT_ATTEMPTS


# --- a bundle this project builds is one this project accepts -------------------------------------


@pytest.fixture
def signing_key(tmp_path):
    private = tmp_path / "update-signing.key"
    public = tmp_path / "update-signing.pub"
    subprocess.run(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(private)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
        check=True,
        capture_output=True,
    )
    return private, public


@needs_openssl
def test_a_built_bundle_validates_against_the_key_that_signed_it(tmp_path, signing_key):
    private, public = signing_key
    root_image = tmp_path / "root.img"
    root_image.write_bytes(b"a fake root filesystem" * 1000)

    args = build_update_bundle.parse_args(
        [
            "--root-image", str(root_image),
            "--bundle-id", "enable-ai-hub-os-test",
            "--version", "2026.08.11-test",
            "--architecture", "arm64",
            "--private-key", str(private),
            "--public-key", str(public),
            "--output-dir", str(tmp_path / "out"),
            "--built-at", "2026-08-11T00:00:00Z",
        ]
    )
    bundle_root, manifest, origin, validation = build_update_bundle.build_bundle(args)

    assert validation["signatures_checked"]
    assert manifest["schema"] == validate_update_bundle.SCHEMA
    assert origin["sha256"] == manifest["artifacts"][0]["sha256"]
    assert (bundle_root / "signatures/root.img.sig").is_file()
    assert (bundle_root / "signatures/manifest.json.sig").is_file()


@needs_openssl
def test_a_bundle_signed_by_another_key_is_refused(tmp_path, signing_key):
    private, _ = signing_key
    other = tmp_path / "other.key"
    other_public = tmp_path / "other.pub"
    subprocess.run(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(other)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["openssl", "pkey", "-in", str(other), "-pubout", "-out", str(other_public)],
        check=True,
        capture_output=True,
    )
    root_image = tmp_path / "root.img"
    root_image.write_bytes(b"a fake root filesystem")
    args = build_update_bundle.parse_args(
        [
            "--root-image", str(root_image),
            "--bundle-id", "id", "--version", "1", "--architecture", "arm64",
            "--private-key", str(private),
            "--output-dir", str(tmp_path / "out"),
        ]
    )
    bundle_root, _, _, _ = build_update_bundle.build_bundle(args)

    with pytest.raises(validate_update_bundle.BundleError, match="signature verification failed"):
        validate_update_bundle.validate_bundle(bundle_root, "arm64", other_public)


@needs_openssl
def test_a_tampered_root_artifact_is_caught_before_any_signature_is_checked(tmp_path, signing_key):
    private, public = signing_key
    root_image = tmp_path / "root.img"
    root_image.write_bytes(b"the original root filesystem")
    args = build_update_bundle.parse_args(
        [
            "--root-image", str(root_image),
            "--bundle-id", "id", "--version", "1", "--architecture", "arm64",
            "--private-key", str(private),
            "--output-dir", str(tmp_path / "out"),
        ]
    )
    bundle_root, _, _, _ = build_update_bundle.build_bundle(args)
    (bundle_root / "root.img").write_bytes(b"something else entirely")

    with pytest.raises(validate_update_bundle.BundleError, match="sha256 mismatch"):
        validate_update_bundle.validate_bundle(bundle_root, "arm64", public)


# --- the artifact is bigger than the machine that checks it ---------------------------------------


def test_artifacts_are_hashed_without_being_read_into_memory(tmp_path):
    # A root artifact is a whole root filesystem; the hub validating it has 2 GiB of RAM. The
    # validator used to read the artifact whole to hash it, which fails on the only hardware
    # this is for.
    source = ROOT / "scripts/validate_update_bundle.py"
    text = source.read_text(encoding="utf-8")

    assert "_sha256_artifact(bundle, artifact[" in text
    assert "read_bytes(artifact[" not in text

    payload = b"x" * (validate_update_bundle.HASH_CHUNK * 2 + 17)
    artifact = tmp_path / "root.img"
    artifact.write_bytes(payload)
    import hashlib

    with validate_update_bundle.DirectoryBundle(tmp_path).open("root.img") as handle:
        assert validate_update_bundle._sha256_stream(handle) == hashlib.sha256(payload).hexdigest()


def test_the_root_slot_is_lifted_from_the_image_at_the_offset_the_build_recorded(tmp_path):
    record = tmp_path / "build-record.json"
    record.write_text(
        json.dumps(
            {"partitions": [
                {"name": "boot", "start_mib": 1, "size_mib": 1},
                {"name": "root_a", "start_mib": 2, "size_mib": 1},
            ]}
        ),
        encoding="utf-8",
    )
    image = tmp_path / "hub.img"
    image.write_bytes(b"\x00" * (2 * 1024 * 1024) + b"R" * (1024 * 1024))

    extracted = tmp_path / "root.img"
    result = build_update_bundle.extract_root_artifact(image, record, "a", extracted)

    assert result["bytes"] == 1024 * 1024
    assert extracted.read_bytes() == b"R" * (1024 * 1024)


# --- what the image carries ----------------------------------------------------------------------


def test_the_image_installs_the_update_service_and_the_validator_it_imports(tmp_path):
    rootfs = tmp_path / "rootfs"

    build_os_image_artifact._write_os_files(
        rootfs, "2026.08.11", "-----BEGIN PUBLIC KEY-----\nZmFrZQ==\n-----END PUBLIC KEY-----\n"
    )

    updater = rootfs / build_os_image_artifact.UPDATE_SERVICE_PATH
    validator = rootfs / build_os_image_artifact.UPDATE_VALIDATOR_PATH
    assert updater.stat().st_mode & 0o111
    assert updater.read_bytes() == (ROOT / "scripts/hub_update_service.py").read_bytes()
    assert validator.read_bytes() == (ROOT / "scripts/validate_update_bundle.py").read_bytes()
    # The installer looks for both at the paths the build puts them at.
    assert hub_update_service.VALIDATOR == "/" + build_os_image_artifact.UPDATE_VALIDATOR_PATH
    assert hub_update_service.PUBLIC_KEY == "/" + build_os_image_artifact.UPDATE_PUBLIC_KEY_PATH


def test_an_image_with_no_trusted_key_is_not_built(tmp_path):
    with pytest.raises(build_os_image_artifact.BuildError, match="trusts no key"):
        build_os_image_artifact._write_os_files(tmp_path / "rootfs", "2026.08.11")


def test_a_private_key_offered_as_the_trusted_key_is_refused(tmp_path):
    private = tmp_path / "key.pem"
    private.write_text("-----BEGIN PRIVATE KEY-----\nZmFrZQ==\n-----END PRIVATE KEY-----\n")
    args = argparse_namespace(update_public_key_file=str(private))

    with pytest.raises(build_os_image_artifact.BuildError, match="public half"):
        build_os_image_artifact.update_public_key(args)


def argparse_namespace(**fields):
    import argparse

    return argparse.Namespace(**fields)


def test_the_image_installs_openssl_because_the_validator_shells_out_to_it():
    script = (ROOT / "scripts/build_os_image_artifact.py").read_text(encoding="utf-8")
    validator = (ROOT / "scripts/validate_update_bundle.py").read_text(encoding="utf-8")

    assert '"openssl",' in script
    assert '"openssl",' in validator
