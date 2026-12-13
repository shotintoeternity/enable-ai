"""Apply a validated Village Well USB update bundle to a local disk image.

This is the first local installer proof for WP1. It validates the same bundle format accepted
from USB media, writes the root artifact into the inactive root slot in a local image, and
records the staged slot state that the bootloader/userspace integration must persist on a real
hub.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_os_image_artifact
import validate_update_bundle


SCHEMA = "enable-ai/os-update-apply-log/1"
STATE_SCHEMA = "enable-ai/os-slot-state/1"
MIB = 1024 * 1024
COPY_CHUNK = 1024 * 1024


class UpdateApplyError(RuntimeError):
    """The update could not be applied to the local image."""


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(COPY_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _partition_layout(build_record=None):
    if build_record:
        record = _load_json(build_record)
        partitions = record.get("partitions")
        if not isinstance(partitions, list):
            raise UpdateApplyError("build record has no partition list")
        return partitions
    return build_os_image_artifact.PARTITIONS


def _partition_by_name(partitions, name):
    for partition in partitions:
        if partition.get("name") == name:
            return partition
    raise UpdateApplyError(f"image layout has no {name} partition")


def _slot_name(active_slot):
    if active_slot not in {"a", "b"}:
        raise UpdateApplyError("active slot must be 'a' or 'b'")
    return "b" if active_slot == "a" else "a"


def _read_valid_manifest(bundle_path, architecture=None, public_key=None):
    validation = validate_update_bundle.validate_bundle(bundle_path, architecture, public_key)
    bundle = validate_update_bundle._load_bundle(bundle_path)
    manifest = json.loads(bundle.read_bytes("manifest.json").decode("utf-8"))
    artifacts = validate_update_bundle._artifact_records(manifest)
    root_artifacts = [artifact for artifact in artifacts if artifact["role"] == "root"]
    if len(root_artifacts) != 1:
        raise UpdateApplyError("bundle must contain exactly one root artifact")
    return bundle, manifest, root_artifacts[0], validation


def _copy_bundle_file_to_image(bundle, artifact_path, image_path, offset):
    digest = hashlib.sha256()
    copied = 0
    with bundle.open(artifact_path) as source, Path(image_path).open("r+b") as image:
        image.seek(offset)
        while True:
            chunk = source.read(COPY_CHUNK)
            if not chunk:
                break
            image.write(chunk)
            digest.update(chunk)
            copied += len(chunk)
    return copied, digest.hexdigest()


def _staged_slot_state(active_slot, target_slot, manifest, applied_at):
    attempts_remaining = {"a": 0, "b": 0}
    attempts_remaining[target_slot] = 2
    return {
        "schema": STATE_SCHEMA,
        "active": active_slot,
        "boot_candidate": target_slot,
        "good": {"a": active_slot == "a", "b": active_slot == "b"},
        "attempts_remaining": attempts_remaining,
        "last_update": {
            "bundle_id": manifest["bundle_id"],
            "version": manifest["version"],
            "target_slot": target_slot,
            "status": "installed",
            "applied_at": applied_at,
        },
    }


def _command(argv):
    if argv is None:
        argv = sys.argv[1:]
    return "python3 scripts/apply_update_bundle_to_image.py " + " ".join(
        shlex.quote(str(part)) for part in argv
    )


def apply_update(args, argv=None):
    image = Path(args.image)
    if not image.is_file():
        raise UpdateApplyError(f"image does not exist: {image}")

    active_slot = args.active_slot
    target_slot = _slot_name(active_slot)
    target_partition_name = f"root_{target_slot}"
    partitions = _partition_layout(args.build_record)
    partition = _partition_by_name(partitions, target_partition_name)
    offset = int(partition["start_mib"]) * MIB
    slot_size = int(partition["size_mib"]) * MIB

    bundle, manifest, root_artifact, validation = _read_valid_manifest(
        args.bundle, args.architecture, args.public_key
    )
    root_size = bundle.size(root_artifact["path"])
    if root_size > slot_size:
        raise UpdateApplyError(
            f"root artifact is {root_size} bytes, larger than {target_partition_name} "
            f"slot size {slot_size}"
        )

    applied_at = args.applied_at or _now()
    image_before = _sha256_file(image)
    command_log = [
        {
            "step": "validate-bundle",
            "status": "passed",
            "bundle": str(args.bundle),
            "architecture": args.architecture,
            "signatures_checked": validation["signatures_checked"],
        },
        {
            "step": "select-inactive-slot",
            "status": "passed",
            "active_slot": active_slot,
            "target_slot": target_slot,
            "partition": target_partition_name,
        },
    ]

    copied, copied_sha = _copy_bundle_file_to_image(bundle, root_artifact["path"], image, offset)
    if copied != root_size or copied_sha != root_artifact["sha256"]:
        raise UpdateApplyError("root artifact changed while being copied")
    command_log.append(
        {
            "step": "write-root-artifact",
            "status": "passed",
            "path": root_artifact["path"],
            "offset_bytes": offset,
            "bytes_written": copied,
            "sha256": copied_sha,
        }
    )

    state = _staged_slot_state(active_slot, target_slot, manifest, applied_at)
    if args.slot_state_out:
        state_path = Path(args.slot_state_out)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        state_written_to = str(state_path)
    else:
        state_written_to = None
    command_log.append(
        {
            "step": "stage-slot-state",
            "status": "passed",
            "written_to_image": False,
            "sidecar": state_written_to,
        }
    )

    # The candidate is not staged until the bootloader knows about it. GRUB reads the environment
    # block on the ESP, not the JSON record, so an installer that writes only the record stages an
    # update no reboot would ever select. Both come from one projection function, so they cannot
    # describe different candidates.
    environment = build_os_image_artifact.grub_environment(state)
    block = build_os_image_artifact.grub_environment_block(environment)
    if args.grubenv_out:
        grubenv_path = Path(args.grubenv_out)
        grubenv_path.parent.mkdir(parents=True, exist_ok=True)
        grubenv_path.write_bytes(block)
        grubenv_written_to = str(grubenv_path)
    else:
        grubenv_written_to = None
    command_log.append(
        {
            "step": "stage-environment-block",
            "status": "passed",
            "written_to_image": False,
            "sidecar": grubenv_written_to,
            "bytes": len(block),
            "environment": environment,
        }
    )

    image_after = _sha256_file(image)
    result = {
        "schema": SCHEMA,
        "status": "installed-waiting-for-reboot",
        "applied_at": applied_at,
        "command": _command(argv),
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "image": {
            "path": str(image),
            "sha256_before": image_before,
            "sha256_after": image_after,
            "size_bytes": image.stat().st_size,
        },
        "bundle": {
            "path": str(args.bundle),
            "bundle_id": manifest["bundle_id"],
            "version": manifest["version"],
            "architecture": manifest["architecture"],
            "root_artifact": root_artifact["path"],
            "root_sha256": root_artifact["sha256"],
            "root_size_bytes": root_size,
            "signatures_checked": validation["signatures_checked"],
        },
        "target": {
            "active_slot": active_slot,
            "target_slot": target_slot,
            "partition": target_partition_name,
            "offset_bytes": offset,
            "slot_size_bytes": slot_size,
        },
        "staged_slot_state": state,
        "staged_grub_environment": environment,
        "slot_state_written_to_image": False,
        "grub_environment_written_to_image": False,
        "command_log": command_log,
    }

    if args.output_log:
        output_log = Path(args.output_log)
        output_log.parent.mkdir(parents=True, exist_ok=True)
        output_log.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="local disk image to update")
    parser.add_argument("--bundle", required=True, help="validated USB bundle directory or tar")
    parser.add_argument("--architecture", help="reject bundles for a different architecture")
    parser.add_argument("--public-key", help="OpenSSL public key for detached signatures")
    parser.add_argument("--build-record", help="image build record containing the partition layout")
    parser.add_argument("--active-slot", choices=("a", "b"), default="a")
    parser.add_argument("--applied-at", help="fixed timestamp for reproducible proof logs")
    parser.add_argument("--slot-state-out", help="write staged slot state sidecar JSON")
    parser.add_argument(
        "--grubenv-out",
        help="write the staged GRUB environment block, the bootloader's copy of that state",
    )
    parser.add_argument("--output-log", help="write installer command log JSON")
    args = parser.parse_args(argv)

    try:
        result = apply_update(args, argv)
    except (
        UpdateApplyError,
        validate_update_bundle.BundleError,
        OSError,
        json.JSONDecodeError,
    ) as exc:
        print(f"update apply failed: {exc}", file=sys.stderr)
        return 1

    if args.output_log:
        print(f"applied update bundle: {result['bundle']['bundle_id']} -> slot {result['target']['target_slot']}")
    else:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
