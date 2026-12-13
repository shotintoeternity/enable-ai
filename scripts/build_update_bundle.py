"""Build and sign a Village Well OS update bundle, and optionally put it on a stick.

[`validate_update_bundle.py`](validate_update_bundle.py) says what a bundle must look like and
[`hub_update_service.py`](hub_update_service.py) installs one on a hub. Nothing made one. This
does: it takes a root filesystem image, writes the manifest and the detached signatures the
format requires, and lays the result out as the `enable-ai-update/` directory an operator sees
on removable media.

The root artifact can be named directly or lifted out of a built disk image, which is where one
actually comes from today -- ``build_os_image_artifact.py`` writes a root slot into an image
rather than emitting a loose filesystem. Given a build record, this reads the slot's offset and
length from the same partition table the builder used.

Signing is `openssl dgst -sha256 -sign`, which is what the validator's
`openssl dgst -sha256 -verify` accepts. That rules out ed25519 keys, which openssl will not
put through `dgst`; an EC P-256 or RSA key is what to generate. Everything is streamed, because
a root artifact is bigger than the RAM of the machine that has to check it.

The `--usb-image` form needs `mkfs.vfat` and `mcopy`, the same tools the image build uses, so it
runs on a Linux builder or in a container. The bundle directory itself needs neither.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import validate_update_bundle


MANIFEST_SCHEMA = "enable-ai/os-update-manifest/1"
STATE_SCHEMA = "enable-ai/os-slot-state/1"
BUNDLE_DIRECTORY = "enable-ai-update"
ROOT_ARTIFACT = "root.img"
COPY_CHUNK = 1024 * 1024
MIB = 1024 * 1024


class BundleBuildError(RuntimeError):
    """The bundle could not be built."""


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run(command):
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise BundleBuildError(f"{command[0]} failed: {detail}")
    return result


def _require_tools(tools):
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if missing:
        raise BundleBuildError(
            "missing required tools: " + ", ".join(missing) + ". Run this on a Linux builder."
        )


def _copy_stream(source, destination, length=None):
    """Copy bytes and hash them on the way past, so neither pass reads the file twice."""
    digest = hashlib.sha256()
    copied = 0
    while length is None or copied < length:
        want = COPY_CHUNK if length is None else min(COPY_CHUNK, length - copied)
        chunk = source.read(want)
        if not chunk:
            break
        destination.write(chunk)
        digest.update(chunk)
        copied += len(chunk)
    if length is not None and copied != length:
        raise BundleBuildError(f"expected {length} bytes of root artifact, read {copied}")
    return copied, digest.hexdigest()


def root_slot_extent(build_record, slot):
    """Where the root slot lives in a built image, from the build record's own partition table."""
    record = json.loads(Path(build_record).read_text(encoding="utf-8"))
    partitions = record.get("partitions")
    if not isinstance(partitions, list):
        raise BundleBuildError(f"build record has no partition list: {build_record}")
    name = "root_" + slot
    for partition in partitions:
        if partition.get("name") == name:
            return int(partition["start_mib"]) * MIB, int(partition["size_mib"]) * MIB
    raise BundleBuildError(f"build record describes no {name} partition")


def extract_root_artifact(image, build_record, slot, destination):
    """Lift one root slot out of a built disk image, hashing it as it is copied."""
    offset, length = root_slot_extent(build_record, slot)
    image = Path(image)
    if not image.is_file():
        raise BundleBuildError(f"image does not exist: {image}")
    with image.open("rb") as source, Path(destination).open("wb") as target:
        source.seek(offset)
        copied, digest = _copy_stream(source, target, length)
    return {"source_image": image.name, "slot": slot, "bytes": copied, "sha256": digest}


def _sign(private_key, payload, signature):
    Path(signature).parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-sign",
            str(private_key),
            "-out",
            str(signature),
            str(payload),
        ]
    )


def _artifact_record(role, path, digest):
    return {
        "role": role,
        "path": path,
        "sha256": digest,
        "signature": "signatures/" + path + ".sig",
    }


