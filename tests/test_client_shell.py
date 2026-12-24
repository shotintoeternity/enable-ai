from __future__ import annotations

import io
import json
from pathlib import Path

from villagewell_client import CLIENT_REQUEST_SCHEMA
from villagewell_client.shell import (
    ClientEndpointError,
    ClientShellError,
    _streaming_chat_response,
    call_chat_completion,
    client_status,
    load_record,
    queue_prompt,
    render_record,
    sync_once,
)

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "TASKS.md"
DOC = ROOT / "docs/CLIENT.md"
ANDROID_DOC = ROOT / "docs/CLIENT_ANDROID_TERMUX.md"
LINUX_DOC = ROOT / "docs/CLIENT_LINUX_LAPTOP.md"


def test_prompt_is_queued_locally_before_any_hub_contact(tmp_path):
    record = queue_prompt(
        tmp_path,
        "Translate this sentence",
        request_id="req-001",
        created_at="2026-08-08T00:00:00Z",
    )

    assert record["schema"] == CLIENT_REQUEST_SCHEMA
    assert record["status"] == "queued"
    assert record["request"]["model"] == "qwen3-4b-quick"
    assert record["request"]["stream"] is True
    assert record["request"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert (tmp_path / "outbox" / "req-001.json").exists()
    assert client_status(tmp_path)["counts"]["queued"] == 1


def test_request_id_cannot_escape_spool(tmp_path):
    try:
        queue_prompt(
            tmp_path,
            "This should not write outside the spool",
            request_id="../escape",
            created_at="2026-08-08T00:00:00Z",
        )
    except ClientShellError as exc:
        assert "invalid request_id" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("unsafe request_id was accepted")

    assert not (tmp_path.parent / "escape.json").exists()


def test_failed_sync_keeps_request_for_retry(monkeypatch, tmp_path):
    queue_prompt(
        tmp_path,
        "Will the hub answer later?",
        request_id="req-002",
        created_at="2026-08-08T00:00:00Z",
    )

    def offline(endpoint, body, timeout=120):
        raise ClientEndpointError("connection refused")

    monkeypatch.setattr("villagewell_client.shell.call_chat_completion", offline)

    result = sync_once(
        tmp_path,
        "http://127.0.0.1:8080",
        now="2026-08-08T00:01:00Z",
    )
    record = load_record(tmp_path, "req-002")

    assert result["failed"] == 1
    assert result["counts"]["failed"] == 1
    assert record["status"] == "failed"
    assert record["attempts"] == 1
    assert "connection refused" in record["last_error"]
    assert (tmp_path / "outbox" / "req-002.json").exists()


def test_sync_moves_answered_request_out_of_outbox(monkeypatch, tmp_path):
    queue_prompt(
        tmp_path,
        "What should I ask a fever patient?",
        request_id="req-003",
        created_at="2026-08-08T00:00:00Z",
    )

    def fake_completion(endpoint, body, timeout=120):
        assert endpoint == "http://hub.local:8080"
        assert body["messages"][0]["content"] == "What should I ask a fever patient?"
        return {
            "choices": [{"message": {"content": "Ask how long the fever has lasted."}}],
        }, 0.5

    monkeypatch.setattr("villagewell_client.shell.call_chat_completion", fake_completion)

    result = sync_once(
        tmp_path,
        "http://hub.local:8080",
        now="2026-08-08T00:02:00Z",
    )
    record = load_record(tmp_path, "req-003")

    assert result["synced"] == 1
    assert result["counts"]["answered"] == 1
    assert record["status"] == "answered"
    assert record["answer"] == "Ask how long the fever has lasted."
    assert render_record(record) == "Ask how long the fever has lasted."
    assert not (tmp_path / "outbox" / "req-003.json").exists()
    assert (tmp_path / "answered" / "req-003.json").exists()


def test_streaming_openai_response_accumulates_delta_text():
    lines = [
        b'data: {"choices":[{"delta":{"content":"Ask "}}]}\n',
        b'data: {"choices":[{"delta":{"content":"about fever."},"finish_reason":"stop"}]}\n',
        b"data: [DONE]\n",
    ]

    response = _streaming_chat_response(io.BytesIO(b"".join(lines)))

    assert response["streamed"] is True
    assert response["chunk_count"] == 2
    assert response["choices"][0]["message"]["content"] == "Ask about fever."


def test_dropped_stream_preserves_partial_answer(monkeypatch, tmp_path):
    queue_prompt(
        tmp_path,
        "Explain the clinic schedule",
        request_id="req-004",
        created_at="2026-08-08T00:00:00Z",
    )

    def broken_stream(endpoint, body, timeout=120):
        raise ClientEndpointError("timed out", partial_answer="The clinic opens")

    monkeypatch.setattr("villagewell_client.shell.call_chat_completion", broken_stream)

    sync_once(
        tmp_path,
        "http://hub.local:8080",
        now="2026-08-08T00:03:00Z",
    )
    record = load_record(tmp_path, "req-004")

    assert record["status"] == "failed"
    assert record["partial_answer"] == "The clinic opens"
    assert render_record(record) == "The clinic opens"


def test_real_stream_failure_keeps_partial_answer(monkeypatch):
    class BrokenStream:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"Partial"}}]}\n'
            raise OSError("link dropped")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout=120: BrokenStream())

    try:
        call_chat_completion(
            "http://hub.local:8080",
            {"model": "qwen3-4b-quick", "messages": [], "stream": True},
        )
    except ClientEndpointError as exc:
        assert "link dropped" in str(exc)
        assert exc.partial_answer == "Partial"
    else:  # pragma: no cover
        raise AssertionError("dropped stream was accepted")


def test_wp5_client_shell_task_is_marked_done_with_artifacts():
    tasks = TASKS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "- [x] WP5: Offline-first client shell" in tasks
    assert "villagewell-client ask" in doc
    assert "make client-shell-demo" in doc


def test_android_termux_install_notes_are_recorded_as_first_device_class():
    tasks = TASKS.read_text(encoding="utf-8")
    client_doc = DOC.read_text(encoding="utf-8")
    android_doc = ANDROID_DOC.read_text(encoding="utf-8")

    assert "- [x] WP5: First concrete client device class install notes for Android/Termux" in tasks
    assert "docs/CLIENT_ANDROID_TERMUX.md" in tasks
    assert "CLIENT_ANDROID_TERMUX.md" in client_doc
    assert "Status as of 9 August 2026: first concrete WP5 device class" in android_doc
    assert "pkg install python git" in android_doc
    assert "alias villagewell-client='python -m villagewell_client.cli'" in android_doc
    assert "villagewell-client sync" in android_doc


def test_linux_laptop_install_notes_are_recorded_as_second_device_class():
    tasks = TASKS.read_text(encoding="utf-8")
    client_doc = DOC.read_text(encoding="utf-8")
    linux_doc = LINUX_DOC.read_text(encoding="utf-8")

    assert "- [x] WP5: Second concrete client device class install notes for Linux laptops" in tasks
    assert "docs/CLIENT_LINUX_LAPTOP.md" in tasks
    assert "CLIENT_LINUX_LAPTOP.md" in client_doc
    assert "Status as of 9 August 2026: second concrete WP5 device class" in linux_doc
    assert "sudo apt-get install -y python3 git" in linux_doc
    assert "alias villagewell-client='python3 -m villagewell_client.cli'" in linux_doc
    assert "villagewell-client sync" in linux_doc
