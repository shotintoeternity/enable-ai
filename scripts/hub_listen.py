#!/usr/bin/env python3
"""The hub's listen command: a recording in, `{"text", "language"}` out, using whisper.cpp.

    hub_listen.py --model /library/models/ggml-base.bin RECORDING

Run on 23 December 2026 on the AWS build machine with whisper.cpp c331e9c, as installed by
`scripts/box_install_voice.sh`: the JSON keys below are right, and AAC, WebM, a phone video and
WAV all came through. Without `--vad-model`, 3 s of silence came back as "you" and noise as a
line of Georgian letters; with it both come back empty, which the hub shows as "didn't hear".
Whisper still names a language for nothing, so the language is dropped when the text is empty.

Still to check: real voices rather than Piper's (the Swahili test voice was too poor to judge),
and whether all of Whisper's language codes are ones `villagewell_web/words.py` knows. ffmpeg
here is handed files from strangers' phones, so keep it patched.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--whisper", default="whisper-cli")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--threads", default="4")
    parser.add_argument(
        "--vad-model",
        help="Silero VAD model (ggml-silero-*.bin); without it, silence comes back as words",
    )
    parser.add_argument(
        "--language",
        default=os.environ.get("VILLAGE_WELL_LANGUAGE") or "auto",
        help="the language spoken, when the reader chose one; the hub sets VILLAGE_WELL_LANGUAGE",
    )
    parser.add_argument("recording")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as work:
        wav = Path(work) / "in.wav"
        subprocess.run(
            [args.ffmpeg, "-loglevel", "error", "-y", "-i", args.recording,
             # Some phones hand over a video when asked for a recording; only its sound is used.
             "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            check=True,
        )
        command = [args.whisper, "-m", args.model, "-f", str(wav), "-l", args.language,
                   "-t", args.threads, "-np", "-nt", "-oj", "-of", str(Path(work) / "out")]
        if args.vad_model:
            command += ["--vad", "-vm", args.vad_model]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            sys.stderr.write(done.stderr)
            return 1
        heard = json.loads((Path(work) / "out.json").read_text(encoding="utf-8"))
    text = " ".join(part.get("text", "").strip() for part in heard.get("transcription", []))
    # Whisper still names a language when it heard nothing; it means nothing then.
    language = (heard.get("result") or {}).get("language", "") if text.strip() else ""
    json.dump({"text": text.strip(), "language": language}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
