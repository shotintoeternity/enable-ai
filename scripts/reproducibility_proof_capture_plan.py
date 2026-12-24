"""Print the WP6 independent reproducibility proof capture plan.

The open WP6 task requires a full proof packet from a clean checkout on a second machine.
This command fixes the evidence paths and validation commands for that run, so the builder
can produce a packet that `scripts/validate_reproducibility_proof.py` can audit locally.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_reproducibility_proof  # noqa: E402


SCHEMA = "enable-ai/reproducibility-proof-capture-plan/1"

CHECKLIST_EVIDENCE = (
    ("source-archive-hash", "logs/source-archive-sha256.txt"),
    ("dependency-licences-reviewed", "evidence/dependency-licences-reviewed.txt"),
    ("hardware-probe-captured", "evidence/hardware-probe.json"),
    ("backend-selection-recorded", "evidence/backend-selection.json"),
    ("test-suite-passed", "logs/make-test.log"),
    ("syntax-check-passed", "logs/make-lint.log"),
    ("content-pack-built", "logs/content-demo.log"),
    ("update-bundle-validated", "logs/update-bundle-validate.log"),
    ("hub-endpoint-smoke-tested", "logs/chat-completions.json"),
    ("retrieval-citation-opened", "logs/retrieval-answer.json"),
    ("client-queue-smoke-tested", "logs/client-shell-demo.log"),
    ("rollback-or-recovery-tested", "logs/rollback-or-recovery.log"),
)

CHAT_SMOKE_COMMAND = (
    "curl -sS -X POST http://127.0.0.1:8081/v1/chat/completions "
    "-H 'Content-Type: application/json' "
    "-d '{\"model\":\"qwen3-4b-quick\",\"messages\":[{\"role\":\"user\",\"content\":\"reply with ok\"}]}'"
)


def _quote(value):
    return shlex.quote(str(value))


def _command(*parts):
    return " ".join(_quote(part) for part in parts)


def _redirect(command, output):
    return f"{command} > {_quote(output)}"


def _checklist():
    planned = {item_id for item_id, _ in CHECKLIST_EVIDENCE}
    missing = validate_reproducibility_proof.REQUIRED_CHECKLIST_IDS - planned
    extra = planned - validate_reproducibility_proof.REQUIRED_CHECKLIST_IDS
    if missing or extra:  # pragma: no cover - protects future checklist edits.
        raise RuntimeError(f"checklist evidence drifted: missing={missing}, extra={extra}")
    return [
        {"id": item_id, "status": "pass", "evidence": evidence}
        for item_id, evidence in CHECKLIST_EVIDENCE
    ]


def _proof_template(proof_id, repository, architecture, builder_name, evidence_root):
    artifact_path = f"artifacts/enable-ai-hub-update-2026.08.09-{architecture}.tar"
    return {
        "schema": validate_reproducibility_proof.SCHEMA,
        "proof_id": proof_id,
        "recorded_at": "2026-08-09T00:00:00Z",
        "builder": {
            "name": builder_name,
            "independent": True,
            "contact": "replace-with-builder-contact",
        },
        "source": {
            "repository": repository,
            "commit": "replace-with-40-character-commit-from-logs/source-commit.txt",
            "archive_sha256": "replace-with-sha256-from-logs/source-archive-sha256.txt",
        },
        "environment": {
            "hardware": "replace-with-second-machine-hardware",
            "os": "replace-with-os-release",
            "architecture": architecture,
            "network": "offline after source, model and update artifacts were staged",
        },
        "checklist": _checklist(),
        "commands": [
            {
                "name": "test suite",
                "command": "make test",
                "exit_code": 0,
                "log": "logs/make-test.log",
            },
            {
                "name": "syntax check",
                "command": "make lint",
                "exit_code": 0,
                "log": "logs/make-lint.log",
            },
            {
                "name": "content demo",
                "command": "make content-demo",
                "exit_code": 0,
                "log": "logs/content-demo.log",
            },
            {
                "name": "update bundle validation",
                "command": (
                    f"python3 scripts/validate_update_bundle.py {artifact_path} "
                    f"--architecture {architecture}"
                ),
                "exit_code": 0,
                "log": "logs/update-bundle-validate.log",
            },
            {
                "name": "client queue demo",
                "command": "make client-shell-demo",
                "exit_code": 0,
                "log": "logs/client-shell-demo.log",
            },
        ],
        "artifacts": [
            {
                "role": "os-update-bundle",
                "path": artifact_path,
                "sha256": "replace-with-lowercase-sha256-of-update-bundle",
                "validated_by": (
                    f"python3 scripts/validate_update_bundle.py {artifact_path} "
                    f"--architecture {architecture}"
                ),
            }
        ],
        "hub_smoke_tests": [
            {
                "name": "chat endpoint",
                "command": CHAT_SMOKE_COMMAND,
                "status": "pass",
                "evidence": "logs/chat-completions.json",
            },
            {
                "name": "retrieval citation",
                "command": (
                    "PYTHONPATH=tools python3 -m villagewell_content.cli answer "
                    "examples/content-packs/demo-public-domain/index.sqlite3 "
                    "'what should I ask a fever patient?' --model qwen3-4b-quick --limit 1"
                ),
                "status": "pass",
                "evidence": "logs/retrieval-answer.json",
            },
        ],
        "upstream": [
            {
                "project": "replace-with-upstream-project",
                "status": "reported",
                "evidence": "replace-with-issue-or-pr-url",
            }
        ],
        "_notes": (
            f"Fill this template, save it as {evidence_root}/proof.json, then run the "
            "strict validation command from the capture plan."
        ),
    }


def capture_plan(
    *,
    proof_id="wp6-independent-proof-2026.08.09",
    output_root="measurements",
    run_id="wp6-independent-proof",
    repository="https://github.com/example/enable-ai",
    architecture="x86_64",
    builder_name="Independent Builder",
    update_bundle="/path/to/enable-ai-hub-update-2026.08.09-x86_64.tar",
):
    root = Path(output_root) / run_id
    logs = root / "logs"
    evidence = root / "evidence"
    artifacts = root / "artifacts"
    proof_path = root / "proof.json"

    commands = [
        _command("mkdir", "-p", logs, evidence, artifacts),
        _redirect(_command("git", "rev-parse", "HEAD"), logs / "source-commit.txt"),
        _redirect(_command("git", "status", "--short"), logs / "git-status.txt"),
        _command("git", "archive", "--format=tar", "--output", artifacts / "source.tar", "HEAD"),
        _redirect(_command("shasum", "-a", "256", artifacts / "source.tar"), logs / "source-archive-sha256.txt"),
        _redirect(_command("villagewell-detect", "--probe-only"), evidence / "hardware-probe.json"),
        _redirect(_command("villagewell-detect", "--json"), evidence / "backend-selection.json"),
        "# Review docs/LICENSING.md and record model, voice, content and runtime licence notes.",
        _redirect(
            _command(
                "printf",
                "Reviewed docs/LICENSING.md against staged build inputs. Replace this line with reviewer notes.\\n",
            ),
            evidence / "dependency-licences-reviewed.txt",
        ),
        _redirect(_command("make", "test"), logs / "make-test.log"),
        _redirect(_command("make", "lint"), logs / "make-lint.log"),
        _redirect(_command("make", "content-demo"), logs / "content-demo.log"),
        _command("cp", update_bundle, artifacts / f"enable-ai-hub-update-2026.08.09-{architecture}.tar"),
        _redirect(
            _command(
                "python3",
                "scripts/validate_update_bundle.py",
                artifacts / f"enable-ai-hub-update-2026.08.09-{architecture}.tar",
                "--architecture",
                architecture,
            ),
            logs / "update-bundle-validate.log",
        ),
        "# Start the local hub endpoint before the next curl command.",
        _redirect(CHAT_SMOKE_COMMAND, logs / "chat-completions.json"),
        _redirect(
            (
                "PYTHONPATH=tools python3 -m villagewell_content.cli answer "
                "examples/content-packs/demo-public-domain/index.sqlite3 "
                "'what should I ask a fever patient?' --model qwen3-4b-quick --limit 1"
            ),
            logs / "retrieval-answer.json",
        ),
        _redirect(_command("make", "client-shell-demo"), logs / "client-shell-demo.log"),
        "# For an OS-image release, replace this note with the A/B rollback or recovery command log.",
        _redirect(
            _command(
                "printf",
                "Not an OS-image release; recovery evidence is limited to update-bundle validation.\\n",
            ),
            logs / "rollback-or-recovery.log",
        ),
        f"# Fill {_quote(proof_path)} from the JSON template printed below.",
        _command(
            "python3",
            "scripts/validate_reproducibility_proof.py",
            proof_path,
            "--root",
            root,
            "--require-independent",
        ),
    ]

    return {
        "schema": SCHEMA,
        "proof_id": proof_id,
        "run_id": run_id,
        "evidence_root": str(root),
        "proof": str(proof_path),
        "repository": repository,
        "architecture": architecture,
        "builder_name": builder_name,
        "commands": commands,
        "checklist_evidence": dict(CHECKLIST_EVIDENCE),
        "proof_template": _proof_template(proof_id, repository, architecture, builder_name, str(root)),
        "success_criteria": [
            "proof.json validates with --root and --require-independent",
            "builder.independent is true and the run happened from a clean checkout on a second machine",
            "every checklist evidence path exists under the proof root",
            "artifact SHA-256 values match files under the proof root",
            "release gating still requires --require-merged-upstream when upstream work is claimed complete",
        ],
    }


def markdown(plan):
    lines = [
        "# WP6 Reproducibility Proof Capture Plan",
        "",
        f"- Proof id: `{plan['proof_id']}`",
        f"- Evidence root: `{plan['evidence_root']}`",
        f"- Proof packet: `{plan['proof']}`",
        f"- Builder: `{plan['builder_name']}`",
        "",
        "Run these commands from a clean checkout on the second machine:",
        "",
        "```sh",
    ]
    lines.extend(plan["commands"])
    lines.extend(["```", "", "Each required checklist item must cite one of these evidence paths:"])
    for item_id, evidence in CHECKLIST_EVIDENCE:
        lines.append(f"- `{item_id}` -> `{evidence}`")
    lines.extend(["", "Use this proof template as the starting point for `proof.json`:", "", "```json"])
    lines.append(json.dumps(plan["proof_template"], indent=2, sort_keys=True))
    lines.extend(["```", "", "The run counts only when:"])
    lines.extend(f"- {criterion}" for criterion in plan["success_criteria"])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof-id", default="wp6-independent-proof-2026.08.09")
    parser.add_argument("--output-root", default="measurements")
    parser.add_argument("--run-id", default="wp6-independent-proof")
    parser.add_argument("--repository", default="https://github.com/example/enable-ai")
    parser.add_argument("--architecture", default="x86_64")
    parser.add_argument("--builder-name", default="Independent Builder")
    parser.add_argument(
        "--update-bundle",
        default="/path/to/enable-ai-hub-update-2026.08.09-x86_64.tar",
        help="staged update bundle path on the second machine",
    )
    parser.add_argument("--json", action="store_true", help="emit the plan as JSON")
    args = parser.parse_args(argv)

    plan = capture_plan(
        proof_id=args.proof_id,
        output_root=args.output_root,
        run_id=args.run_id,
        repository=args.repository,
        architecture=args.architecture,
        builder_name=args.builder_name,
        update_bundle=args.update_bundle,
    )

    if args.json:
        json.dump(plan, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(markdown(plan))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
