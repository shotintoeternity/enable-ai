"""Time a running llama-server, and record the machine state each number was taken under.

    llama-server -m MODEL.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 99 --no-webui
    python3 scripts/measure_endpoint.py 8081 qwen3-1.7b-q8_0

This is the by-hand version, and it is deliberately not the benchmark harness WP2 owes. It
takes six timings from one already-running server and prints them; it does not manage models,
pick backends, or write a table.

It exists in this shape because of what the first pass at it got wrong. That pass recorded
tokens/sec and nothing else, and the same model on the same machine reported 33 tok/s and then
16 tok/s an hour later — the difference being a virtual machine, a battery and a full swap
file, none of which was written down. So the state goes on every row here, and the harness that
replaces this has to keep doing it. See docs/MEASUREMENTS.md.

Standard library only, like everything else in this repository: a hub is built on a link we
cannot assume exists.
"""

import json
import os
import platform
import subprocess
import sys
import time
import urllib.request

QUESTION = (
    "A village health worker has a patient with a fever of 39C for three days, a headache, "
    "and no rash. Give a short checklist of what to ask next, in plain language."
)
PASSAGE = "The rainy season in this district runs from June to September. " * 40

#: Generous enough that a reasoning model finishes rather than truncating. A run that stops on
#: `length` measured the cap, not the model, and its wall clock is a floor.
THINKING_CAP = 2048


def _run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def state():
    """Load, power source, low-power mode and swap — the four that moved the numbers."""
    parts = [f"load {os.getloadavg()[0]:.1f}"]

    if platform.system() == "Darwin":
        parts.append("battery" if "Battery Power" in _run(["pmset", "-g", "batt"]) else "AC")
        lpm = [l.split()[-1] for l in _run(["pmset", "-g"]).splitlines() if "lowpowermode" in l]
        parts.append(f"low-power-mode {lpm[0] if lpm else '?'}")
        swap = _run(["sysctl", "-n", "vm.swapusage"])
        used = [f for f in swap.split() if f.endswith("M")]
        if len(used) >= 2:
            parts.append(f"swap used {used[1]}")
    else:
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                mem = dict(
                    (k.strip(), v.strip()) for k, v in
                    (line.split(":", 1) for line in fh if ":" in line)
                )
            total = int(mem.get("SwapTotal", "0 kB").split()[0])
            free = int(mem.get("SwapFree", "0 kB").split()[0])
            parts.append(f"swap used {(total - free) // 1024} MB")
        except (OSError, ValueError, IndexError):
            parts.append("swap unknown")
        try:
            with open("/sys/class/power_supply/AC/online", encoding="utf-8") as fh:
                parts.append("AC" if fh.read().strip() == "1" else "battery")
        except OSError:
            pass

    return ", ".join(parts)


def call(port, content, max_tokens, thinking):
    body = {
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "temperature": 0.7,
        "seed": 42,
        "stream": False,
    }
    if not thinking:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    start = time.monotonic()
    return json.load(urllib.request.urlopen(req)), time.monotonic() - start


def row(label, resp, wall):
    timings = resp["timings"]
    # Under ~10 tokens the server served a cached prefix and the prompt rate is meaningless.
    rate = f"{timings['prompt_per_second']:.0f}" if timings["prompt_n"] > 10 else "cached"
    print(
        f"{label:30} prompt {timings['prompt_n']:>4} @ {rate:>6} tok/s | "
        f"gen {timings['predicted_n']:>4} @ {timings['predicted_per_second']:5.1f} tok/s | "
        f"wall {wall:6.2f}s | {state()}"
    )


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    port, label = argv

    print(f"### {label}")
    # Each prompt carries a nonce, so the server's prompt cache cannot turn a cold run warm.
    for run in (1, 2, 3):
        resp, wall = call(port, f"[{label} {run}] {QUESTION}", 256, thinking=False)
        row(f"question, cold, run {run}", resp, wall)

    resp, wall = call(
        port, f"[{label}] {PASSAGE}\n\nSummarise the above in one sentence.", 128, thinking=False
    )
    row("long passage, cold", resp, wall)

    resp, wall = call(port, f"[{label} thinking] {QUESTION}", THINKING_CAP, thinking=True)
    row("question, THINKING ON", resp, wall)
    message = resp["choices"][0]["message"]
    finish = resp["choices"][0].get("finish_reason")
    print(
        f"{'':30} reasoning {len(message.get('reasoning_content') or '')} chars, "
        f"answer {len(message.get('content') or '')} chars, finish {finish}"
        + ("  <- hit the cap; wall clock is a floor" if finish == "length" else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
