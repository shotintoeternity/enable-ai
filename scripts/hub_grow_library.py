#!/usr/bin/python3
"""Grow ``/library`` to fill the disk the hub was actually flashed onto.

This file is installed verbatim into the image as ``/usr/local/sbin/enable-ai-grow-library``
and started by ``enable-ai-grow-library.service``, before ``library.mount``.

**The image is a flash artifact. The disk is the truth.** The built image is 4 GiB because that
is what has to be written to media and carried in an update bundle -- the update service already
spends 94 seconds hashing one 1.5 GiB root slot, and an image sized for a library would make
every update verify tens of gigabytes to change a kernel. ``docs/HARDWARE.md`` has said since it
was written that a Hub A carries **1-2 TB of NVMe** and that "the content library, not the
model, sets this". Nothing grew the one to the other, so a hub flashed onto a 1 TB disk had a
512 MiB ``/library`` on it and 996 GiB it could not reach.

Three things about how this is done, each of which is a trap somebody hits:

* **The GPT backup header is at the end of the image, not the end of the disk.** Writing a
  4 GiB image to a 1 TB disk leaves the backup header at the 4 GiB mark, where it describes a
  disk that stops there. It has to be relocated before a partition can be told to extend past
  it. ``sfdisk --relocate gpt-bak-std`` is what does that, and it is util-linux, which is
  essential -- this adds no package to the image.
* **Growth is decided by geometry, not by a flag.** There is no "have I run before" file. The
  condition is *does the library partition end more than a threshold short of the disk end*,
  which is false on the second boot because the first boot made it false, false on a hub that
  was flashed onto a disk the size of the image, and false after an update -- because an update
  replaces a root slot and never repartitions. A marker file would have to live on ``/state``,
  which is a partition this program runs before trusting.
* **Failing to grow is not a reason to roll back.** The other slot is on the same disk and has
  the same geometry, so rolling back cannot fix it; a hub that could not grow should boot, say
  so, and run on the library it has. The health check has to be told that explicitly, because
  its instinct in this design is to roll back.

Every path is taken relative to ``--root`` and every side effect goes through a runner that the
tests replace, so the suite exercises this code rather than a copy of it.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

REPORT_SCHEMA = "enable-ai/os-grow-library/1"

#: Where the result goes. `/state` is a different partition from `/library` and is not the one
#: being resized, so it is safe to write to from here.
GROW_REPORT = "state/enable-ai/last-grow.json"

#: The label the partition carries. The image names no slot and no device anywhere -- that was
#: a defect the candidate boot test found -- so this finds its own partition the same way
#: `/etc/fstab` does.
LIBRARY_LABEL = "library"

#: How much unused space at the end of the disk is worth a repartition. Below this, growing
#: costs a write to the partition table and buys a rounding error, and the arithmetic that
#: decides it is the same arithmetic that makes this idempotent: after a successful grow the
#: slack is under a sector, and on a hub flashed to a disk the size of its image it always was.
#:
#: 64 MiB rather than something smaller because a disk is sold in decimal gigabytes and
#: partitioned in binary ones, so a "4 GB" USB stick that happens to be a few MiB larger than
#: the image is not a hub that needs its partition table rewritten on every boot it survives.
GROW_THRESHOLD_BYTES = 64 * 1024 * 1024

SECTOR_BYTES = 512


class GrowError(Exception):
    """Raised when the disk cannot be grown. Never fatal to a boot."""


def _run(command, runner=None, check=True):
    runner = runner or subprocess.run
    completed = runner(command, capture_output=True, text=True)
    if check and completed.returncode != 0:
        raise GrowError(
            "{0} failed ({1}): {2}".format(
                " ".join(command), completed.returncode, (completed.stderr or "").strip()
            )
        )
    return completed


def find_library_partition(runner=None, label=LIBRARY_LABEL):
    """The device holding the labelled filesystem, e.g. `/dev/vda5`.

    `blkid` rather than `/dev/disk/by-label`, because the symlink farm is udev's and this runs
    early enough that assuming udev has settled is assuming something.
    """
    completed = _run(["blkid", "-L", label], runner=runner, check=False)
    device = (completed.stdout or "").strip()
    if completed.returncode != 0 or not device:
        raise GrowError("no filesystem labelled {0} on this hub".format(label))
    return device


def split_partition_device(device):
    """`/dev/vda5` -> `('/dev/vda', 5)`, and `/dev/nvme0n1p5` -> `('/dev/nvme0n1', 5)`.

    NVMe and mmc name their partitions with a `p` the parent does not have, and a hub is far
    more likely to boot off one of those than off the `vda` the emulator gives it. Getting this
    wrong does not fail loudly -- it names a disk that exists and repartitions the wrong thing.
    """
    body = device.rstrip("0123456789")
    number = device[len(body):]
    if not number:
        raise GrowError("{0} does not name a partition".format(device))
    if body.endswith("p") and body[:-1] and body[:-1][-1].isdigit():
        body = body[:-1]
    return body, int(number)


def _sfdisk_json(disk, runner=None):
    completed = _run(["sfdisk", "--json", disk], runner=runner)
    try:
        return json.loads(completed.stdout)["partitiontable"]
    except (ValueError, KeyError) as exc:
        raise GrowError("could not read the partition table on {0}: {1}".format(disk, exc))


def _disk_size_sectors(disk, runner=None):
    completed = _run(["blockdev", "--getsz", disk], runner=runner)
    try:
        return int((completed.stdout or "").strip())
    except ValueError:
        raise GrowError("could not read the size of {0}".format(disk))


def measure(disk, number, runner=None):
    """What is there now: where the partition ends, where the disk ends, and the gap.

    Returned whether or not anything is going to be done with it, because the number that
    decides is the number worth recording -- a hub that did not grow should be able to say it
    was already full rather than only that it did nothing.
    """
    table = _sfdisk_json(disk, runner=runner)
    partitions = table.get("partitions") or []
    match = None
    for entry in partitions:
        node = entry.get("node") or ""
        _body, entry_number = split_partition_device(node)
        if entry_number == number:
            match = entry
            break
    if match is None:
        raise GrowError("partition {0} is not in the table on {1}".format(number, disk))

    start = int(match["start"])
    size = int(match["size"])
    end = start + size - 1

    # **The library partition must be the last one on the disk to grow at all.** If anything
    # sits after it there is nothing to grow into, and moving another partition to make room is
    # a data-moving operation this refuses to do unattended on a hub nobody is standing at.
    last = max(int(entry["start"]) + int(entry["size"]) - 1 for entry in partitions)
    disk_sectors = _disk_size_sectors(disk, runner=runner)

    return {
        "disk": disk,
        "partition": match.get("node"),
        "number": number,
        "is_last_partition": end >= last,
        "partition_end_sector": end,
        "disk_end_sector": disk_sectors - 1,
        "partition_bytes": size * SECTOR_BYTES,
        "free_bytes_after": max(disk_sectors - 1 - end, 0) * SECTOR_BYTES,
    }


def should_grow(state, threshold=GROW_THRESHOLD_BYTES):
    """Geometry, and nothing else.

    This is the whole of the idempotency argument. After a successful grow the free space after
    the partition is under a sector, so the next boot answers no; on a hub flashed to a disk the
    size of its image it always answered no; and an update replaces a root slot without touching
    the partition table, so it cannot make this answer yes again.
    """
    if not state["is_last_partition"]:
        return False
    return state["free_bytes_after"] >= threshold


def grow(disk, number, partition, runner=None):
    """Relocate the backup header, extend the partition, then extend the filesystem.

    The order matters and each step fails closed. Relocating the GPT backup is what makes the
    space visible to the partition editor at all; extending the partition is a change to the
    table and nothing else, so a hub that loses power between it and `resize2fs` comes back with
    a larger partition holding a smaller filesystem, which is a working hub that grows on its
    next boot rather than a broken one. That is why the filesystem is extended last.
    """
    steps = []

    # `sfdisk --relocate gpt-bak-std` moves the backup header to where the disk actually ends.
    # Until it has, the table describes a disk that stops at the end of the image.
    _run(["sfdisk", "--relocate", "gpt-bak-std", disk], runner=runner)
    steps.append("relocate-gpt-backup")

    # `,+` is sfdisk's "leave the start where it is, take everything that is left".
    runner_ = runner or subprocess.run
    completed = runner_(
        ["sfdisk", "--no-reread", "--force", "-N", str(number), disk],
        capture_output=True,
        text=True,
        input=",+\n",
    )
    if completed.returncode != 0:
        raise GrowError(
            "could not extend partition {0} on {1}: {2}".format(
                number, disk, (completed.stderr or "").strip()
            )
        )
    steps.append("extend-partition")

    # Tell the running kernel the table changed. Without this the device node still has the old
    # size and `resize2fs` refuses, which reads as a filesystem problem and is not one.
    _run(["partx", "-u", disk], runner=runner)
    steps.append("reread-partition-table")

    # An unmounted, clean ext4 refuses to be resized until it has been checked. `-f -p` is the
    # preen mode a boot-time check uses.
    _run(["e2fsck", "-f", "-p", partition], runner=runner, check=False)
    steps.append("check-filesystem")

    _run(["resize2fs", partition], runner=runner)
    steps.append("resize-filesystem")
    return steps


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_report(root, report):
    path = os.path.join(root, GROW_REPORT)
    directory = os.path.dirname(path)
    try:
        os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        # `/state` not being writable is a real fault and it is the health check's to find, not
        # this program's to die of. Growing the library already happened or already did not.
        return "could not write {0}: {1}".format(path, exc)
    return None


def run(root="/", runner=None, label=LIBRARY_LABEL, threshold=GROW_THRESHOLD_BYTES):
    report = {"schema": REPORT_SCHEMA, "checked_at": _now(), "grown": False}
    try:
        partition = find_library_partition(runner=runner, label=label)
        disk, number = split_partition_device(partition)
        state = measure(disk, number, runner=runner)
        report.update(state)

        if not state["is_last_partition"]:
            # Answered here rather than left implicit, because this is also the answer to
            # "does /library belong on the same disk at all". It may not: the mount is by
            # label, so a hub whose library is a second disk mounts it with no change. What
            # this program will not do is shuffle partitions to make room on a shared one.
            report["outcome"] = "not-last-partition"
        elif not should_grow(state, threshold=threshold):
            report["outcome"] = "already-fills-disk"
        else:
            report["steps"] = grow(disk, number, partition, runner=runner)
            report["grown"] = True
            report["outcome"] = "grown"
            after = measure(disk, number, runner=runner)
            report["partition_bytes_after"] = after["partition_bytes"]
            report["free_bytes_after"] = after["free_bytes_after"]
    except GrowError as exc:
        # **Not a rollback trigger.** The other slot is on the same disk with the same geometry,
        # so promoting it cannot fix this. The hub boots on the library it has and says why.
        report["outcome"] = "failed"
        report["error"] = str(exc)

    problem = write_report(root, report)
    if problem:
        report["report_error"] = problem
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/", help="filesystem root to write the record under")
    parser.add_argument(
        "--label", default=LIBRARY_LABEL, help="filesystem label of the partition to grow"
    )
    parser.add_argument("--json", action="store_true", help="print the record")
    args = parser.parse_args(argv)

    report = run(root=args.root, label=args.label)
    if args.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(
            "{0}: {1}\n".format(report.get("partition") or args.label, report["outcome"])
        )
    # Zero whatever happened. A unit that fails here is a boot that looks broken over something
    # that leaves the hub working, and the record plus the health check are where this is
    # supposed to be noticed.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
