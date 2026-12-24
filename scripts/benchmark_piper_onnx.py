"""Benchmark a Piper ONNX voice through the local Piper CLI."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from villagewell_detect import benchmark as detect_benchmark
from villagewell_detect import probe as probe_module

SCHEMA = "enable-ai/tts-benchmark/1"
DEFAULT_TEXT = (
    "The hub can read local answers aloud without an internet connection. "
    "This benchmark checks whether the default voice is fast enough for ordinary tutoring."
)


def _version(package):
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _artifact(path):
    path = Path(path)
    return {
        "path": str(path),
        "file": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": detect_benchmark.file_sha256(path),
    }


def _load_config(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _run_synthesis(args, text, sample_rate):
    command = [
        args.piper,
        "-m",
        args.model_file,
        "-c",
        args.config_file,
        "--output-raw",
    ]
    start = time.perf_counter()
    proc = subprocess.run(
        command,
        input=text.encode("utf-8"),
        capture_output=True,
        check=False,
    )
    wall_seconds = time.perf_counter() - start
    if proc.returncode != 0:
        error = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(error or f"piper exited with {proc.returncode}")

    # Piper raw output is signed 16-bit mono PCM.
    samples = len(proc.stdout) // 2
    audio_seconds = samples / sample_rate
    return {
        "wall_seconds": round(wall_seconds, 6),
        "sample_rate": sample_rate,
        "samples": int(samples),
        "audio_seconds": round(audio_seconds, 6),
        "real_time_factor": round(wall_seconds / audio_seconds, 6),
        "audio_seconds_per_wall_second": round(audio_seconds / wall_seconds, 6),
        "chars_per_wall_second": round(len(text) / wall_seconds, 6),
    }


def benchmark(args):
    config = _load_config(args.config_file)
    sample_rate = int(config["audio"]["sample_rate"])

    for _ in range(args.warmup_runs):
        _run_synthesis(args, args.text, sample_rate)

    runs = [
        {"run": run, **_run_synthesis(args, args.text, sample_rate)}
        for run in range(1, args.runs + 1)
    ]
    average_rtf = sum(run["real_time_factor"] for run in runs) / len(runs)
    average_audio_rate = sum(run["audio_seconds_per_wall_second"] for run in runs) / len(runs)

    return {
        "schema": SCHEMA,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "runtime": {
            "name": "piper",
            "package_versions": {
                "piper-tts": _version("piper-tts"),
                "onnxruntime": _version("onnxruntime"),
            },
            "command_line": " ".join(sys.argv),
        },
        "voice": {
            "name": args.voice_name,
            "language": config.get("language"),
            "quality": config.get("audio", {}).get("quality"),
            "phoneme_type": config.get("phoneme_type"),
            "sample_rate": sample_rate,
        },
        "model": {
            "name": args.voice_name,
            "source": args.source,
            "model_file": _artifact(args.model_file),
            "config_file": _artifact(args.config_file),
            "model_card": args.model_card,
        },
        "request": {
            "text": args.text,
            "text_chars": len(args.text),
            "warmup_runs": args.warmup_runs,
            "measured_runs": args.runs,
        },
        "probe": probe_module.probe(),
        "machine_state": detect_benchmark.machine_state(),
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "runs": runs,
        "summary": {
            "average_real_time_factor": round(average_rtf, 6),
            "average_audio_seconds_per_wall_second": round(average_audio_rate, 6),
            "passes_real_time": average_rtf < 1.0,
        },
        "notes": args.notes,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Benchmark a Piper ONNX voice.")
    parser.add_argument("--piper", default=".venv/bin/piper", help="piper executable path")
    parser.add_argument("--model-file", required=True, help="Piper voice ONNX path")
    parser.add_argument("--config-file", required=True, help="Piper voice ONNX JSON config")
    parser.add_argument("--voice-name", default="en_US-ljspeech-medium")
    parser.add_argument(
        "--source",
        default="https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/ljspeech/medium",
    )
    parser.add_argument(
        "--model-card",
        default="https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD",
    )
    parser.add_argument("--text", default=DEFAULT_TEXT)
    parser.add_argument("--warmup-runs", type=int, default=1)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--notes", default="")
    parser.add_argument("--output", default="-", help="JSON output path; default stdout")
    args = parser.parse_args(argv)

    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.warmup_runs < 0:
        parser.error("--warmup-runs must be non-negative")

    result = benchmark(args)

    if args.output == "-":
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
