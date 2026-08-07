from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AWS_JSONL = ROOT / "measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl"
AWS_RETRIEVAL_SMOKE = (
    ROOT / "measurements/aws-c6i-xlarge/retrieval-grounded-answer-smoke.json"
)


def test_aws_cpu_measurement_rows_are_self_contained():
    rows = [
        json.loads(line)
        for line in AWS_JSONL.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    assert len(rows) == 5
    assert {row["schema"] for row in rows} == {"enable-ai/benchmark-row/1"}
    assert {row["selection"]["backend"] for row in rows} == {"cpu"}
    assert {row["selection"]["model_plan"]["model"] for row in rows} == {"qwen3-4b-q4_k_m"}
    assert {row["probe"]["host"]["model"] for row in rows} == {"Amazon EC2 c6i.xlarge"}
    assert {row["model"]["sha256"] for row in rows} == {
        "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"
    }
    assert all(row["server"]["command_line"] for row in rows)
    assert all(row["machine_state"]["swap_used_bytes"] == 0 for row in rows)


def test_aws_retrieval_smoke_answer_used_local_citation():
    smoke = json.loads(AWS_RETRIEVAL_SMOKE.read_text(encoding="utf-8"))

    assert smoke["schema"] == "enable-ai/grounded-answer/1"
    assert smoke["mode"] == "quick"
    assert smoke["request"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert smoke["citations"] == [
        {
            "id": "C1",
            "title": "Example Public Domain Reader",
            "section": "Fever Checklist",
            "path": "content/example-public-domain-reader.md",
            "line_start": 9,
            "line_end": 13,
            "open": "content/example-public-domain-reader.md#L9-L13",
        }
    ]
    assert "[C1]" in smoke["answer"]
    assert smoke["model_response"]["timings"]["predicted_per_second"] > 0
