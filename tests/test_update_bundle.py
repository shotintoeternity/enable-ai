from __future__ import annotations

import hashlib
import importlib.util
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
SPEC = importlib.util.spec_from_file_location(
    "validate_update_bundle", ROOT / "scripts/validate_update_bundle.py"
)
validate_update_bundle = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(validate_update_bundle)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _write_bundle(root, *, root_payload=b"root image", arch="x86_64", path="root.img"):
    files = {
        path: root_payload,
        "boot/vmlinuz": b"kernel",
        "boot/initrd.img": b"initramfs",
        "signatures/manifest.json.sig": b"manifest signature placeholder",
        "signatures/root.img.sig": b"root signature placeholder",
        "signatures/boot/vmlinuz.sig": b"kernel signature placeholder",
        "signatures/boot/initrd.img.sig": b"initrd signature placeholder",
    }
    manifest = {
        "schema": "enable-ai/os-update-manifest/1",
        "bundle_id": "enable-ai-hub-os-2026.08.07",
        "version": "2026.08.07",
        "architecture": arch,
        "state_schema_min": "enable-ai/os-slot-state/1",
        "manifest_signature": "signatures/manifest.json.sig",
        "artifacts": [
            {
                "role": "root",
                "path": path,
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


def test_valid_update_bundle_directory_records_artifacts(tmp_path):
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle)

    result = validate_update_bundle.validate_bundle(bundle, architecture="x86_64")

    assert result == {
        "schema": "enable-ai/os-update-manifest/1",
        "bundle_id": "enable-ai-hub-os-2026.08.07",
        "version": "2026.08.07",
        "architecture": "x86_64",
        "artifacts": 3,
        "signatures_checked": False,
    }


def test_update_bundle_rejects_hash_mismatch_before_install(tmp_path):
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle)
    (bundle / "root.img").write_bytes(b"tampered")

    try:
        validate_update_bundle.validate_bundle(bundle)
    except validate_update_bundle.BundleError as exc:
        assert "sha256 mismatch" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("tampered bundle passed validation")


def test_update_bundle_rejects_missing_signature(tmp_path):
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle)
    (bundle / "signatures/root.img.sig").unlink()

    try:
        validate_update_bundle.validate_bundle(bundle)
    except validate_update_bundle.BundleError as exc:
        assert "missing signature" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsigned bundle passed validation")


def test_update_bundle_rejects_wrong_architecture(tmp_path):
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle, arch="aarch64")

    try:
        validate_update_bundle.validate_bundle(bundle, architecture="x86_64")
    except validate_update_bundle.BundleError as exc:
        assert "does not match" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("wrong architecture bundle passed validation")


def test_update_bundle_rejects_path_traversal(tmp_path):
    bundle = tmp_path / "enable-ai-update"
    _write_bundle(bundle, path="../root.img")

    try:
        validate_update_bundle.validate_bundle(bundle)
    except validate_update_bundle.BundleError as exc:
        assert "unsafe bundle path" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsafe path passed validation")


def test_update_bundle_tar_uses_same_validation_path(tmp_path):
    source = tmp_path / "enable-ai-update"
    _write_bundle(source)
    tar_path = tmp_path / "enable-ai-hub-update-2026.08.07-x86_64.tar"
    with tarfile.open(tar_path, "w") as archive:
        for path in source.rglob("*"):
            archive.add(path, arcname=path.relative_to(source))

    result = validate_update_bundle.validate_bundle(tar_path, architecture="x86_64")

    assert result["bundle_id"] == "enable-ai-hub-os-2026.08.07"
    assert result["artifacts"] == 3


def test_wp1_update_bundle_task_is_marked_done_with_artifacts():
    tasks = TASKS.read_text(encoding="utf-8")

    assert "- [x] WP1: USB update package format and signature verification path" in tasks
    assert "docs/UPDATE_BUNDLES.md" in tasks
    assert "scripts/validate_update_bundle.py" in tasks
