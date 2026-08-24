"""What `enable-ai-grow-library` decides, against a fake disk.

The program itself runs on a hub and repartitions a disk, which is not a thing a test suite
does. Every side effect goes through one `runner`, so what is exercised here is the real
decision logic and the real command sequence -- the same file that is installed into the image
-- with the commands answered rather than run.

The thing worth testing hardest is not growing. A resize that runs twice is a partition table
rewritten on every boot of every hub forever, and the argument that it will not is entirely
about geometry, so the geometry is what is checked.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import hub_grow_library as grow  # noqa: E402

MIB = 1024 * 1024
SECTOR = grow.SECTOR_BYTES


def _sectors(mib):
    return mib * MIB // SECTOR


def table(library_size_mib, extra_after=None):
    """The image's own layout, as `sfdisk --json` reports it."""
    parts = [
        {"node": "/dev/vda1", "start": _sectors(1), "size": _sectors(128)},
        {"node": "/dev/vda2", "start": _sectors(129), "size": _sectors(1536)},
        {"node": "/dev/vda3", "start": _sectors(1665), "size": _sectors(1536)},
        {"node": "/dev/vda4", "start": _sectors(3201), "size": _sectors(256)},
        {"node": "/dev/vda5", "start": _sectors(3457), "size": _sectors(library_size_mib)},
    ]
    if extra_after:
        parts.append(
            {
                "node": "/dev/vda6",
                "start": _sectors(3457 + library_size_mib),
                "size": _sectors(extra_after),
            }
        )
    return {"partitiontable": {"label": "gpt", "device": "/dev/vda", "partitions": parts}}


