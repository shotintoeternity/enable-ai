from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "validate_benchmark_capture", ROOT / "scripts/validate_benchmark_capture.py"
)
validate_benchmark_capture = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(validate_benchmark_capture)

AWS_PROBE = ROOT / "measurements/aws-c6i-xlarge/aws_c6i_xlarge_probe.json"
AWS_JSONL = ROOT / "measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl"


def _rows():
    return [
        json.loads(line)
        for line in AWS_JSONL.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def test_aws_cpu_capture_validates_as_a_real_benchmark():
    result = validate_benchmark_capture.validate_capture(AWS_PROBE, AWS_JSONL)

    assert result["schema"] == "enable-ai/benchmark-capture-validation/1"
    assert result["backend"] == "cpu"
    assert result["model"] == "qwen3-4b-q4_k_m"
    assert result["rows"] == 5
    assert result["quick_runs"] == 3
    assert result["thinking_wall_seconds"] > 100


def test_capture_rejects_constructed_probe(tmp_path):
    probe = json.loads(AWS_PROBE.read_text(encoding="utf-8"))
    probe["_fixture"] = {"constructed": True, "source": "test"}
    probe_path = tmp_path / "constructed_probe.json"
    probe_path.write_text(json.dumps(probe), encoding="utf-8")

    with pytest.raises(validate_benchmark_capture.CaptureError, match="constructed"):
        validate_benchmark_capture.validate_capture(probe_path, AWS_JSONL)


def test_capture_rejects_rows_with_constructed_probe(tmp_path):
    rows = _rows()
    rows[0]["probe"]["_fixture"] = {"constructed": True, "source": "test"}
    benchmark_path = tmp_path / "constructed_rows.jsonl"
    _write_jsonl(benchmark_path, rows)

    with pytest.raises(validate_benchmark_capture.CaptureError, match="constructed"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)


def test_capture_rejects_incomplete_case_set(tmp_path):
    benchmark_path = tmp_path / "missing_case.jsonl"
    _write_jsonl(benchmark_path, _rows()[:-1])

    with pytest.raises(validate_benchmark_capture.CaptureError, match="missing benchmark cases"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)


def test_capture_rejects_selection_that_no_longer_matches_probe(tmp_path):
    rows = _rows()
    rows[0]["selection"]["backend"] = "cuda"
    benchmark_path = tmp_path / "wrong_selection.jsonl"
    _write_jsonl(benchmark_path, rows)

    with pytest.raises(validate_benchmark_capture.CaptureError, match="selector decision"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)


def test_capture_rejects_mixed_endpoint_batch(tmp_path):
    rows = _rows()
    rows[0]["endpoint"] = "http://127.0.0.1:9090"
    benchmark_path = tmp_path / "mixed_endpoint.jsonl"
    _write_jsonl(benchmark_path, rows)

    with pytest.raises(validate_benchmark_capture.CaptureError, match="endpoints"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)


def test_capture_rejects_mixed_server_command_batch(tmp_path):
    rows = _rows()
    rows[0]["server"]["command_line"] = "llama-server -m other.gguf"
    benchmark_path = tmp_path / "mixed_server.jsonl"
    _write_jsonl(benchmark_path, rows)

    with pytest.raises(validate_benchmark_capture.CaptureError, match="server command"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)


def test_capture_rejects_mixed_model_size_batch(tmp_path):
    rows = _rows()
    rows[0]["model"]["size_bytes"] += 1
    benchmark_path = tmp_path / "mixed_model_size.jsonl"
    _write_jsonl(benchmark_path, rows)

    with pytest.raises(validate_benchmark_capture.CaptureError, match="model sizes"):
        validate_benchmark_capture.validate_capture(AWS_PROBE, benchmark_path)
