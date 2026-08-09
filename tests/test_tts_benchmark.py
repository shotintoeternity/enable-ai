from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPER_MEASUREMENT = (
    ROOT
    / "measurements/piper-en-us-ljspeech-medium/piper-en-us-ljspeech-medium-dev-mac-onnx.json"
)


def test_piper_tts_measurement_records_artifacts_and_host_state():
    measurement = json.loads(PIPER_MEASUREMENT.read_text(encoding="utf-8"))

    assert measurement["schema"] == "enable-ai/tts-benchmark/1"
    assert measurement["runtime"]["name"] == "piper"
    assert measurement["runtime"]["package_versions"]["piper-tts"] == "1.6.0"
    assert measurement["model"]["name"] == "en_US-ljspeech-medium"
    assert measurement["model"]["model_card"].endswith(
        "/en/en_US/ljspeech/medium/MODEL_CARD"
    )
    assert measurement["model"]["model_file"]["sha256"] == (
        "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22"
    )
    assert measurement["model"]["config_file"]["sha256"] == (
        "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860"
    )
    assert measurement["probe"]["host"]["model"] == "Mac16,12"
    assert measurement["probe"]["cpu"]["model"] == "Apple M4"
    assert measurement["probe"]["memory"]["total_bytes"] == 25769803776
    assert measurement["voice"]["name"] == "en_US-ljspeech-medium"
    assert measurement["voice"]["language"]["code"] == "en_US"
    assert measurement["voice"]["sample_rate"] == 22050
    assert len(measurement["runs"]) == 3
    assert measurement["summary"]["average_real_time_factor"] < 1.0
    assert measurement["summary"]["passes_real_time"] is True
