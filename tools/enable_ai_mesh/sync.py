"""Filesystem-backed data-tier store-and-forward sync proof.

The real transport is intentionally outside this module. A peer exchange here is a local
pull from one spool directory into another, which makes the hard part testable: block hashes,
partial bundles, resume behaviour, and policy rejection before transfer.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from . import (
    SYNC_BUNDLE_SCHEMA,
    SYNC_CATALOG_SCHEMA,
    SYNC_EXCHANGE_SCHEMA,
    SYNC_MANIFEST_SCHEMA,
)

DEFAULT_BLOCK_SIZE = 1024 * 1024
DEFAULT_TTL_SECONDS = 90 * 24 * 60 * 60
ALLOWED_KINDS = {
    "content-pack",
    "content-index",
    "model",
    "os-update",
    "measurement",
    "message-batch",
}


class SyncError(ValueError):
    """Raised when a sync operation would create an invalid local state."""


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_time(value):
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise SyncError(f"invalid timestamp: {value!r}")
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc).replace(microsecond=0)


def format_time(value):
    return parse_time(value).isoformat().replace("+00:00", "Z")


def ensure_spool(spool):
    root = Path(spool)
    for name in ("bundles", "peers"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SyncError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise SyncError(f"invalid JSON file: {path}") from exc


def _write_json(path, document):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _clean_relative_path(value):
    if not isinstance(value, str) or not value:
        raise SyncError(f"invalid relative path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise SyncError(f"unsafe relative path: {value}")
    return path.as_posix()


def _clean_bundle_id(value):
    if not isinstance(value, str) or not value.strip():
        raise SyncError("bundle_id must be a non-empty string")
    if "/" in value or "\\" in value:
        raise SyncError(f"unsafe bundle_id: {value}")
    path = PurePosixPath(value)
    if path.is_absolute() or path.name in {".", ".."} or path.name != value:
        raise SyncError(f"unsafe bundle_id: {value}")
    return value


def _bundle_dir(spool, bundle_id):
    return ensure_spool(spool) / "bundles" / _clean_bundle_id(bundle_id)


def _block_path(bundle_dir, block):
    return bundle_dir / _clean_relative_path(block["path"])


def _valid_file(path, expected_sha256):
    path = Path(path)
    if not path.is_file():
        return False
    return _sha256(path.read_bytes()) == expected_sha256


def _validate_bundle_document(bundle):
    if not isinstance(bundle, dict):
        raise SyncError("bundle.json must be a JSON object")
    if bundle.get("schema") != SYNC_BUNDLE_SCHEMA:
        raise SyncError(f"bundle schema must be {SYNC_BUNDLE_SCHEMA}")
    for field in ("bundle_id", "kind", "version", "manifest_path", "manifest_sha256"):
        if not isinstance(bundle.get(field), str) or not bundle[field]:
            raise SyncError(f"bundle field {field!r} must be a non-empty string")
    if bundle["kind"] not in ALLOWED_KINDS:
        raise SyncError(f"unsupported bundle kind: {bundle['kind']}")
    blocks = bundle.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise SyncError("bundle field 'blocks' must be a non-empty list")
    for expected_index, block in enumerate(blocks):
        if not isinstance(block, dict):
            raise SyncError(f"block {expected_index} must be an object")
        if block.get("index") != expected_index:
            raise SyncError(f"block {expected_index} has wrong index")
        if not isinstance(block.get("offset"), int) or block["offset"] < 0:
            raise SyncError(f"block {expected_index} has invalid offset")
        if not isinstance(block.get("size"), int) or block["size"] <= 0:
            raise SyncError(f"block {expected_index} has invalid size")
        sha256 = block.get("sha256")
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise SyncError(f"block {expected_index} has invalid sha256")
        _clean_relative_path(block.get("path"))
    return bundle


def _load_bundle(bundle_dir):
    return _validate_bundle_document(_read_json(Path(bundle_dir) / "bundle.json"))


def _manifest_ok(bundle_dir, bundle):
    return _valid_file(
        Path(bundle_dir) / _clean_relative_path(bundle["manifest_path"]),
        bundle["manifest_sha256"],
    )


def _valid_block_indexes(bundle_dir, bundle):
    indexes = []
    for block in bundle["blocks"]:
        if _valid_file(_block_path(bundle_dir, block), block["sha256"]):
            indexes.append(block["index"])
    return indexes


def _remove_corrupt_blocks(bundle_dir, bundle):
    removed = []
    for block in bundle["blocks"]:
        path = _block_path(bundle_dir, block)
        if path.exists() and not _valid_file(path, block["sha256"]):
            path.unlink()
            removed.append(block["index"])
    return removed


def _is_complete(bundle_dir, bundle):
    return (
        _manifest_ok(bundle_dir, bundle)
        and len(_valid_block_indexes(bundle_dir, bundle)) == len(bundle["blocks"])
    )


def _mark_completion(bundle_dir, bundle, completed_at=None):
    complete = Path(bundle_dir) / "complete"
    if _is_complete(bundle_dir, bundle):
        timestamp = parse_time(completed_at) if completed_at else utc_now()
        complete.write_text(format_time(timestamp) + "\n", encoding="utf-8")
        return "complete"
    if complete.exists():
        complete.unlink()
    return "partial" if _valid_block_indexes(bundle_dir, bundle) else "queued"


def create_bundle(
    spool,
    source,
    *,
    bundle_id,
    kind="content-pack",
    version="dev",
    block_size=DEFAULT_BLOCK_SIZE,
    priority="normal",
    expires_at=None,
    created_at=None,
):
    """Create a complete local sync bundle from one source file."""

    if kind not in ALLOWED_KINDS:
        raise SyncError(f"unsupported bundle kind: {kind}")
    if block_size <= 0:
        raise SyncError("block_size must be positive")
    source = Path(source)
    if not source.is_file():
        raise SyncError(f"source file does not exist: {source}")
    payload = source.read_bytes()
    if not payload:
        raise SyncError("source file must not be empty")
    created = parse_time(created_at) if created_at else utc_now()
    expires = (
        parse_time(expires_at)
        if expires_at
        else created + timedelta(seconds=DEFAULT_TTL_SECONDS)
    )
    if expires <= created:
        raise SyncError("expires_at must be after created_at")

    bundle_dir = _bundle_dir(spool, bundle_id)
    if bundle_dir.exists():
        shutil.rmtree(bundle_dir)
    (bundle_dir / "blocks").mkdir(parents=True, exist_ok=True)

    manifest = {
        "schema": SYNC_MANIFEST_SCHEMA,
        "bundle_id": bundle_id,
        "kind": kind,
        "version": version,
        "source_name": source.name,
        "payload_size_bytes": len(payload),
        "payload_sha256": _sha256(payload),
    }
    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    (bundle_dir / "manifest.json").write_bytes(manifest_bytes)

    blocks = []
    for index, offset in enumerate(range(0, len(payload), block_size)):
        chunk = payload[offset : offset + block_size]
        digest = _sha256(chunk)
        relative = f"blocks/{digest[:2]}/{digest}"
        path = bundle_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(chunk)
        blocks.append(
            {
                "index": index,
                "path": relative,
                "offset": offset,
                "size": len(chunk),
                "sha256": digest,
            }
        )

    bundle = {
        "schema": SYNC_BUNDLE_SCHEMA,
        "bundle_id": bundle_id,
        "kind": kind,
        "version": version,
        "size_bytes": len(payload),
        "priority": priority,
        "expires_at": format_time(expires),
        "manifest_path": "manifest.json",
        "manifest_sha256": _sha256(manifest_bytes),
        "blocks": blocks,
    }
    _validate_bundle_document(bundle)
    _write_json(bundle_dir / "bundle.json", bundle)
    (bundle_dir / "complete").write_text(format_time(created) + "\n", encoding="utf-8")
    rebuild_catalog(spool)
    return bundle


def pull_bundle(
    receiver_spool,
    peer_spool,
    bundle_id,
    *,
    allowed_kinds=None,
    max_blocks=None,
    now=None,
):
    """Pull missing verified blocks for one bundle from a peer spool."""

    if max_blocks is not None and max_blocks < 0:
        raise SyncError("max_blocks must be zero or positive")
    now = parse_time(now) if now else utc_now()
    peer_dir = _bundle_dir(peer_spool, bundle_id)
    peer_bundle = _load_bundle(peer_dir)
    if parse_time(peer_bundle["expires_at"]) <= now:
        return _exchange_result(bundle_id, "expired", peer_bundle, requested=[])

    allowed = set(allowed_kinds) if allowed_kinds is not None else ALLOWED_KINDS
    if peer_bundle["kind"] not in allowed:
        return _exchange_result(bundle_id, "rejected", peer_bundle, requested=[])

    if not _manifest_ok(peer_dir, peer_bundle):
        raise SyncError(f"peer bundle {bundle_id} has invalid manifest hash")

    receiver_dir = _bundle_dir(receiver_spool, bundle_id)
    restarted = False
    if (receiver_dir / "bundle.json").exists():
        local_bundle = _load_bundle(receiver_dir)
        if local_bundle["manifest_sha256"] != peer_bundle["manifest_sha256"]:
            shutil.rmtree(receiver_dir)
            restarted = True
    receiver_dir.mkdir(parents=True, exist_ok=True)
    _write_json(receiver_dir / "bundle.json", peer_bundle)
    shutil.copyfile(
        peer_dir / peer_bundle["manifest_path"],
        receiver_dir / peer_bundle["manifest_path"],
    )

    removed = _remove_corrupt_blocks(receiver_dir, peer_bundle)
    valid_before = set(_valid_block_indexes(receiver_dir, peer_bundle))
    requested = [
        block["index"]
        for block in peer_bundle["blocks"]
        if block["index"] not in valid_before
    ]
    copied = []
    unavailable = []
    rejected = []
    copy_budget = len(requested) if max_blocks is None else max_blocks

    by_index = {block["index"]: block for block in peer_bundle["blocks"]}
    for index in requested:
        if len(copied) >= copy_budget:
            unavailable.append(index)
            continue
        block = by_index[index]
        source = _block_path(peer_dir, block)
        if not source.exists():
            unavailable.append(index)
            continue
        data = source.read_bytes()
        if _sha256(data) != block["sha256"]:
            rejected.append(index)
            continue
        target = _block_path(receiver_dir, block)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        copied.append(index)

    status = _mark_completion(receiver_dir, peer_bundle, completed_at=now)
    rebuild_catalog(receiver_spool)
    return _exchange_result(
        bundle_id,
        status,
        peer_bundle,
        requested=requested,
        copied=copied,
        unavailable=unavailable,
        rejected=rejected,
        removed_corrupt=removed,
        restarted=restarted,
    )


def _exchange_result(
    bundle_id,
    status,
    bundle,
    *,
    requested,
    copied=None,
    unavailable=None,
    rejected=None,
    removed_corrupt=None,
    restarted=False,
):
    return {
        "schema": SYNC_EXCHANGE_SCHEMA,
        "bundle_id": bundle_id,
        "kind": bundle["kind"],
        "version": bundle["version"],
        "status": status,
        "requested_block_indexes": list(requested),
        "copied_block_indexes": list(copied or []),
        "unavailable_block_indexes": list(unavailable or []),
        "rejected_block_indexes": list(rejected or []),
        "removed_corrupt_block_indexes": list(removed_corrupt or []),
        "restarted": restarted,
    }


def rebuild_catalog(spool):
    root = ensure_spool(spool)
    bundles = []
    for bundle_dir in sorted((root / "bundles").iterdir()):
        if not bundle_dir.is_dir() or not (bundle_dir / "bundle.json").exists():
            continue
        try:
            bundle = _load_bundle(bundle_dir)
        except SyncError:
            continue
        status = "complete" if _is_complete(bundle_dir, bundle) else "partial"
        valid = _valid_block_indexes(bundle_dir, bundle)
        if not valid and status != "complete":
            status = "queued"
        bundles.append(
            {
                "bundle_id": bundle["bundle_id"],
                "kind": bundle["kind"],
                "version": bundle["version"],
                "status": status,
                "manifest_sha256": bundle["manifest_sha256"],
                "blocks_total": len(bundle["blocks"]),
                "blocks_present": len(valid),
            }
        )

    catalog = {
        "schema": SYNC_CATALOG_SCHEMA,
        "bundles": bundles,
    }
    _write_json(root / "catalog.json", catalog)
    return catalog
