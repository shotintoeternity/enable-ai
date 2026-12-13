"""Validate a Village Well OS update bundle before it can be installed.

This command checks the USB bundle layout, manifest shape, payload hashes, and detached
signature files. When --public-key is supplied it also asks OpenSSL to verify the detached
signatures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath


SCHEMA = "enable-ai/os-update-manifest/1"
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class BundleError(ValueError):
    """The update bundle is malformed or failed verification."""


class DirectoryBundle:
    def __init__(self, root):
        self.root = Path(root)

    def open(self, path):
        return (self.root / path).open("rb")

    def read_bytes(self, path):
        return (self.root / path).read_bytes()

    def exists(self, path):
        return (self.root / path).is_file()

    def size(self, path):
        return (self.root / path).stat().st_size

    def materialize(self, paths):
        return None


class TarBundle:
    def __init__(self, path):
        self.path = Path(path)
        self.tar = tarfile.open(self.path)
        self.members = {}
        for member in self.tar.getmembers():
            if member.isfile():
                clean = _clean_relative_path(member.name)
                self.members[clean] = member

    def read_bytes(self, path):
        if path not in self.members:
            raise FileNotFoundError(path)
        extracted = self.tar.extractfile(self.members[path])
        if extracted is None:
            raise FileNotFoundError(path)
        return extracted.read()

    def open(self, path):
        if path not in self.members:
            raise FileNotFoundError(path)
        extracted = self.tar.extractfile(self.members[path])
        if extracted is None:
            raise FileNotFoundError(path)
        return extracted

    def exists(self, path):
        return path in self.members

    def size(self, path):
        if path not in self.members:
            raise FileNotFoundError(path)
        return self.members[path].size

    def materialize(self, paths):
        tempdir = tempfile.TemporaryDirectory()
        root = Path(tempdir.name)
        for path in paths:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.read_bytes(path))
        return tempdir


def _clean_relative_path(value):
    if not isinstance(value, str) or not value:
        raise BundleError(f"invalid path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise BundleError(f"unsafe bundle path: {value}")
    if "." in path.parts:
        raise BundleError(f"non-normal bundle path: {value}")
    return path.as_posix()


def _load_bundle(path):
    source = Path(path)
    if source.is_dir():
        return DirectoryBundle(source)
    if source.is_file():
        return TarBundle(source)
    raise BundleError(f"bundle path does not exist: {source}")


# A root artifact is a whole root filesystem -- 1.5 GiB in the current layout -- and the machine
# that has to validate one is a hub with 2 GiB of RAM. Reading an artifact into memory to hash it
# fails on exactly the hardware this is for, so artifacts are hashed a chunk at a time.
HASH_CHUNK = 1024 * 1024


def _sha256_stream(handle):
    digest = hashlib.sha256()
    for chunk in iter(lambda: handle.read(HASH_CHUNK), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _sha256_artifact(bundle, path):
    with bundle.open(path) as handle:
        return _sha256_stream(handle)


def _require_string(manifest, field):
    value = manifest.get(field)
    if not isinstance(value, str) or not value:
        raise BundleError(f"manifest field {field!r} must be a non-empty string")
    return value


def _artifact_records(manifest):
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise BundleError("manifest field 'artifacts' must be a non-empty list")

    records = []
    seen_paths = set()
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            raise BundleError(f"artifact {index} must be an object")
        role = artifact.get("role")
        if not isinstance(role, str) or not role:
            raise BundleError(f"artifact {index} has no role")
        path = _clean_relative_path(artifact.get("path"))
        signature = _clean_relative_path(artifact.get("signature"))
        sha256 = artifact.get("sha256")
        if not isinstance(sha256, str) or not HEX_SHA256.match(sha256):
            raise BundleError(f"artifact {path} has invalid sha256")
        if path in seen_paths:
            raise BundleError(f"duplicate artifact path: {path}")
        seen_paths.add(path)
        records.append(
            {
                "role": role,
                "path": path,
                "sha256": sha256,
                "signature": signature,
            }
        )

    if "root" not in {record["role"] for record in records}:
        raise BundleError("manifest must include one root artifact")
    return records


def _signature_pairs(manifest, artifacts):
    manifest_signature = _clean_relative_path(_require_string(manifest, "manifest_signature"))
    pairs = [("manifest.json", manifest_signature)]
    pairs.extend((artifact["path"], artifact["signature"]) for artifact in artifacts)
    return pairs


def _run_openssl_verify(public_key, payload, signature):
    result = subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            str(public_key),
            "-signature",
            str(signature),
            str(payload),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise BundleError(f"signature verification failed for {payload}: {detail}")


def _verify_signatures(bundle, pairs, public_key):
    paths = sorted({path for pair in pairs for path in pair})
    materialized = bundle.materialize(paths)
    try:
        root = bundle.root if materialized is None else Path(materialized.name)
        for payload, signature in pairs:
            _run_openssl_verify(public_key, root / payload, root / signature)
    finally:
        if materialized is not None:
            materialized.cleanup()


def validate_bundle(path, architecture=None, public_key=None):
    bundle = _load_bundle(path)
    try:
        manifest = json.loads(bundle.read_bytes("manifest.json").decode("utf-8"))
    except FileNotFoundError as exc:
        raise BundleError("bundle is missing manifest.json") from exc
    except json.JSONDecodeError as exc:
        raise BundleError(f"manifest.json is invalid JSON: {exc}") from exc

    if not isinstance(manifest, dict):
        raise BundleError("manifest must be a JSON object")
    if manifest.get("schema") != SCHEMA:
        raise BundleError(f"manifest schema must be {SCHEMA}")

    bundle_architecture = _require_string(manifest, "architecture")
    if architecture and bundle_architecture != architecture:
        raise BundleError(
            f"bundle architecture {bundle_architecture!r} does not match {architecture!r}"
        )

    _require_string(manifest, "bundle_id")
    _require_string(manifest, "version")
    _require_string(manifest, "state_schema_min")

    artifacts = _artifact_records(manifest)
    pairs = _signature_pairs(manifest, artifacts)

    for payload, signature in pairs:
        if not bundle.exists(payload):
            raise BundleError(f"bundle is missing {payload}")
        if not bundle.exists(signature):
            raise BundleError(f"bundle is missing signature {signature}")

    for artifact in artifacts:
        digest = _sha256_artifact(bundle, artifact["path"])
        if digest != artifact["sha256"]:
            raise BundleError(
                f"{artifact['path']} sha256 mismatch: expected {artifact['sha256']}, got {digest}"
            )

    if public_key:
        _verify_signatures(bundle, pairs, Path(public_key))

    return {
        "schema": manifest["schema"],
        "bundle_id": manifest["bundle_id"],
        "version": manifest["version"],
        "architecture": bundle_architecture,
        "artifacts": len(artifacts),
        "signatures_checked": bool(public_key),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", help="update bundle directory or tar file")
    parser.add_argument("--architecture", help="reject bundles for a different architecture")
    parser.add_argument("--public-key", help="OpenSSL public key for detached signatures")
    parser.add_argument("--json", action="store_true", help="print the validation result as JSON")
    args = parser.parse_args(argv)

    try:
        result = validate_bundle(args.bundle, args.architecture, args.public_key)
    except (BundleError, OSError, tarfile.TarError) as exc:
        print(f"invalid update bundle: {exc}", file=sys.stderr)
        return 1

    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(
            "valid update bundle: {bundle_id} {version} {architecture}, "
            "{artifacts} artifacts".format(**result)
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
