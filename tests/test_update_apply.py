from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/OS_IMAGE.md"
SCRIPT = ROOT / "scripts/apply_update_bundle_to_image.py"

SPEC = importlib.util.spec_from_file_location("apply_update_bundle_to_image", SCRIPT)
apply_update_bundle_to_image = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(apply_update_bundle_to_image)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _write_build_record(path):
    record = {
        "schema": "enable-ai/os-image-build/1",
        "partitions": [
            {"name": "boot", "start_mib": 0, "size_mib": 1},
            {"name": "root_a", "start_mib": 1, "size_mib": 1},
            {"name": "root_b", "start_mib": 2, "size_mib": 1},
            {"name": "state", "start_mib": 3, "size_mib": 1},
        ],
    }
    path.write_text(json.dumps(record), encoding="utf-8")


def _write_bundle(root, *, root_payload=b"new root filesystem image"):
    files = {
        "root.img": root_payload,
        "boot/vmlinuz": b"kernel",
        "boot/initrd.img": b"initramfs",
        "signatures/manifest.json.sig": b"manifest signature placeholder",
        "signatures/root.img.sig": b"root signature placeholder",
        "signatures/boot/vmlinuz.sig": b"kernel signature placeholder",
        "signatures/boot/initrd.img.sig": b"initrd signature placeholder",
    }
    manifest = {
        "schema": "enable-ai/os-update-manifest/1",
        "bundle_id": "enable-ai-hub-os-2026.08.10",
        "version": "2026.08.10",
        "architecture": "arm64",
        "state_schema_min": "enable-ai/os-slot-state/1",
        "manifest_signature": "signatures/manifest.json.sig",
        "artifacts": [
            {
                "role": "root",
                "path": "root.img",
                "sha256": _sha256(root_payload),
                "signature": "signatures/root.img.sig",
            },
            {
                "role": "kernel",
                "path": "boot/vmlinuz",
                "sha256": _sha256(files["boot/vmlinuz"]),
                "signature": "signatures/boot/vmlinuz.sig",
            },
            {
                "role": "initramfs",
                "path": "boot/initrd.img",
                "sha256": _sha256(files["boot/initrd.img"]),
                "signature": "signatures/boot/initrd.img.sig",
            },
        ],
        "health_checks": ["root-mounted-read-only", "local-api-starts"],
    }
    files["manifest.json"] = json.dumps(manifest, sort_keys=True).encode("utf-8")
    for relative, data in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return manifest


def _args(**overrides):
    values = {
        "image": None,
        "bundle": None,
        "architecture": "arm64",
        "public_key": None,
        "build_record": None,
        "active_slot": "a",
        "applied_at": "2026-08-09T00:00:00Z",
        "slot_state_out": None,
        "grubenv_out": None,
        "output_log": None,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def test_update_apply_writes_root_artifact_to_inactive_slot(tmp_path):
    image = tmp_path / "hub.img"
    image.write_bytes(b"\0" * (4 * 1024 * 1024))
    build_record = tmp_path / "build.json"
    _write_build_record(build_record)
    bundle = tmp_path / "enable-ai-update"
    manifest = _write_bundle(bundle)
    log_path = tmp_path / "apply-log.json"
    state_path = tmp_path / "slot-state.json"

    result = apply_update_bundle_to_image.apply_update(
        _args(
            image=image,
            bundle=bundle,
            build_record=build_record,
            output_log=log_path,
            slot_state_out=state_path,
        ),
        argv=["--image", str(image), "--bundle", str(bundle)],
    )

    with image.open("rb") as updated:
        updated.seek(2 * 1024 * 1024)
        assert updated.read(len(b"new root filesystem image")) == b"new root filesystem image"

    assert result["status"] == "installed-waiting-for-reboot"
    assert result["bundle"]["bundle_id"] == manifest["bundle_id"]
    assert result["target"]["target_slot"] == "b"
    assert result["staged_slot_state"]["boot_candidate"] == "b"
    assert result["staged_slot_state"]["attempts_remaining"]["b"] == 2
    assert result["slot_state_written_to_image"] is False
    assert json.loads(log_path.read_text(encoding="utf-8"))["schema"] == result["schema"]
    assert json.loads(state_path.read_text(encoding="utf-8"))["last_update"]["status"] == "installed"


def test_update_apply_rejects_oversized_root_before_writing(tmp_path):
    image = tmp_path / "hub.img"
    image.write_bytes(b"\0" * (4 * 1024 * 1024))
    marker = b"existing-slot-b"
    with image.open("r+b") as target:
        target.seek(2 * 1024 * 1024)
        target.write(marker)

    build_record = tmp_path / "build.json"
    _write_build_record(build_record)
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle, root_payload=b"x" * ((1024 * 1024) + 1))

    try:
        apply_update_bundle_to_image.apply_update(
            _args(image=image, bundle=bundle, build_record=build_record)
        )
    except apply_update_bundle_to_image.UpdateApplyError as exc:
        assert "larger than root_b slot size" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("oversized root image was applied")

    with image.open("rb") as unchanged:
        unchanged.seek(2 * 1024 * 1024)
        assert unchanged.read(len(marker)) == marker


def test_wp1_update_apply_task_is_recorded_with_command_log():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "- [x] WP1: Apply a signed USB update bundle to a local image" in tasks
    assert "scripts/apply_update_bundle_to_image.py" in tasks
    assert "measurements/wp1-usb-update-local-image/apply-log.json" in tasks
    assert "scripts/apply_update_bundle_to_image.py" in doc
    assert "measurements/wp1-usb-update-local-image/apply-log.json" in doc
