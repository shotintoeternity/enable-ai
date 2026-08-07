# AWS CPU Benchmark

The laptop is a useful development control, but it is a poor benchmark host: battery state,
Low Power Mode, GUI load and swap all moved the numbers. The first clean CPU-only control
should run on a disposable AWS VM instead.

This is still not target hardware. It does not replace the P40, MI50, RK3588, Pi 5 or
retired-office-PC measurements. It gives WP2 a clean x86_64 CPU row with the full benchmark
artifact shape, and it tests the harness on a machine that can start from a known idle state.

## Default VM

Use `c6i.xlarge` in `us-east-1` for the first run:

- 4 vCPU, 8 GiB RAM, x86_64.
- Non-burstable, unlike `t3`.
- Large enough for the selector's 4B CPU tier.
- AWS's own pricing guidance lists Linux on-demand pricing in `us-east-1` at about
  [`$0.17/hr`](https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/right-size-selection.html).

`c7i.xlarge` is also reasonable, but it is a newer CPU and slightly more expensive. Start with
`c6i.xlarge` unless the point of the run is specifically to compare generations.

## Launch

Create a temporary SSH security group for the current workstation:

```
VPC_ID=vpc-0f9a7b62e55d59e3e scripts/aws_cpu_benchmark_instance.sh create-ssh-sg
```

Save the printed `sg-...` value and pass it to launch. The group allows SSH only from the
current public IPv4 address.

```
AWS_REGION=us-east-1 \
INSTANCE_TYPE=c6i.xlarge \
SUBNET_ID=subnet-0a480c5a5af2b01e9 \
KEY_NAME=zztmmo-test-key \
SECURITY_GROUP_ID=sg-... \
scripts/aws_cpu_benchmark_instance.sh launch
```

Wait for the instance to run, then get its public IP:

```
scripts/aws_cpu_benchmark_instance.sh list
```

The instance is tagged:

```
Project=enable-ai
Task=wp2-cpu-benchmark
Name=enable-ai-wp2-cpu-benchmark
```

## Run On The VM

Copy or clone the repository, then run the remote helper:

```
cd enable-ai
scripts/run_aws_cpu_benchmark_remote.sh
```

That script installs build tools, builds llama.cpp without network-fetch support, downloads the
selected Qwen3 4B GGUF, captures a real probe, starts `llama-server` on loopback, and writes
self-contained JSONL rows.

To run only the retrieval-grounded answer smoke test on the same VM shape:

```
cd enable-ai
scripts/run_aws_retrieval_smoke_remote.sh
```

That script builds the demo content index, starts Qwen3 4B in quick mode, calls the live
OpenAI-compatible endpoint, and writes
`measurements/aws-c6i-xlarge/retrieval-grounded-answer-smoke.json`.

The manual equivalent is:

```
sudo apt-get update
sudo apt-get install -y build-essential cmake git curl ca-certificates
git clone https://github.com/ggml-org/llama.cpp.git ~/llama.cpp
cd ~/llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF
cmake --build build --config Release -j "$(nproc)" --target llama-server llama-cli
```

Download the model, record its hash, and run the server loopback-only:

```
mkdir -p ~/models ~/measurements
curl -L -o ~/models/Qwen3-4B-Q4_K_M.gguf \
  https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf
sha256sum ~/models/Qwen3-4B-Q4_K_M.gguf
~/llama.cpp/build/bin/llama-server -m ~/models/Qwen3-4B-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8081 -c 4096 -ngl 0 --no-webui
```

In a second shell:

```
python3 scripts/benchmark_endpoint.py 8081 \
  --model qwen3-4b-q4_k_m \
  --model-file ~/models/Qwen3-4B-Q4_K_M.gguf \
  --server-command '~/llama.cpp/build/bin/llama-server -m ~/models/Qwen3-4B-Q4_K_M.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 0 --no-webui' \
  --output ~/measurements/qwen3-4b-c6i-xlarge-cpu.jsonl \
  --notes 'AWS c6i.xlarge CPU-only control run; real EC2 VM, not target donated hardware.'
```

Copy the JSONL into `measurements/` or paste the rows into
[`docs/MEASUREMENTS.md`](MEASUREMENTS.md), then update `TASKS.md`.

## Cleanup

Terminate the benchmark VM as soon as the result has been copied out:

```
INSTANCE_ID=i-... scripts/aws_cpu_benchmark_instance.sh terminate
```

Then confirm no benchmark instance remains running:

```
scripts/aws_cpu_benchmark_instance.sh list
```

Finally remove the temporary security group:

```
SECURITY_GROUP_ID=sg-... scripts/aws_cpu_benchmark_instance.sh delete-sg
```
