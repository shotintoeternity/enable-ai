from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "reproducibility_proof_capture_plan",
    ROOT / "scripts/reproducibility_proof_capture_plan.py",
)
reproducibility_proof_capture_plan = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(reproducibility_proof_capture_plan)

VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "validate_reproducibility_proof",
    ROOT / "scripts/validate_reproducibility_proof.py",
)
validate_reproducibility_proof = importlib.util.module_from_spec(VALIDATOR_SPEC)
assert VALIDATOR_SPEC.loader is not None
VALIDATOR_SPEC.loader.exec_module(validate_reproducibility_proof)


def test_reproducibility_capture_plan_covers_required_checklist_ids():
    plan = reproducibility_proof_capture_plan.capture_plan(
        proof_id="community-lab-001",
        repository="https://example.invalid/enable-ai.git",
        builder_name="Example Community Lab",
    )

    assert plan["schema"] == "enable-ai/reproducibility-proof-capture-plan/1"
    assert plan["proof"] == "measurements/wp6-independent-proof/proof.json"
    assert plan["proof_template"]["schema"] == "enable-ai/reproducibility-proof/1"
    assert plan["proof_template"]["builder"]["independent"] is True
    assert plan["proof_template"]["builder"]["name"] == "Example Community Lab"
    assert set(plan["checklist_evidence"]) == validate_reproducibility_proof.REQUIRED_CHECKLIST_IDS
    assert {item["id"] for item in plan["proof_template"]["checklist"]} == (
        validate_reproducibility_proof.REQUIRED_CHECKLIST_IDS
    )
    json.dumps(plan)


def test_reproducibility_capture_plan_commands_collect_and_validate_evidence():
    plan = reproducibility_proof_capture_plan.capture_plan(
        architecture="arm64",
        update_bundle="/staged/update.tar",
    )

    assert any("villagewell-detect --probe-only" in command for command in plan["commands"])
    assert any("make test" in command for command in plan["commands"])
    assert any("make lint" in command for command in plan["commands"])
    assert any("/staged/update.tar" in command for command in plan["commands"])
    assert any("--architecture arm64" in command for command in plan["commands"])
    assert plan["commands"][-1] == (
        "python3 scripts/validate_reproducibility_proof.py "
        "measurements/wp6-independent-proof/proof.json "
        "--root measurements/wp6-independent-proof --require-independent"
    )
    assert any("--require-merged-upstream" in criterion for criterion in plan["success_criteria"])


def test_reproducibility_capture_plan_markdown_is_second_machine_runbook():
    plan = reproducibility_proof_capture_plan.capture_plan()
    markdown = reproducibility_proof_capture_plan.markdown(plan)

    assert "# WP6 Reproducibility Proof Capture Plan" in markdown
    assert "clean checkout on the second machine" in markdown
    assert "`hardware-probe-captured` -> `evidence/hardware-probe.json`" in markdown
    assert "scripts/validate_reproducibility_proof.py" in markdown
    assert '"schema": "enable-ai/reproducibility-proof/1"' in markdown
