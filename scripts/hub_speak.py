#!/usr/bin/env python3
"""The hub's speak command: text on stdin, a WAV on stdout, using Piper.

    hub_speak.py --voice en=/library/voices/en_US-ljspeech-medium.onnx LANGUAGE

The Piper call is the one `scripts/benchmark_piper_onnx.py` made for the measurement in
`measurements/piper-en-us-ljspeech-medium/`: `piper -m MODEL -c CONFIG --output-raw`, text on
stdin, signed 16-bit mono PCM out. This script only adds the WAV header. Run on 23 December 2026 on the AWS
build machine with piper-tts 1.9.2: 30 s of speech in 4.3 s, served by the hub at `/speak`. Only voices whose licence has been checked belong in `--voice`;
see docs/TTS.md. A language with no voice exits 1 and the hub shows no player for it.
"""

import argparse
import io
import json
import subprocess
import sys
import wave
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", action="append", default=[], help="LANGUAGE=MODEL.onnx")
    parser.add_argument("--piper", default="piper")
    parser.add_argument("language")
    args = parser.parse_args()

    model = dict(pair.split("=", 1) for pair in args.voice).get(args.language)
    text = sys.stdin.read().strip()
    if not model or not text:
        return 1
    config = model + ".json"
    sample_rate = json.loads(Path(config).read_text(encoding="utf-8"))["audio"]["sample_rate"]
    done = subprocess.run(
        [args.piper, "-m", model, "-c", config, "--output-raw"],
        input=text.encode("utf-8"),
        capture_output=True,
        check=False,
    )
    if done.returncode != 0 or not done.stdout:
        return 1
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(done.stdout)
    sys.stdout.buffer.write(out.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
