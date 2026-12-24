"""Print the WP2 target-hardware benchmark table.

The table is intentionally conservative: constructed fixtures can describe the selector's
planned backend and model, but only benchmark JSONL rows count as measurements.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_detect.probe import load  # noqa: E402
from villagewell_detect.select import select_backend  # noqa: E402


TARGETS = (
    {
        "id": "p40",
        "target": "Tesla P40",
        "probe": "tests/fixtures/hub_b_p40.json",
        "benchmark": None,
        "note": "needs real Hub B run",
    },
    {
        "id": "mi50",
        "target": "Instinct MI50",
        "probe": "tests/fixtures/hub_b_mi50_stock_rocm.json",
        "benchmark": None,
        "note": "default is Vulkan with stock ROCm; custom gfx906 ROCm still needs a run",
    },
    {
        "id": "rk3588",
        "target": "RK3588",
        "probe": "tests/fixtures/hub_a_rk3588.json",
        "benchmark": None,
        "note": "CPU default; Mali Vulkan is eligible but unvalidated",
    },
    {
        "id": "pi5",
        "target": "Raspberry Pi 5",
        "probe": "tests/fixtures/hub_a_pi5.json",
        "benchmark": None,
        "note": "needs real Hub A run",
    },
    {
        "id": "x86_cpu",
        "target": "CPU-only x86",
        "probe": "measurements/aws-c6i-xlarge/aws_c6i_xlarge_probe.json",
        "benchmark": "measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl",
        "note": "real AWS c6i.xlarge control, not donated target hardware",
    },
)


def markdown_document(rows):
    return """# Target Benchmark Table

Status is generated from selector probes and benchmark JSONL:

```
python3 scripts/target_benchmark_table.py --document
```

Constructed fixtures describe what the selector would choose. They are not measurements.
Only rows backed by `enable-ai/benchmark-row/1` JSONL count as measured, because those rows
carry the model SHA-256, server command line, probe result, machine state and timings.

{table}

The x86 row is a clean CPU-only control on AWS `c6i.xlarge`, not donated target hardware.
It stays in the table because it exercises the same harness and provides the first real
CPU-only baseline. The P40, MI50, RK3588 and Pi 5 rows remain open until real machines replace
their constructed fixtures and produce JSONL with the same benchmark cases.

For a target-specific capture plan:

```
python3 scripts/target_benchmark_capture_plan.py p40 --model-file models/Qwen3-8B-Q4_K_M.gguf
```

To audit the remaining capture queue:

```
make target-benchmark-capture-status
```
""".format(table=markdown_table(rows))


def _read_rows(path):
    if path is None:
        return []
    rows = []
    for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _validate_benchmark_rows(path, rows):
    if not rows:
        raise ValueError(f"{path} contains no benchmark rows")

    schemas = {row.get("schema") for row in rows}
    if schemas != {"enable-ai/benchmark-row/1"}:
        raise ValueError(f"{path} contains unexpected schemas: {sorted(schemas)}")
    if any(row.get("probe", {}).get("_fixture", {}).get("constructed") for row in rows):
        raise ValueError(f"{path} uses constructed probe data; it cannot count as measured")
    if any(not row.get("server", {}).get("command_line") for row in rows):
        raise ValueError(f"{path} has a row without the server command line")
    if any(not row.get("model", {}).get("sha256") for row in rows):
        raise ValueError(f"{path} has a row without the model SHA-256")


def _fixture_provenance(probe):
    fixture = probe.get("_fixture")
    if not fixture:
        return "real capture"
    if fixture.get("constructed"):
        return "constructed fixture"
    return "real capture"


def _fmt_rate(value):
    return "not measured" if value is None else f"{value:.2f} tok/s"


def _fmt_wall(value):
    return "not measured" if value is None else f"{value:.1f} s"


def _median_metric(rows, case_id, field):
    values = [
        row["metrics"][field]
        for row in rows
        if row.get("case", {}).get("id") == case_id
        and row.get("metrics", {}).get(field) is not None
    ]
    return statistics.median(values) if values else None


def _single_top_level_metric(rows, case_id, field):
    values = [
        row[field]
        for row in rows
        if row.get("case", {}).get("id") == case_id and row.get(field) is not None
    ]
    if not values:
        return None
    if len(values) != 1:
        raise ValueError(f"expected one {case_id} row, found {len(values)}")
    return values[0]


def table_rows():
    rows = []
    for target in TARGETS:
        probe = load(ROOT / target["probe"])
        selection = select_backend(probe)
        benchmark_rows = _read_rows(target["benchmark"])
        measured = bool(benchmark_rows)
        if measured:
            _validate_benchmark_rows(target["benchmark"], benchmark_rows)
            provenance = "measured"
            row_selection = benchmark_rows[0]["selection"]
            model = benchmark_rows[0]["model"]["label"]
            quick_rate = _median_metric(
                benchmark_rows, "short_question_direct", "generated_tokens_per_second"
            )
            retrieved_rate = _median_metric(
                benchmark_rows, "retrieved_context_direct", "generated_tokens_per_second"
            )
            thinking_wall = _single_top_level_metric(
                benchmark_rows, "short_question_thinking", "wall_seconds"
            )
            backend = row_selection["backend"]
        else:
            provenance = _fixture_provenance(probe)
            model = selection["model_plan"]["model"]
            quick_rate = retrieved_rate = thinking_wall = None
            backend = selection["backend"]

        rows.append(
            {
                "target": target["target"],
                "probe": target["probe"],
                "benchmark": target["benchmark"] or "missing",
                "provenance": provenance,
                "backend": backend,
                "model": model,
                "quick_rate": quick_rate,
                "retrieved_rate": retrieved_rate,
                "thinking_wall": thinking_wall,
                "status": "measured" if measured else target["note"],
            }
        )
    return rows


def markdown_table(rows):
    lines = [
        "| Target | Probe | Benchmark rows | Provenance | Backend | Model | Quick answer | Retrieved context | Thinking wall | Status |",
        "|---|---|---|---|---|---|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            "| {target} | `{probe}` | `{benchmark}` | {provenance} | `{backend}` | `{model}` | "
            "{quick} | {retrieved} | {thinking} | {status} |".format(
                target=row["target"],
                probe=row["probe"],
                benchmark=row["benchmark"],
                provenance=row["provenance"],
                backend=row["backend"],
                model=row["model"],
                quick=_fmt_rate(row["quick_rate"]),
                retrieved=_fmt_rate(row["retrieved_rate"]),
                thinking=_fmt_wall(row["thinking_wall"]),
                status=row["status"],
            )
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the summary rows as JSON")
    parser.add_argument("--document", action="store_true", help="emit the full Markdown document")
    parser.add_argument("--write", help="write the full Markdown document to this path")
    args = parser.parse_args(argv)

    rows = table_rows()
    if args.write:
        Path(args.write).write_text(markdown_document(rows), encoding="utf-8")
    elif args.json:
        json.dump(rows, sys.stdout, indent=2)
        sys.stdout.write("\n")
    elif args.document:
        print(markdown_document(rows))
    else:
        print(markdown_table(rows))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
