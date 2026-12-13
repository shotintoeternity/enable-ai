#!/usr/bin/env python3
"""The hub's listen command: a recording in, `{"text", "language"}` out, using whisper.cpp.

    hub_listen.py --model /library/models/ggml-base.bin RECORDING

**Not yet run anywhere.** Written on 7 December 2026 from the whisper.cpp README: the flags
are the documented ones, and the keys read from its JSON file (`result.language`,
`transcription[].text`) are from memory and are the first thing to check on a real box. A
phone's recording is converted with ffmpeg first because whisper-cli wants 16 kHz WAV.

To check on the first real run:
- the JSON file's name (`<prefix>.json`) and the two keys read below;
- what Whisper returns for silence or noise -- any text it prints becomes a question;
- that its language codes are the ones in `enable_ai_web/words.py`;
- that ffmpeg here is being handed files from strangers' phones, so keep it patched.
"""

import argparse
import json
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
        subprocess.run(
            [args.whisper, "-m", args.model, "-f", str(wav), "-l", "auto", "-t", args.threads,
             "-np", "-nt", "-oj", "-of", str(Path(work) / "out")],
            check=True, stdout=subprocess.DEVNULL,
        )
        heard = json.loads((Path(work) / "out.json").read_text(encoding="utf-8"))
    text = " ".join(part.get("text", "").strip() for part in heard.get("transcription", []))
    language = (heard.get("result") or {}).get("language", "")
    json.dump({"text": text.strip(), "language": language}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
