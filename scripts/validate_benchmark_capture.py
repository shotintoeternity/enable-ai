"""Validate a WP2 benchmark capture before it can count as measured.

The target benchmark table only accepts JSONL benchmark rows as measurements. This command is
the preflight check for replacing a constructed target fixture: it verifies that the probe is
not constructed, the JSONL contains the full benchmark case set, and every row carries the
same probe, selector decision, model artifact, endpoint and server command line, with
machine state recorded beside each timing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_detect import benchmark  # noqa: E402
from villagewell_detect.probe import load as load_probe  # noqa: E402
from villagewell_detect.select import select_backend  # noqa: E402


class CaptureError(ValueError):
    """The benchmark capture is malformed or failed verification."""


def _read_rows(path):
    rows = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CaptureError(f"{path}:{line_number} is invalid JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise CaptureError(f"{path}:{line_number} must be a JSON object")
        rows.append(row)
    if not rows:
        raise CaptureError(f"{path} contains no benchmark rows")
    return rows


def _require_object(parent, field, label):
    value = parent.get(field)
    if not isinstance(value, dict):
        raise CaptureError(f"{label}.{field} must be an object")
    return value


def _require_string(parent, field, label):
    value = parent.get(field)
    if not isinstance(value, str) or not value:
        raise CaptureError(f"{label}.{field} must be a non-empty string")
    return value


def _reject_constructed_probe(probe, label):
    fixture = probe.get("_fixture")
    if isinstance(fixture, dict) and fixture.get("constructed"):
        raise CaptureError(f"{label} uses constructed probe data")


def _case_key(row):
    case = _require_object(row, "case", "row")
    return (case.get("id"), case.get("run"))


def _expected_cases(model_label):
    return {
        (case["id"], case["run"]): case
        for case in benchmark.benchmark_cases(model_label)
    }


def _validate_case_set(rows, model_label):
    expected = _expected_cases(model_label)
    observed = [_case_key(row) for row in rows]
    missing = sorted(set(expected) - set(observed))
    extra = sorted(set(observed) - set(expected))
    duplicates = sorted({key for key in observed if observed.count(key) > 1})
    if missing:
        raise CaptureError(f"missing benchmark cases: {missing}")
    if extra:
        raise CaptureError(f"unexpected benchmark cases: {extra}")
    if duplicates:
        raise CaptureError(f"duplicate benchmark cases: {duplicates}")

    for row in rows:
        case = row["case"]
        expected_case = expected[_case_key(row)]
        for field in ("max_tokens", "thinking", "prompt_chars"):
            if case.get(field) != expected_case[field]:
                raise CaptureError(
                    f"case {case.get('id')} run {case.get('run')} has wrong {field}"
                )


def _validate_single_value(rows, getter, label):
    values = {getter(row) for row in rows}
    if len(values) != 1:
        raise CaptureError(f"benchmark rows disagree on {label}: {sorted(values)}")
    return next(iter(values))


def _validate_row_shape(row, index):
    label = f"row[{index}]"
    if row.get("schema") != benchmark.BENCHMARK_ROW_SCHEMA:
        raise CaptureError(f"{label}.schema must be {benchmark.BENCHMARK_ROW_SCHEMA}")
    _require_string(row, "recorded_at", label)
    _require_string(row, "model_label", label)
    _require_string(row, "endpoint", label)
    if not isinstance(row.get("wall_seconds"), (int, float)) or row["wall_seconds"] <= 0:
        raise CaptureError(f"{label}.wall_seconds must be a positive number")

    model = _require_object(row, "model", label)
    _require_string(model, "label", f"{label}.model")
    _require_string(model, "sha256", f"{label}.model")
    if not isinstance(model.get("size_bytes"), int) or model["size_bytes"] <= 0:
        raise CaptureError(f"{label}.model.size_bytes must be a positive integer")

    server = _require_object(row, "server", label)
    _require_string(server, "command_line", f"{label}.server")
    _require_object(row, "selection", label)
    _require_object(row, "probe", label)
    _require_object(row, "machine_state", label)
    metrics = _require_object(row, "metrics", label)
    if metrics.get("generated_tokens_per_second") is None:
        raise CaptureError(f"{label}.metrics.generated_tokens_per_second is required")


def validate_capture(probe_path, benchmark_path):
    probe = load_probe(probe_path)
    _reject_constructed_probe(probe, str(probe_path))

    rows = _read_rows(benchmark_path)
    for index, row in enumerate(rows, 1):
        _validate_row_shape(row, index)
        _reject_constructed_probe(row["probe"], f"row[{index}].probe")

    models = {row["model"]["label"] for row in rows}
    if len(models) != 1:
        raise CaptureError(f"benchmark rows disagree on model labels: {sorted(models)}")
    model_label = next(iter(models))
    if any(row["model_label"] != model_label for row in rows):
        raise CaptureError("row.model_label must match row.model.label in every row")

    model_hashes = {row["model"]["sha256"] for row in rows}
    if len(model_hashes) != 1:
        raise CaptureError(f"benchmark rows disagree on model hashes: {sorted(model_hashes)}")
    model_sizes = {row["model"]["size_bytes"] for row in rows}
    if len(model_sizes) != 1:
        raise CaptureError(f"benchmark rows disagree on model sizes: {sorted(model_sizes)}")
    _validate_single_value(rows, lambda row: row["endpoint"], "endpoints")
    _validate_single_value(
        rows, lambda row: row["server"]["command_line"], "server command lines"
    )

    selection = select_backend(probe)
    if any(row["probe"] != probe for row in rows):
        raise CaptureError("benchmark rows must embed the exact probe being validated")
    if any(row["selection"] != selection for row in rows):
        raise CaptureError("benchmark rows must embed the current selector decision")

    _validate_case_set(rows, model_label)

    quick_rates = [
        row["metrics"]["generated_tokens_per_second"]
        for row in rows
        if row["case"]["id"] == "short_question_direct"
    ]
    thinking = next(row for row in rows if row["case"]["id"] == "short_question_thinking")
    return {
        "schema": "enable-ai/benchmark-capture-validation/1",
        "probe": str(probe_path),
        "benchmark": str(benchmark_path),
        "backend": selection["backend"],
        "model": model_label,
        "model_sha256": next(iter(model_hashes)),
        "rows": len(rows),
        "quick_runs": len(quick_rates),
        "thinking_wall_seconds": thinking["wall_seconds"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True, help="captured probe JSON")
    parser.add_argument("--benchmark", required=True, help="benchmark JSONL rows")
    parser.add_argument("--json", action="store_true", help="print the validation result as JSON")
    args = parser.parse_args(argv)

    try:
        result = validate_capture(args.probe, args.benchmark)
    except (CaptureError, OSError) as exc:
        print(f"invalid benchmark capture: {exc}", file=sys.stderr)
        return 1

    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(
            "valid benchmark capture: {rows} rows, backend {backend}, model {model}".format(
                **result
            )
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
