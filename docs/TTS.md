# Text To Speech

**Decision:** the default text-to-speech stack is **Piper** with the
`en_US-ljspeech-medium` voice for the first image.

This is a per-voice decision. Piper has broad language coverage, small ONNX voice files and
fast CPU inference, but its own voice documentation says every voice's `MODEL_CARD` must be
checked because some voices may carry restrictive terms. The default image therefore does not
ship "any Piper voice"; it ships the reviewed voice named here.

## Default Voice

Checked on **7 August 2026**.

| Field | Value |
|---|---|
| Runtime | [Piper](https://github.com/OHF-Voice/piper1-gpl), GPL-3.0 |
| Voice repository | [`rhasspy/piper-voices`](https://huggingface.co/rhasspy/piper-voices), MIT |
| Default voice | [`en_US-ljspeech-medium`](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/ljspeech/medium) |
| Voice model card | [`MODEL_CARD`](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/ljspeech/medium/MODEL_CARD) |
| Dataset | LJ Speech |
| Dataset licence named by model card | Public domain |

The `lessac` voices are **not** the default. Their model card points at a research licence
with click-through, manual approval and research-only language, which fails the default-image
test even though the generated Piper voice file is easy to download. `en_US-ljspeech-medium`
is the first reviewed voice because its model card names a public-domain dataset and the
voice is trained from scratch.

## Licence Check

| Condition | Piper + `en_US-ljspeech-medium` result |
|---|---|
| OSI-approved or DFSG-free licence | Pass for runtime and voice repository: GPL-3.0 and MIT. |
| Redistributable without partner click-through terms | Pass for this voice artifact; the source training dataset is public domain per the model card. |
| No field-of-use restriction | Pass for this reviewed voice. Other Piper voices must not inherit this decision. |
| No account, click-through or token required | Pass: ONNX model and JSON config were downloaded anonymously from Hugging Face. |

GPL-3.0 is acceptable in the Debian-based hub image, but it is a distribution obligation. The
image build must ship the Piper licence text and provide corresponding source or a compliant
source offer for the exact runtime package it includes.

## Coverage Rule

Piper lists 35 supported languages. That is the main reason to prefer it over Kokoro for this
project: the hub is likely to need a usable voice in more than the handful of strongest
Kokoro languages.

The operational rule is:

- Use `en_US-ljspeech-medium` as the default English voice.
- Add other Piper voices only after their exact `MODEL_CARD` and upstream dataset licence are
  checked against [`LICENSING.md`](LICENSING.md).
- Do not use `lessac`, `ryan`, or any voice with research-only, non-commercial, click-through
  or unclear upstream terms in the default image.

## First Benchmark

The first local benchmark was a CPU/ONNX run on a development Mac. It proves the selected
voice runs locally, records artifact hashes, and is comfortably faster than real time on this
machine.

| Artifact | Value |
|---|---|
| Measurement | [`measurements/piper-en-us-ljspeech-medium/piper-en-us-ljspeech-medium-dev-mac-onnx.json`](../measurements/piper-en-us-ljspeech-medium/piper-en-us-ljspeech-medium-dev-mac-onnx.json) |
| Host | Mac16,12, Apple M4, 10 cores, 24 GB RAM |
| State | Battery power, low-power mode on, 6.39 GiB swap used |
| Runtime | `piper-tts` 1.6.0, `onnxruntime` 1.28.0 |
| Model file | `en_US-ljspeech-medium.onnx`, SHA-256 `6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22` |
| Config file | `en_US-ljspeech-medium.onnx.json`, SHA-256 `141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860` |
| Result | 8.59 seconds of audio took 2.33 seconds on average; real-time factor 0.27. |

Reproduce the measurement:

```sh
pip install piper-tts
curl -L --fail --show-error --output measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx
curl -L --fail --show-error --output measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx.json \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx.json
python scripts/benchmark_piper_onnx.py \
  --model-file measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx \
  --config-file measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx.json \
  --output measurements/piper-en-us-ljspeech-medium/piper-en-us-ljspeech-medium-dev-mac-onnx.json
```

Target-hardware TTS measurements still belong in WP2/WP5 before promising live narration on
every hub tier. The WP3 blocker is closed because the default runtime and exact voice now
pass the licensing test and have a repeatable first benchmark.
