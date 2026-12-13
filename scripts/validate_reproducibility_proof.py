"""Validate a Village Well third-party reproducibility proof packet.

The proof is a JSON record produced by someone rebuilding a hub from published material.
By default this command validates the record shape. With --root it also verifies artifact
hashes for files named in the proof.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath


SCHEMA = "enable-ai/reproducibility-proof/1"
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
REQUIRED_CHECKLIST_IDS = {
    "source-archive-hash",
    "dependency-licences-reviewed",
    "hardware-probe-captured",
    "backend-selection-recorded",
    "test-suite-passed",
    "syntax-check-passed",
    "content-pack-built",
    "update-bundle-validated",
    "hub-endpoint-smoke-tested",
    "retrieval-citation-opened",
    "client-queue-smoke-tested",
    "rollback-or-recovery-tested",
}


class ProofError(ValueError):
    """The reproducibility proof is malformed or failed verification."""


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clean_relative_path(value, field):
    if not isinstance(value, str) or not value:
        raise ProofError(f"{field} must be a non-empty relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ProofError(f"{field} is unsafe: {value}")
    return path.as_posix()


def _validate_evidence_path(value, field, root):
    path = _clean_relative_path(value, field)
    if root is not None and not (root / path).is_file():
        raise ProofError(f"evidence file is missing: {path}")
    return path


def _require_object(parent, field):
    value = parent.get(field)
    if not isinstance(value, dict):
        raise ProofError(f"{field} must be an object")
    return value


def _require_string(parent, field):
    value = parent.get(field)
    if not isinstance(value, str) or not value:
        raise ProofError(f"{field} must be a non-empty string")
    return value


def _require_sha256(parent, field):
    value = _require_string(parent, field)
    if not HEX_SHA256.match(value):
        raise ProofError(f"{field} must be a lowercase SHA-256 hex digest")
    return value


def _records(parent, field):
    value = parent.get(field)
    if not isinstance(value, list) or not value:
        raise ProofError(f"{field} must be a non-empty list")
    for index, record in enumerate(value):
        if not isinstance(record, dict):
            raise ProofError(f"{field}[{index}] must be an object")
    return value


def _validate_builder(proof, require_independent):
    builder = _require_object(proof, "builder")
    _require_string(builder, "name")
    independent = builder.get("independent")
    if not isinstance(independent, bool):
        raise ProofError("builder.independent must be true or false")
    if require_independent and not independent:
        raise ProofError("builder.independent must be true for third-party proof")
    return independent


def _validate_source(proof):
    source = _require_object(proof, "source")
    _require_string(source, "repository")
    commit = _require_string(source, "commit")
    if not COMMIT.match(commit):
        raise ProofError("source.commit must be a 40-character lowercase git commit")
    _require_sha256(source, "archive_sha256")


def _validate_checklist(proof, root):
    checklist = _records(proof, "checklist")
    seen = set()
    for item in checklist:
        item_id = _require_string(item, "id")
        if item_id in seen:
            raise ProofError(f"duplicate checklist id: {item_id}")
        seen.add(item_id)
        if item.get("status") != "pass":
            raise ProofError(f"checklist item {item_id} must have status pass")
        _validate_evidence_path(
            _require_string(item, "evidence"),
            f"checklist.{item_id}.evidence",
            root,
        )
    missing = sorted(REQUIRED_CHECKLIST_IDS - seen)
    if missing:
        raise ProofError(f"missing required checklist items: {missing}")


def _validate_commands(proof, root):
    commands = _records(proof, "commands")
    for command in commands:
        name = _require_string(command, "name")
        _require_string(command, "command")
        if command.get("exit_code") != 0:
            raise ProofError(f"command {name} did not exit 0")
        if "log" in command:
            _validate_evidence_path(command["log"], f"commands.{name}.log", root)


def _validate_artifacts(proof, root):
    artifacts = _records(proof, "artifacts")
    seen = set()
    for artifact in artifacts:
        role = _require_string(artifact, "role")
        path = _clean_relative_path(_require_string(artifact, "path"), f"artifacts.{role}.path")
        if path in seen:
            raise ProofError(f"duplicate artifact path: {path}")
        seen.add(path)
        expected = _require_sha256(artifact, "sha256")
        _require_string(artifact, "validated_by")

        if root is not None:
            artifact_path = root / path
            if not artifact_path.is_file():
                raise ProofError(f"artifact is missing: {path}")
            actual = _sha256(artifact_path)
            if actual != expected:
                raise ProofError(f"{path} sha256 mismatch: expected {expected}, got {actual}")


def _validate_smoke_tests(proof, root):
    smoke_tests = _records(proof, "hub_smoke_tests")
    for smoke in smoke_tests:
        name = _require_string(smoke, "name")
        _require_string(smoke, "command")
        if smoke.get("status") != "pass":
            raise ProofError(f"hub smoke test {name} must have status pass")
        _validate_evidence_path(
            _require_string(smoke, "evidence"),
            f"hub_smoke_tests.{name}.evidence",
            root,
        )


def _validate_upstream(proof, require_merged_upstream):
    records = _records(proof, "upstream")
    statuses = set()
    for record in records:
        project = _require_string(record, "project")
        status = _require_string(record, "status")
        if status not in {"not-needed", "reported", "proposed", "merged"}:
            raise ProofError(f"upstream record {project} has invalid status {status}")
        statuses.add(status)
        _require_string(record, "evidence")
    if require_merged_upstream and "merged" not in statuses:
        raise ProofError("at least one upstream record must be merged")


def validate_proof(path, root=None, require_independent=False, require_merged_upstream=False):
    proof_path = Path(path)
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProofError(f"{proof_path} is invalid JSON: {exc}") from exc

    if not isinstance(proof, dict):
        raise ProofError("proof must be a JSON object")
    if proof.get("schema") != SCHEMA:
        raise ProofError(f"proof schema must be {SCHEMA}")

    _require_string(proof, "proof_id")
    _require_string(proof, "recorded_at")
    _validate_builder(proof, require_independent)
    _validate_source(proof)
    _require_object(proof, "environment")
    proof_root = Path(root) if root else None
    _validate_checklist(proof, proof_root)
    _validate_commands(proof, proof_root)
    _validate_artifacts(proof, proof_root)
    _validate_smoke_tests(proof, proof_root)
    _validate_upstream(proof, require_merged_upstream)

    return {
        "schema": proof["schema"],
        "proof_id": proof["proof_id"],
        "builder": proof["builder"]["name"],
        "independent": proof["builder"]["independent"],
        "commands": len(proof["commands"]),
        "artifacts": len(proof["artifacts"]),
        "hashes_checked": bool(root),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proof", help="proof JSON file")
    parser.add_argument("--root", help="directory containing proof artifact paths")
    parser.add_argument(
        "--require-independent",
        action="store_true",
        help="reject self-check proofs from project maintainers",
    )
    parser.add_argument(
        "--require-merged-upstream",
        action="store_true",
        help="require at least one upstream record with status merged",
    )
    parser.add_argument("--json", action="store_true", help="print the validation result as JSON")
    args = parser.parse_args(argv)

    try:
        result = validate_proof(
            args.proof,
            root=args.root,
            require_independent=args.require_independent,
            require_merged_upstream=args.require_merged_upstream,
        )
    except (ProofError, OSError) as exc:
        print(f"invalid reproducibility proof: {exc}", file=sys.stderr)
        return 1

    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(
            "valid reproducibility proof: {proof_id}, {commands} commands, "
            "{artifacts} artifacts".format(**result)
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
