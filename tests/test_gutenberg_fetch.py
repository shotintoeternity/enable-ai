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
        def __init__(self, command, stderr=None):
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


def test_what_is_already_at_the_destination_is_measured_not_estimated(tmp_path):
    """A resumed fetch builds its index over everything here, so the earlier gigabytes are
    part of what the next build needs room for."""
    _place(tmp_path, 11)
    _place(tmp_path, 45)
    fetcher.write_absent(tmp_path, {40})

    assert fetcher.bytes_present(tmp_path) == len("text\n") * 2 + len("40\n")


def test_free_space_is_asked_of_a_destination_that_does_not_exist_yet(tmp_path):
    """The fetch creates its destination, so on a first run the guard has to ask the disk the
    directory is about to appear on rather than fail on a missing path."""
    assert fetcher.bytes_free(tmp_path / "not" / "made" / "yet") > 0


def test_the_build_is_charged_against_the_whole_destination(tmp_path):
    """Not only against this run's share: 1.75x of what is already here plus what arrives."""
    estimate = fetcher.room_needed(10, present=1_000_000)
    text = 10 * fetcher.AVERAGE_TEXT_BYTES

    assert estimate["fetch_bytes"] == text
    assert estimate["build_bytes"] == int(1.75 * (1_000_000 + text))
    # The bytes already on disk are already spent; what has to be free is the rest.
    assert estimate["required_bytes"] == text + estimate["build_bytes"]


def test_a_fetch_that_will_not_fit_is_refused_before_a_byte_is_asked_for(tmp_path, monkeypatch):
    """The Mac ran out of disk this way on 11 August 2026: the fetch filled it, and the index
    build afterwards died with nothing left to build in."""
    started = []
    monkeypatch.setattr(fetcher.subprocess, "Popen", lambda command: started.append(command))
    monkeypatch.setattr(fetcher, "work_ids", lambda *a, **k: list(range(1, 20_001)))
    monkeypatch.setattr(fetcher, "bytes_free", lambda destination: 13_000_000_000)

    code = fetcher.main(
        ["--catalogue", str(tmp_path / "c.sqlite3"), "--destination", str(tmp_path)]
    )

    assert code == 2
    assert started == []


def test_the_refusal_names_the_numbers_and_what_would_make_it_succeed(tmp_path):
    try:
        fetcher.check_room(list(range(1, 20_001)), tmp_path, free=13_000_000_000)
    except fetcher.NotEnoughRoom as refused:
        message = str(refused)
    else:  # pragma: no cover - the guard failing to fire is the defect under test
        raise AssertionError("a 20,000-work fetch was allowed onto a 13 GB disk")

    assert "20,000 works" in message  # what was asked for
    assert "21.6 GB" in message  # what it needs, including the build
    assert "13.0 GB" in message  # what is free
    # And how much smaller a --limit would have to be to fit, rather than only that it failed.
    assert "about 12,059 works" in message
    # And the number it advises is one it would then accept, rather than one off the edge.
    fetcher.check_room(list(range(1, 12_060)), tmp_path, free=13_000_000_000)


def test_a_fetch_that_fits_is_not_refused(tmp_path):
    estimate = fetcher.check_room([1, 2, 3], tmp_path, free=100_000_000_000)

    assert estimate["free_bytes"] == 100_000_000_000
    assert estimate["works"] == 3


def test_a_failing_rsync_is_counted_rather_than_hidden(tmp_path, monkeypatch):
    class _Process:
        def __init__(self, command, stderr=None):
            self.command = command

        def wait(self):
            return 23

    monkeypatch.setattr(fetcher.subprocess, "Popen", _Process)
    result = fetcher.fetch([1, 2], tmp_path, jobs=2)

    assert result["failures"] == 2


def _rsync_saying(lines):
    """A Popen stand-in that writes rsync's own stderr into the log it was handed."""

    class _Process:
        def __init__(self, command, stderr=None):
            if stderr is not None:
                stderr.write(lines)
                stderr.flush()

        def wait(self):
            return 23 if lines else 0

    return _Process


def test_only_what_the_mirror_named_is_recorded_as_absent(tmp_path, monkeypatch):
    """The mirror says which files it does not have. Everything else that fails to arrive
    failed for a reason that will not still be true tomorrow."""
    monkeypatch.setattr(
        fetcher.subprocess,
        "Popen",
        _rsync_saying(
            'rsync: [sender] link_stat "/40/pg40.txt" (in gutenberg-epub) failed:'
            " No such file or directory (2)\n"
            "[Receiver] io timeout after 120 seconds -- exiting\n"
            "rsync error: timeout in data send/receive (code 30) at io.c(201)\n"
        ),
    )

    result = fetcher.fetch([40, 41, 42], tmp_path, jobs=1)

    assert result["reported_absent"] == {40}
    assert result["failures"] == 1


def test_a_complete_fetch_is_not_called_a_failure_for_asking_about_missing_files(
    tmp_path, monkeypatch
):
    """rsync exits 23 whenever it was asked for a file the mirror does not have, which on this
    archive is every run: 286 works have no plain-text edition. The test of a good fetch is
    what did not arrive and was not explained, not the exit status."""
    _place(tmp_path, 41)
    _place(tmp_path, 42)
    monkeypatch.setattr(fetcher, "work_ids", lambda *a, **k: [40, 41, 42])
    monkeypatch.setattr(fetcher, "bytes_free", lambda destination: 100_000_000_000)
    monkeypatch.setattr(
        fetcher.subprocess,
        "Popen",
        _rsync_saying(
            'rsync: [sender] link_stat "/40/pg40.txt" (in gutenberg-epub) failed:'
            " No such file or directory (2)\n"
            "rsync error: some files/attrs were not transferred (code 23)\n"
        ),
    )

    code = fetcher.main(
        ["--catalogue", str(tmp_path / "c.sqlite3"), "--destination", str(tmp_path)]
    )

    assert fetcher.read_absent(tmp_path) == {40}
    assert code == 0


def test_a_dropped_connection_does_not_make_a_work_permanently_absent(tmp_path, monkeypatch):
    """The defect this test exists for: on 12 August 2026 a fetch recorded 12,911 works as
    having no plain text when the mirror had named 291, because rsync processes died and
    everything they had not reached yet was written off. A resumed fetch would never have
    asked for them again, and the library would have been silently 16% short."""
    monkeypatch.setattr(fetcher, "work_ids", lambda *a, **k: [40, 41, 42])
    monkeypatch.setattr(fetcher, "bytes_free", lambda destination: 100_000_000_000)
    monkeypatch.setattr(
        fetcher.subprocess,
        "Popen",
        _rsync_saying(
            'rsync: [sender] link_stat "/40/pg40.txt" (in gutenberg-epub) failed:'
            " No such file or directory (2)\n"
            "rsync error: some files/attrs were not transferred (code 23)\n"
        ),
    )

    code = fetcher.main(
        ["--catalogue", str(tmp_path / "c.sqlite3"), "--destination", str(tmp_path)]
    )

    # Nothing arrived, but only the work the mirror named is written off.
    assert fetcher.read_absent(tmp_path) == {40}
    # ...so the next run still asks for the other two.
    assert fetcher.missing([40, 41, 42], tmp_path) == [41, 42]
    # And the run does not pass itself off as clean.
    assert code == 1
