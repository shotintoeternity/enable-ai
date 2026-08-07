# Target Benchmark Table

Status as of 7 August 2026. This table is generated from selector probes and benchmark JSONL:

```
python3 scripts/target_benchmark_table.py
```

Constructed fixtures describe what the selector would choose. They are not measurements.
Only rows backed by `enable-ai/benchmark-row/1` JSONL count as measured, because those rows
carry the model SHA-256, server command line, probe result, machine state and timings.

| Target | Probe | Benchmark rows | Provenance | Backend | Model | Quick answer | Retrieved context | Thinking wall | Status |
|---|---|---|---|---|---|---:|---:|---:|---|
| Tesla P40 | `tests/fixtures/hub_b_p40.json` | `missing` | constructed fixture | `cuda` | `qwen3-8b-q4_k_m` | not measured | not measured | not measured | needs real Hub B run |
| Instinct MI50 | `tests/fixtures/hub_b_mi50_stock_rocm.json` | `missing` | constructed fixture | `vulkan` | `qwen3-8b-q4_k_m` | not measured | not measured | not measured | default is Vulkan with stock ROCm; custom gfx906 ROCm still needs a run |
| RK3588 | `tests/fixtures/hub_a_rk3588.json` | `missing` | constructed fixture | `cpu` | `qwen3-4b-q4_k_m` | not measured | not measured | not measured | CPU default; Mali Vulkan is eligible but unvalidated |
| Raspberry Pi 5 | `tests/fixtures/hub_a_pi5.json` | `missing` | constructed fixture | `cpu` | `qwen3-4b-q4_k_m` | not measured | not measured | not measured | needs real Hub A run |
| CPU-only x86 | `measurements/aws-c6i-xlarge/aws_c6i_xlarge_probe.json` | `measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl` | measured | `cpu` | `qwen3-4b-q4_k_m` | 7.26 tok/s | 6.39 tok/s | 156.2 s | measured |

The x86 row is a clean CPU-only control on AWS `c6i.xlarge`, not donated target hardware.
It stays in the table because it exercises the same harness and provides the first real
CPU-only baseline. The P40, MI50, RK3588 and Pi 5 rows remain open until real machines replace
their constructed fixtures and produce JSONL with the same benchmark cases.

For a new target machine:

```
enable-ai-detect --probe-only > tests/fixtures/<target>.json
python3 scripts/benchmark_endpoint.py 8081 \
  --from tests/fixtures/<target>.json \
  --model <model-label> \
  --model-file <path-to-gguf> \
  --server-command '<exact llama-server command>' \
  --output measurements/<target>/<model>-<backend>.jsonl
python3 scripts/target_benchmark_table.py
```