def build_bundle(args):
    root = Path(args.output_dir) / BUNDLE_DIRECTORY
    if root.exists():
        shutil.rmtree(root)
    (root / "signatures").mkdir(parents=True)

    artifact_path = root / ROOT_ARTIFACT
    if args.root_image:
        source = Path(args.root_image)
        if not source.is_file():
            raise BundleBuildError(f"root image does not exist: {source}")
        with source.open("rb") as handle, artifact_path.open("wb") as target:
            size, digest = _copy_stream(handle, target)
        origin = {"root_image": source.name, "bytes": size, "sha256": digest}
    else:
        origin = extract_root_artifact(
            args.from_image, args.build_record, args.from_slot, artifact_path
        )
        digest = origin["sha256"]

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "bundle_id": args.bundle_id,
        "version": args.version,
        "architecture": args.architecture,
        "state_schema_min": STATE_SCHEMA,
        "manifest_signature": "signatures/manifest.json.sig",
        "artifacts": [_artifact_record("root", ROOT_ARTIFACT, digest)],
        "built_at": args.built_at or _now(),
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # The manifest is signed last, because it is what binds the artifact hashes together: sign it
    # before the artifact hashes are final and the signature covers a manifest that no longer
    # exists.
    _sign(args.private_key, artifact_path, root / "signatures" / (ROOT_ARTIFACT + ".sig"))
    _sign(args.private_key, manifest_path, root / "signatures" / "manifest.json.sig")

    # Validate what was just built, with the public half, rather than trusting that writing it
    # correctly and reading it correctly are the same thing.
    validation = validate_update_bundle.validate_bundle(
        root, architecture=args.architecture, public_key=args.public_key
    )
    return root, manifest, origin, validation


def write_usb_image(bundle_root, image_path, extra_mib):
    """Put the bundle on a FAT32 filesystem image, the layout an operator plugs in."""
    _require_tools(("mkfs.vfat", "mcopy", "mmd"))
    bundle_root = Path(bundle_root)
    payload = sum(path.stat().st_size for path in bundle_root.rglob("*") if path.is_file())
    size_mib = payload // MIB + extra_mib
    image_path = Path(image_path)
    image_path.parent.mkdir(parents=True, exist_ok=True)
    if image_path.exists():
        image_path.unlink()
    _run(["mkfs.vfat", "-F", "32", "-n", "EAIUPDATE", "-C", str(image_path), str(size_mib * 1024)])
    _run(["mmd", "-i", str(image_path), "::/" + BUNDLE_DIRECTORY])
    _run(["mmd", "-i", str(image_path), "::/" + BUNDLE_DIRECTORY + "/signatures"])
    for path in sorted(bundle_root.rglob("*")):
        if path.is_dir():
            continue
        relative = path.relative_to(bundle_root).as_posix()
        _run(["mcopy", "-i", str(image_path), str(path), "::/" + BUNDLE_DIRECTORY + "/" + relative])
    return {"path": image_path.name, "size_mib": size_mib, "payload_bytes": payload}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--root-image", help="root filesystem image to ship as root.img")
    source.add_argument("--from-image", help="built disk image to lift a root slot out of")
    parser.add_argument("--from-slot", default="a", choices=("a", "b"))
    parser.add_argument("--build-record", help="build record naming the partition offsets")
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--architecture", required=True)
    parser.add_argument("--private-key", required=True, help="signing key, EC or RSA, not ed25519")
    parser.add_argument("--public-key", help="verify the built bundle with this key before exiting")
    parser.add_argument("--output-dir", required=True, help="the enable-ai-update/ parent")
    parser.add_argument("--usb-image", help="also write a FAT32 image carrying the bundle")
    parser.add_argument("--usb-extra-mib", type=int, default=48)
    parser.add_argument("--built-at", help="fixed timestamp, for reproducible output")
    parser.add_argument("--output-record", help="where to write the build record for this bundle")
    args = parser.parse_args(argv)
    if args.from_image and not args.build_record:
        parser.error("--from-image needs --build-record to know where the root slot is")
    return args


def main(argv=None):
    try:
        args = parse_args(argv)
        root, manifest, origin, validation = build_bundle(args)
        usb = write_usb_image(root, args.usb_image, args.usb_extra_mib) if args.usb_image else None
    except (BundleBuildError, validate_update_bundle.BundleError) as error:
        print(f"update bundle build failed: {error}", file=sys.stderr)
        return 2

    record = {
        "schema": "enable-ai/os-update-bundle-build/1",
        "bundle": str(root),
        "bundle_id": manifest["bundle_id"],
        "version": manifest["version"],
        "architecture": manifest["architecture"],
        "root_artifact": origin,
        "validated": validation,
        "usb_image": usb,
    }
    if args.output_record:
        Path(args.output_record).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output_record).write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
