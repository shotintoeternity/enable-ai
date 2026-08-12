from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "fetch_gutenberg_mirror", ROOT / "scripts/fetch_gutenberg_mirror.py"
)
fetcher = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(fetcher)


def _place(destination, work_id):
    path = Path(destination) / fetcher.MIRROR_TEXT_PATH.format(id=work_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("text\n", encoding="utf-8")


def test_only_what_is_not_already_here_is_asked_for(tmp_path):
    _place(tmp_path, 11)
    _place(tmp_path, 45)

    assert fetcher.missing([11, 45, 2600], tmp_path) == [2600]


def test_a_work_with_no_plain_text_is_not_asked_for_twice(tmp_path):
    """Over seventy-seven thousand works, retrying every permanent absence on each resume is
    a long wait for an answer already known."""
    fetcher.write_absent(tmp_path, {40})

    assert fetcher.missing([11, 40], tmp_path) == [11]
    # ...unless the caller says to try again, because a mirror can gain a file.
    assert fetcher.missing([11, 40], tmp_path, skip_absent=False) == [11, 40]


def test_the_absent_list_survives_a_round_trip(tmp_path):
    fetcher.write_absent(tmp_path, {40, 12, 900})

    assert fetcher.read_absent(tmp_path) == {12, 40, 900}


def test_no_absent_list_yet_is_not_an_error(tmp_path):
    assert fetcher.read_absent(tmp_path) == set()


def test_work_is_split_round_robin_rather_than_in_blocks():
    """File sizes span two orders of magnitude, so contiguous blocks hand one process all of
    a heavy stretch of the archive."""
    buckets = fetcher._chunks([1, 2, 3, 4, 5, 6, 7], 3)

    assert buckets == [[1, 4, 7], [2, 5], [3, 6]]
    assert sorted(work for bucket in buckets for work in bucket) == [1, 2, 3, 4, 5, 6, 7]


def test_fewer_works_than_jobs_does_not_start_empty_processes():
    assert fetcher._chunks([1, 2], 8) == [[1], [2]]


def test_each_job_gets_its_own_rsync_against_the_named_mirror(tmp_path, monkeypatch):
    commands = []

    class _Process:
        def __init__(self, command):
            commands.append(command)

        def wait(self):
            return 0

    monkeypatch.setattr(fetcher.subprocess, "Popen", _Process)
    result = fetcher.fetch(
        [1, 2, 3, 4], tmp_path, mirror="example.invalid::gutenberg-epub", jobs=2
    )

    assert result["commands"] == 2
    assert result["failures"] == 0
    for command in commands:
        assert command[0] == "rsync"
        assert command[-2] == "example.invalid::gutenberg-epub"
        assert command[-1] == str(tmp_path)
    # The work lists are temporary files and are cleaned up whatever happens.
    listings = [part for command in commands for part in command if part.startswith("--files-from=")]
    assert len(listings) == 2
    assert not any(Path(part.split("=", 1)[1]).exists() for part in listings)


def test_a_failing_rsync_is_counted_rather_than_hidden(tmp_path, monkeypatch):
    class _Process:
        def __init__(self, command):
            self.command = command

        def wait(self):
            return 23

    monkeypatch.setattr(fetcher.subprocess, "Popen", _Process)
    result = fetcher.fetch([1, 2], tmp_path, jobs=2)

    assert result["failures"] == 2
