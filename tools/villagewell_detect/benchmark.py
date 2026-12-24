"""Benchmark a running OpenAI-compatible local endpoint.

The benchmark harness is deliberately split from the CLI so tests can assert the artifact
shape without running a model. It records the selector's decision beside every timing row,
because a tokens/sec number detached from the backend choice is not enough to debug a hub.
"""

from __future__ import annotations

import json
import hashlib
import os
import platform
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

from . import probe as probe_module
from .select import select_backend

BENCHMARK_PLAN_SCHEMA = "enable-ai/benchmark-plan/1"
BENCHMARK_ROW_SCHEMA = "enable-ai/benchmark-row/1"

QUESTION = (
    "A village health worker has a patient with a fever of 39C for three days, a headache, "
    "and no rash. Give a short checklist of what to ask next, in plain language."
)
PASSAGE = "The rainy season in this district runs from June to September. " * 40
THINKING_CAP = 2048

CASES = (
    {
        "id": "short_question_direct",
        "prompt": QUESTION,
        "runs": 3,
        "max_tokens": 256,
        "thinking": False,
        "defeat_prompt_cache": True,
    },
    {
        "id": "retrieved_context_direct",
        "prompt": f"{PASSAGE}\n\nSummarise the above in one sentence.",
        "runs": 1,
        "max_tokens": 128,
        "thinking": False,
        "defeat_prompt_cache": True,
    },
    {
        "id": "short_question_thinking",
        "prompt": QUESTION,
        "runs": 1,
        "max_tokens": THINKING_CAP,
        "thinking": True,
        "defeat_prompt_cache": True,
    },
)


def _run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _linux_meminfo():
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            pairs = (line.split(":", 1) for line in fh if ":" in line)
            return {key.strip(): value.strip() for key, value in pairs}
    except OSError:
        return {}


def _kb_value(meminfo, field):
    try:
        return int(meminfo.get(field, "0 kB").split()[0]) * 1024
    except (ValueError, IndexError):
        return 0


def _darwin_low_power_mode():
    for args in (["pmset", "-g"], ["pmset", "-g", "custom"]):
        for line in _run(args).splitlines():
            if "lowpowermode" in line:
                return line.split()[-1]
    return "unknown"


def machine_state():
    """Return the host state that has already proven capable of moving benchmark numbers."""
    load = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)
    state = {
        "os": platform.system().lower(),
        "load_1": round(load[0], 2),
        "load_5": round(load[1], 2),
        "load_15": round(load[2], 2),
        "power_source": "unknown",
        "low_power_mode": "unknown",
        "swap_used_bytes": None,
        "process_count": None,
    }

    if platform.system() == "Darwin":
        state["power_source"] = (
            "battery" if "Battery Power" in _run(["pmset", "-g", "batt"]) else "ac"
        )
        state["low_power_mode"] = _darwin_low_power_mode()
        swap = _run(["sysctl", "-n", "vm.swapusage"])
        used = [field for field in swap.split() if field.endswith("M")]
        if len(used) >= 2:
            try:
                state["swap_used_bytes"] = int(float(used[1].rstrip("M")) * 1024 * 1024)
            except ValueError:
                pass
    elif platform.system() == "Linux":
        meminfo = _linux_meminfo()
        state["swap_used_bytes"] = _kb_value(meminfo, "SwapTotal") - _kb_value(
            meminfo, "SwapFree"
        )
        for path in (
            "/sys/class/power_supply/AC/online",
            "/sys/class/power_supply/ACAD/online",
        ):
            try:
                with open(path, encoding="utf-8") as fh:
                    state["power_source"] = "ac" if fh.read().strip() == "1" else "battery"
                break
            except OSError:
                continue

    try:
        state["process_count"] = (
            len(os.listdir("/proc")) if platform.system() == "Linux" else None
        )
    except OSError:
        state["process_count"] = None

    return state


def benchmark_cases(label):
    """Expand the benchmark cases into concrete prompts with stable metadata."""
    for case in CASES:
        for run in range(1, case["runs"] + 1):
            prompt = case["prompt"]
            if case["defeat_prompt_cache"]:
                prompt = f"[{label} {case['id']} run {run}] {prompt}"
            yield {
                "id": case["id"],
                "run": run,
                "prompt": prompt,
                "prompt_chars": len(prompt),
                "max_tokens": case["max_tokens"],
                "thinking": case["thinking"],
            }


def request_body(case):
    body = {
        "messages": [{"role": "user", "content": case["prompt"]}],
        "max_tokens": case["max_tokens"],
        "temperature": 0.7,
        "seed": 42,
        "stream": False,
    }
    if not case["thinking"]:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    return body


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model_artifact(label, path=None):
    artifact = {"label": label}
    if path:
        artifact.update(
            {
                "path": str(path),
                "file": os.path.basename(path),
                "size_bytes": os.path.getsize(path),
                "sha256": file_sha256(path),
            }
        )
    return artifact


def call_endpoint(base_url, case, timeout=600):
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=json.dumps(request_body(case)).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.load(response)
    return payload, time.monotonic() - start


def response_metrics(response):
    choice = (response.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    timings = response.get("timings") or {}
    return {
        "finish_reason": choice.get("finish_reason"),
        "content_chars": len(message.get("content") or ""),
        "reasoning_chars": len(message.get("reasoning_content") or ""),
        "prompt_tokens": timings.get("prompt_n"),
        "prompt_tokens_per_second": timings.get("prompt_per_second"),
        "generated_tokens": timings.get("predicted_n"),
        "generated_tokens_per_second": timings.get("predicted_per_second"),
    }


def benchmark_plan(probe, selection, model):
    return {
        "schema": BENCHMARK_PLAN_SCHEMA,
        "model_label": model["label"],
        "model": model,
        "selection": selection,
        "cases": [
            {
                "id": case["id"],
                "run": case["run"],
                "prompt_chars": case["prompt_chars"],
                "max_tokens": case["max_tokens"],
                "thinking": case["thinking"],
            }
            for case in benchmark_cases(model["label"])
        ],
        "probe": probe,
    }


def benchmark_row(
    model, base_url, server_command, probe, selection, case, response, wall_seconds, notes=None
):
    return {
        "schema": BENCHMARK_ROW_SCHEMA,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "model_label": model["label"],
        "model": model,
        "server": {"command_line": server_command},
        "endpoint": base_url,
        "case": {
            "id": case["id"],
            "run": case["run"],
            "prompt_chars": case["prompt_chars"],
            "max_tokens": case["max_tokens"],
            "thinking": case["thinking"],
        },
        "selection": selection,
        "probe": probe,
        "machine_state": machine_state(),
        "wall_seconds": wall_seconds,
        "metrics": response_metrics(response),
        "notes": notes or "",
    }


def load_probe(path):
    return probe_module.load(path) if path else probe_module.probe()


def select_for_probe(probe, force_backend=None):
    return select_backend(probe, force=force_backend)
