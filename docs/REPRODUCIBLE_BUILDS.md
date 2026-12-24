# Reproducible Builds

Status as of 9 August 2026: third-party build checklist and proof-packet validation path.
This does not yet record a completed independent hub build.

WP6 is not a claim that a maintainer can rebuild the project on their own laptop. The claim is
that a partner technician, starting from published material, can assemble a working hub and
leave behind enough evidence for somebody else to audit what happened.

This document defines that evidence. A proof packet is valid when it names the source commit,
records the build environment, lists the exact commands that passed, hashes the artifacts that
were produced, records hub smoke tests, and includes every required checklist item below. The
packet can be checked with:

```text
python3 scripts/validate_reproducibility_proof.py proof.json --root /path/to/proof-directory
```

For release gating, use the stricter third-party form:

```text
python3 scripts/validate_reproducibility_proof.py proof.json \
  --root /path/to/proof-directory \
  --require-independent \
  --require-merged-upstream
```

The stricter form is intentionally hard to satisfy. It requires the builder to be independent
of this project and at least one upstream record to be merged. If the build needed no upstream
changes, the release notes must say that plainly and the WP6 roadmap item remains open until
that condition is either met or revised.

For the second-machine capture run, print the fixed evidence paths and proof template with:

```text
python3 scripts/reproducibility_proof_capture_plan.py
```

That runbook does not make the proof valid by itself. It keeps the builder's command logs,
probe output, update-bundle validation, smoke-test evidence and `proof.json` in one directory
so the validator can check the packet with `--root`.

## Builder Checklist

Record every item as `status: pass` in the proof packet, with the evidence path or command
that proves it. The validator rejects packets that omit any of these IDs.

| ID | Required evidence |
|---|---|
| `source-archive-hash` | Source archive SHA-256 and the git commit it came from. |
| `dependency-licences-reviewed` | Licence table reviewed against [`LICENSING.md`](LICENSING.md), including models, voices, content and runtimes. |
| `hardware-probe-captured` | `villagewell-detect --json` output from the hub hardware, not a constructed fixture. |
| `backend-selection-recorded` | Selected backend, selected model, and rejected backend reasons kept with the proof. |
| `test-suite-passed` | `make test` log from the build machine. |
| `syntax-check-passed` | `make lint` log from the build machine. |
| `content-pack-built` | Content-pack manifest and index hash, plus upstream licence records. |
| `update-bundle-validated` | OS update bundle validated with [`validate_update_bundle.py`](../scripts/validate_update_bundle.py). |
| `hub-endpoint-smoke-tested` | Local OpenAI-compatible `/v1/chat/completions` smoke test with no outbound network path. |
| `retrieval-citation-opened` | A grounded answer whose citation opens to local content. |
| `client-queue-smoke-tested` | Offline-first client request queued before hub contact, then shown or synced. |
| `rollback-or-recovery-tested` | Either A/B rollback test output or a documented reason the current build is not an OS-image release. |

The checklist is about reproducibility, not performance. Benchmark rows still belong in
[`MEASUREMENTS.md`](MEASUREMENTS.md) and must follow that file's measurement rules.

## Proof Packet

`proof.json` uses schema `enable-ai/reproducibility-proof/1`:

```json
{
  "schema": "enable-ai/reproducibility-proof/1",
  "proof_id": "community-lab-hub-001-2026.08.09",
  "recorded_at": "2026-08-09T00:00:00Z",
  "builder": {
    "name": "Example Community Lab",
    "independent": true,
    "contact": "ops@example.invalid"
  },
  "source": {
    "repository": "https://github.com/example/enable-ai",
    "commit": "0123456789abcdef0123456789abcdef01234567",
    "archive_sha256": "64 lowercase hex characters"
  },
  "environment": {
    "hardware": "retired x86 workstation with Tesla P40",
    "os": "Debian 12",
    "architecture": "x86_64",
    "network": "offline after source and model files were staged"
  },
  "checklist": [
    {
      "id": "test-suite-passed",
      "status": "pass",
      "evidence": "logs/make-test.log"
    }
  ],
  "commands": [
    {
      "name": "test suite",
      "command": "make test",
      "exit_code": 0,
      "log": "logs/make-test.log"
    }
  ],
  "artifacts": [
    {
      "role": "os-update-bundle",
      "path": "artifacts/enable-ai-hub-update-2026.08.09-x86_64.tar",
      "sha256": "64 lowercase hex characters",
      "validated_by": "python3 scripts/validate_update_bundle.py artifacts/enable-ai-hub-update-2026.08.09-x86_64.tar --architecture x86_64"
    }
  ],
  "hub_smoke_tests": [
    {
      "name": "chat endpoint",
      "command": "curl -sS http://127.0.0.1:8081/v1/chat/completions",
      "status": "pass",
      "evidence": "logs/chat-completions.json"
    }
  ],
  "upstream": [
    {
      "project": "llama.cpp",
      "status": "not-needed",
      "evidence": "No local runtime patches were needed for this build."
    }
  ]
}
```

All paths inside commands, logs and artifact records are relative to the proof directory.
Absolute paths, `..` segments and `.` segments are rejected so a proof packet can be unpacked
and checked without trusting it first.

## What The Validator Checks

`scripts/validate_reproducibility_proof.py` rejects a packet when:

- The schema is not `enable-ai/reproducibility-proof/1`.
- The source commit is not a 40-character lowercase git commit.
- The source archive hash or any artifact hash is not a lowercase SHA-256 digest.
- The builder independence field is missing, or is false when `--require-independent` is set.
- Any checklist item, command or hub smoke test is missing evidence or is not passing.
- Any required checklist ID from the builder checklist is missing.
- `--root` is supplied and a referenced checklist, command-log or smoke-test evidence file is
  missing.
- Any artifact path is unsafe or duplicated.
- `--root` is supplied and an artifact file is missing or its SHA-256 does not match.
- `--require-merged-upstream` is set and no upstream record has status `merged`.

This is deliberately stricter than a README checklist. It turns a third-party build report
into something a release reviewer can run locally before trusting the result.