class Runner:
    """Answers the commands the program runs, and records them in order."""

    def __init__(self, disk_mib, library_mib=512, extra_after=None, fail=None, label="/dev/vda5"):
        self.disk_mib = disk_mib
        self.library_mib = library_mib
        self.extra_after = extra_after
        self.fail = fail or {}
        self.label = label
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append(list(command))
        name = command[0]
        if name in self.fail:
            return subprocess.CompletedProcess(command, 1, "", self.fail[name])
        if name == "blkid":
            return subprocess.CompletedProcess(command, 0, self.label + "\n", "")
        if name == "sfdisk" and "--json" in command:
            out = json.dumps(table(self.library_mib, self.extra_after))
            return subprocess.CompletedProcess(command, 0, out, "")
        if name == "blockdev":
            return subprocess.CompletedProcess(command, 0, str(_sectors(self.disk_mib)) + "\n", "")
        if name == "sfdisk" and "-N" in command:
            # The grow itself: from here on the table says the partition fills the disk.
            self.library_mib = self.disk_mib - 3457
            return subprocess.CompletedProcess(command, 0, "", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    def ran(self, name, *contains):
        for call in self.calls:
            if call[0] == name and all(part in call for part in contains):
                return True
        return False


# -- naming the disk --------------------------------------------------------------------


@pytest.mark.parametrize(
    "device, disk, number",
    [
        ("/dev/vda5", "/dev/vda", 5),
        ("/dev/sda12", "/dev/sda", 12),
        # NVMe and mmc put a `p` between the disk and the partition number, and a hub is far
        # more likely to boot off one of those than off the emulator's `vda`. Splitting this
        # wrong does not fail loudly: it names a disk that exists and repartitions it.
        ("/dev/nvme0n1p5", "/dev/nvme0n1", 5),
        ("/dev/mmcblk0p5", "/dev/mmcblk0", 5),
        ("/dev/nvme1n2p13", "/dev/nvme1n2", 13),
    ],
)
def test_a_partition_device_is_split_from_the_disk_it_is_on(device, disk, number):
    assert grow.split_partition_device(device) == (disk, number)


def test_something_that_is_not_a_partition_is_refused():
    with pytest.raises(grow.GrowError):
        grow.split_partition_device("/dev/vda")


# -- when it grows and when it does not -------------------------------------------------


def test_the_image_written_to_a_large_disk_grows(tmp_path):
    """4 GiB of image on a 1 TB disk: the case this exists for."""
    runner = Runner(disk_mib=953_674)  # ~1 TB
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["grown"] is True
    assert report["outcome"] == "grown"
    # The order is the whole of the correctness argument: the backup header has to move before
    # the partition can extend past where the image ended, the kernel has to be told the table
    # changed before resize2fs will look at the device, and the filesystem grows last so a
    # power cut leaves a large partition holding a small filesystem rather than the reverse.
    assert report["steps"] == [
        "relocate-gpt-backup",
        "extend-partition",
        "reread-partition-table",
        "check-filesystem",
        "resize-filesystem",
    ]
    assert runner.ran("sfdisk", "--relocate", "gpt-bak-std", "/dev/vda")
    assert runner.ran("resize2fs", "/dev/vda5")


def test_a_hub_that_already_fills_its_disk_does_nothing(tmp_path):
    """The second boot, and every boot after it. This is the idempotency argument, and it is
    geometry rather than a marker file -- a marker would have to live on `/state`, which is a
    partition this runs before trusting."""
    runner = Runner(disk_mib=3457 + 512)
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["grown"] is False
    assert report["outcome"] == "already-fills-disk"
    assert not runner.ran("sfdisk", "--relocate", "gpt-bak-std", "/dev/vda")
    assert not runner.ran("resize2fs", "/dev/vda5")


def test_a_disk_a_rounding_error_larger_than_the_image_is_left_alone(tmp_path):
    """Disks are sold in decimal gigabytes and partitioned in binary ones. A card a few MiB
    larger than the image is not a hub that needs its partition table rewritten every boot."""
    runner = Runner(disk_mib=3457 + 512 + 32)
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["outcome"] == "already-fills-disk"
    assert report["free_bytes_after"] == 32 * MIB


def test_growing_twice_is_the_same_as_growing_once(tmp_path):
    """Run it, then run it again against the disk the first run left behind."""
    runner = Runner(disk_mib=953_674)
    first = grow.run(root=str(tmp_path), runner=runner)
    calls_after_first = len(runner.calls)
    second = grow.run(root=str(tmp_path), runner=runner)

    assert first["grown"] is True
    assert second["grown"] is False
    assert second["outcome"] == "already-fills-disk"
    # The second run reads the geometry and stops. Nothing it did wrote to the disk.
    for call in runner.calls[calls_after_first:]:
        assert call[0] in ("blkid", "sfdisk", "blockdev"), call
        assert "-N" not in call


def test_a_library_that_is_not_the_last_partition_is_left_alone(tmp_path):
    """There is nothing to grow into, and shuffling partitions to make room is a data-moving
    operation this refuses to do on a hub nobody is standing at."""
    runner = Runner(disk_mib=953_674, extra_after=1024)
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["grown"] is False
    assert report["outcome"] == "not-last-partition"
    assert not runner.ran("resize2fs", "/dev/vda5")


# -- when it cannot ---------------------------------------------------------------------


def test_a_hub_with_no_library_partition_says_so_and_does_not_fail_the_boot(tmp_path):
    runner = Runner(disk_mib=953_674, fail={"blkid": "not found"})
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["outcome"] == "failed"
    assert "library" in report["error"]


def test_a_failed_grow_is_recorded_and_is_not_a_rollback_trigger(tmp_path):
    """The other slot is on the same disk with the same geometry, so promoting it cannot fix
    this. The hub boots on the library it has and the record says why."""
    runner = Runner(disk_mib=953_674, fail={"resize2fs": "device busy"})
    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["grown"] is False
    assert report["outcome"] == "failed"
    assert "device busy" in report["error"]

    written = json.loads((tmp_path / grow.GROW_REPORT).read_text(encoding="utf-8"))
    assert written["outcome"] == "failed"


def test_the_exit_status_is_zero_whatever_happened(tmp_path, monkeypatch):
    """A unit that fails here is a boot that looks broken over something that leaves the hub
    working. The record is where this is meant to be noticed."""
    monkeypatch.setattr(grow, "run", lambda **kwargs: {"outcome": "failed", "partition": None})
    assert grow.main(["--root", str(tmp_path)]) == 0


# -- what it leaves behind ---------------------------------------------------------------


def test_the_record_says_what_was_there_and_what_it_became(tmp_path):
    runner = Runner(disk_mib=953_674)
    grow.run(root=str(tmp_path), runner=runner)

    written = json.loads((tmp_path / grow.GROW_REPORT).read_text(encoding="utf-8"))

    assert written["schema"] == grow.REPORT_SCHEMA
    assert written["disk"] == "/dev/vda"
    assert written["partition"] == "/dev/vda5"
    assert written["partition_bytes"] == 512 * MIB
    assert written["partition_bytes_after"] > 900 * 1024 * MIB
    assert written["free_bytes_after"] < grow.GROW_THRESHOLD_BYTES
    assert written["checked_at"].endswith("Z")


def test_a_state_partition_that_will_not_take_the_record_is_not_fatal(tmp_path):
    """`/state` being unwritable is a real fault and it is the health check's to find. Growing
    the library already happened or already did not."""
    runner = Runner(disk_mib=953_674)
    unwritable = tmp_path / "state"
    unwritable.write_text("this is a file, not a directory", encoding="utf-8")

    report = grow.run(root=str(tmp_path), runner=runner)

    assert report["grown"] is True
    assert "report_error" in report


# -- and that the image actually carries it ----------------------------------------------


def test_the_build_plan_records_that_the_partition_sizes_are_a_seed():
    """The sizes in the plan describe the artifact. Without this block a reader of the build
    record would conclude a hub has a 512 MiB library, which was true until this shipped."""
    import build_os_image_artifact as build

    plan = build.build_plan("2026.08.24", "arm64")

    assert plan["library_growth"]["grows"] == "library"
    assert plan["library_growth"]["unit"] == build.GROW_LIBRARY_UNIT
    assert "not a rollback trigger" in plan["library_growth"]["on_failure"]
    library = [part for part in plan["partitions"] if part["name"] == "library"][0]
    assert library == plan["partitions"][-1], "growth only works on the last partition"
