from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/REPRODUCIBLE_BUILDS.md"
SPEC = importlib.util.spec_from_file_location(
    "validate_reproducibility_proof", ROOT / "scripts/validate_reproducibility_proof.py"
)
validate_reproducibility_proof = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(validate_reproducibility_proof)
REQUIRED_CHECKLIST_IDS = validate_reproducibility_proof.REQUIRED_CHECKLIST_IDS


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _write_proof(root, *, independent=True, upstream_status="not-needed", artifact=b"hub"):
    artifact_path = root / "artifacts" / "hub.tar"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_bytes(artifact)

    logs = root / "logs"
    logs.mkdir()
    (logs / "make-test.log").write_text("112 passed\n", encoding="utf-8")
    (logs / "make-lint.log").write_text("syntax ok\n", encoding="utf-8")
    (logs / "chat.json").write_text('{"ok": true}\n', encoding="utf-8")
    (logs / "retrieval-citation.txt").write_text("opened local citation\n", encoding="utf-8")
    checklist = []
    for item_id in sorted(REQUIRED_CHECKLIST_IDS):
        evidence = f"logs/{item_id}.txt"
        (root / evidence).write_text(f"{item_id}: pass\n", encoding="utf-8")
        checklist.append({"id": item_id, "status": "pass", "evidence": evidence})

    proof = {
        "schema": "enable-ai/reproducibility-proof/1",
        "proof_id": "community-lab-hub-001-2026.08.09",
        "recorded_at": "2026-08-09T00:00:00Z",
        "builder": {
            "name": "Example Community Lab",
            "independent": independent,
            "contact": "ops@example.invalid",
        },
        "source": {
            "repository": "https://example.invalid/enable-ai.git",
            "commit": "0123456789abcdef0123456789abcdef01234567",
            "archive_sha256": _sha256(b"source archive"),
        },
        "environment": {
            "hardware": "retired x86 workstation",
            "os": "Debian 12",
            "architecture": "x86_64",
            "network": "offline after staged downloads",
        },
        "checklist": checklist,
        "commands": [
            {
                "name": "test suite",
                "command": "make test",
                "exit_code": 0,
                "log": "logs/make-test.log",
            }
        ],
        "artifacts": [
            {
                "role": "os-update-bundle",
                "path": "artifacts/hub.tar",
                "sha256": _sha256(artifact),
                "validated_by": "python3 scripts/validate_update_bundle.py artifacts/hub.tar",
            }
        ],
        "hub_smoke_tests": [
            {
                "name": "chat endpoint",
                "command": "curl -sS http://127.0.0.1:8081/v1/chat/completions",
                "status": "pass",
                "evidence": "logs/chat.json",
            }
        ],
        "upstream": [
            {
                "project": "llama.cpp",
                "status": upstream_status,
                "evidence": "No local runtime patches were needed for this build.",
            }
        ],
    }
    proof_path = root / "proof.json"
    proof_path.write_text(json.dumps(proof, indent=2, sort_keys=True), encoding="utf-8")
    return proof_path, proof


def test_reproducibility_proof_validates_shape_and_artifact_hashes(tmp_path):
    proof_path, _ = _write_proof(tmp_path)

    result = validate_reproducibility_proof.validate_proof(proof_path, root=tmp_path)

    assert result == {
        "schema": "enable-ai/reproducibility-proof/1",
        "proof_id": "community-lab-hub-001-2026.08.09",
        "builder": "Example Community Lab",
        "independent": True,
        "commands": 1,
        "artifacts": 1,
        "hashes_checked": True,
    }


def test_reproducibility_proof_rejects_artifact_hash_mismatch(tmp_path):
    proof_path, _ = _write_proof(tmp_path)
    (tmp_path / "artifacts" / "hub.tar").write_bytes(b"tampered")

    try:
        validate_reproducibility_proof.validate_proof(proof_path, root=tmp_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "sha256 mismatch" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("tampered proof passed validation")


def test_reproducibility_proof_rejects_failed_command(tmp_path):
    proof_path, proof = _write_proof(tmp_path)
    proof["commands"][0]["exit_code"] = 1
    proof_path.write_text(json.dumps(proof), encoding="utf-8")

    try:
        validate_reproducibility_proof.validate_proof(proof_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "did not exit 0" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("failed command passed validation")


def test_reproducibility_proof_requires_full_checklist(tmp_path):
    proof_path, proof = _write_proof(tmp_path)
    proof["checklist"] = [
        item for item in proof["checklist"] if item["id"] != "hardware-probe-captured"
    ]
    proof_path.write_text(json.dumps(proof), encoding="utf-8")

    try:
        validate_reproducibility_proof.validate_proof(proof_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "missing required checklist items" in str(exc)
        assert "hardware-probe-captured" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("proof with incomplete checklist passed validation")


def test_reproducibility_proof_rejects_unsafe_artifact_path(tmp_path):
    proof_path, proof = _write_proof(tmp_path)
    proof["artifacts"][0]["path"] = "../hub.tar"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")

    try:
        validate_reproducibility_proof.validate_proof(proof_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "unsafe" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsafe artifact path passed validation")


def test_reproducibility_proof_rejects_unsafe_evidence_path(tmp_path):
    proof_path, proof = _write_proof(tmp_path)
    proof["checklist"][0]["evidence"] = "/tmp/make-test.log"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")

    try:
        validate_reproducibility_proof.validate_proof(proof_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "unsafe" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsafe evidence path passed validation")


def test_reproducibility_proof_rejects_missing_evidence_with_root(tmp_path):
    proof_path, proof = _write_proof(tmp_path)
    proof["hub_smoke_tests"][0]["evidence"] = "logs/missing-chat.json"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")

    try:
        validate_reproducibility_proof.validate_proof(proof_path, root=tmp_path)
    except validate_reproducibility_proof.ProofError as exc:
        assert "evidence file is missing: logs/missing-chat.json" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("proof with missing evidence file passed validation")


def test_reproducibility_proof_can_require_independent_builder(tmp_path):
    proof_path, _ = _write_proof(tmp_path, independent=False)

    try:
        validate_reproducibility_proof.validate_proof(proof_path, require_independent=True)
    except validate_reproducibility_proof.ProofError as exc:
        assert "builder.independent" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("non-independent proof passed release validation")


def test_reproducibility_proof_can_require_merged_upstream_record(tmp_path):
    proof_path, _ = _write_proof(tmp_path)

    try:
        validate_reproducibility_proof.validate_proof(
            proof_path,
            require_merged_upstream=True,
        )
    except validate_reproducibility_proof.ProofError as exc:
        assert "merged" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("proof without merged upstream record passed release validation")


def test_reproducible_builds_doc_records_checklist_and_validator():
    doc = DOC.read_text(encoding="utf-8")

    assert "Status as of 9 August 2026: third-party build checklist" in doc
    assert "enable-ai/reproducibility-proof/1" in doc
    assert "source-archive-hash" in doc
    assert "hardware-probe-captured" in doc
    assert "python3 scripts/validate_reproducibility_proof.py" in doc
    assert "python3 scripts/reproducibility_proof_capture_plan.py" in doc
    assert "--require-independent" in doc
    assert "--require-merged-upstream" in doc


def test_wp6_task_is_marked_done_with_artifacts():
    tasks = TASKS.read_text(encoding="utf-8")

    assert "- [x] WP6: Third-party build checklist and reproducibility proof" in tasks
    assert "docs/REPRODUCIBLE_BUILDS.md" in tasks
    assert "scripts/validate_reproducibility_proof.py" in tasks
    assert "scripts/reproducibility_proof_capture_plan.py" in tasks
