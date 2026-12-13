#!/usr/bin/python3
"""The update service, as it runs on a hub. Installed as ``/usr/local/sbin/enable-ai-update``.

Until this existed, every part of the update flow had been proved except the one an operator
actually performs. ``validate_update_bundle.py`` checked a bundle,
``apply_update_bundle_to_image.py`` wrote one into a disk image on a workstation, and the boot
test staged the state an install leaves behind with a fixture. Nothing installed an update on a
running hub.

This does, and it is steps 1 to 6 of the update flow in ``docs/OS_IMAGE.md``:

1. Find a bundle. ``--from-usb`` looks for ``enable-ai-update/`` on a block device that is not
   the one the hub is running from, mounting each candidate read-only to look.
2. Verify every signature against the key in the image, and every hash in the manifest.
3. Refuse a bundle built for another architecture.
4. Write the root artifact into the inactive slot, streaming it: the artifact is larger than
   the RAM of the machine installing it.
5. Give that slot its own filesystem label, because the artifact is slot-neutral by design and
   arrives carrying whichever label it was built from.
6. Stage the candidate in both representations of slot state, the JSON record and the GRUB
   environment block, from one projection so they cannot disagree.

Step 7, rebooting into the candidate, is left to the operator: an update service that reboots a
hub out from under the person standing at it has made a decision that is not its to make.

It runs on the interpreter Debian ships, imports nothing outside the standard library, and
shells out only to tools the image already has: ``mount``, ``umount``, ``e2fsck``, ``e2label``
and ``openssl``, the last through the validator it shares with the workstation path.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone


SCHEMA = "enable-ai/os-update-install/1"
BUNDLE_DIRECTORY = "enable-ai-update"
COPY_CHUNK = 1024 * 1024
SLOTS = ("a", "b")

# The two files the hub carries that this needs. Both are installed verbatim from scripts/ by
# build_os_image_artifact.py, so what runs here is what the test suite exercises.
HEALTH = "/usr/local/sbin/enable-ai-firstboot-health"
VALIDATOR = "/usr/local/lib/enable-ai/validate_update_bundle.py"
PUBLIC_KEY = "/etc/enable-ai/update-signing.pub"

CMDLINE = "/proc/cmdline"
MOUNTINFO = "/proc/self/mountinfo"
SCAN_MOUNTPOINT = "/run/enable-ai-update-media"


class UpdateError(RuntimeError):
    """The update could not be installed."""


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run(command, check=True):
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise UpdateError(" ".join(command) + " failed: " + detail)
    return result


# --- finding the hub's own shape ----------------------------------------------------------------


def booted_slot(cmdline):
    for word in cmdline.split():
        if word.startswith("root=LABEL=root_"):
            slot = word[len("root=LABEL=root_") :]
            if slot in SLOTS:
                return slot
            raise UpdateError("kernel command line names an unknown root slot: " + word)
    raise UpdateError("kernel command line carries no root=LABEL=root_<slot>")


def other_slot(slot):
    return "b" if slot == "a" else "a"


def _root_source(mountinfo):
    for line in mountinfo.splitlines():
        fields = line.split()
        if len(fields) >= 10 and fields[4] == "/":
            return fields[-2]
    raise UpdateError("no root filesystem in the mount table")


def base_device(device):
    """The whole disk a partition is on: `/dev/vda2` -> `/dev/vda`, `/dev/nvme0n1p2` -> `/dev/nvme0n1`.

    Only ever used to leave the hub's own disk out of the media scan, so erring towards a
    shorter prefix is the safe direction: it excludes more, never less.
    """
    stem = device.rstrip("0123456789")
    if stem.endswith("p") and stem != device:
        stem = stem[:-1]
    return stem


def target_device(slot, blkid="/usr/sbin/blkid"):
    """The partition holding a slot, found by label off the superblock.

    Not `/dev/disk/by-label`: those symlinks are udev's, and this has to work on a hub where
    udev has not populated them, or in a rescue boot where it is not running at all.
    """
    result = _run([blkid, "-L", "root_" + slot], check=False)
    device = result.stdout.strip()
    if result.returncode != 0 or not device:
        raise UpdateError("no partition is labelled root_" + slot)
    return device


# --- finding a bundle ---------------------------------------------------------------------------


def candidate_devices(lsblk="/usr/bin/lsblk", exclude=""):
    """Block devices that could be carrying a bundle, excluding the hub's own disk."""
    result = _run([lsblk, "-nro", "NAME,TYPE"], check=False)
    devices = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) != 2 or fields[1] not in ("part", "disk", "rom"):
            continue
        path = "/dev/" + fields[0]
        if exclude and path.startswith(exclude):
            continue
        devices.append(path)
    return devices


def _mount(device, mountpoint, mount="/bin/mount"):
    if not os.path.isdir(mountpoint):
        os.makedirs(mountpoint)
    return _run([mount, "-o", "ro", device, mountpoint], check=False).returncode == 0


def _umount(mountpoint, umount="/bin/umount"):
    _run([umount, mountpoint], check=False)


def find_bundle_on_media(options, events):
    """Mount each candidate device read-only and look for the update directory."""
    with open(options.mountinfo) as handle:
        root_device = _root_source(handle.read())
    exclude = base_device(root_device)
    for device in candidate_devices(options.lsblk, exclude):
        if not _mount(device, SCAN_MOUNTPOINT, options.mount_binary):
            continue
        path = os.path.join(SCAN_MOUNTPOINT, BUNDLE_DIRECTORY)
        if os.path.isdir(path):
            events.append(
                {
                    "step": "scan-media",
                    "status": "found",
                    "detail": "found " + BUNDLE_DIRECTORY + " on " + device,
                }
            )
            return path, device
        _umount(SCAN_MOUNTPOINT, options.umount_binary)
    raise UpdateError(
        "no removable media carries an " + BUNDLE_DIRECTORY + "/ directory (skipped " + exclude + ")"
    )


# --- installing ---------------------------------------------------------------------------------


def write_root_artifact(bundle, artifact, device, expected_sha256, slot_size=None):
    """Stream the root artifact onto the inactive slot, hashing what was actually written."""
    size = bundle.size(artifact)
    if slot_size is not None and size > slot_size:
        raise UpdateError(
            "root artifact is " + str(size) + " bytes, larger than the slot's " + str(slot_size)
        )
    digest = hashlib.sha256()
    written = 0
    with bundle.open(artifact) as source, open(device, "r+b") as target:
        while True:
            chunk = source.read(COPY_CHUNK)
            if not chunk:
                break
            target.write(chunk)
            digest.update(chunk)
            written += len(chunk)
        target.flush()
        os.fsync(target.fileno())
    if written != size or digest.hexdigest() != expected_sha256:
        raise UpdateError("the root artifact changed while it was being written")
    return written, digest.hexdigest()


def relabel_slot(device, slot, options):
    """Give the freshly written slot its own label, before anything can boot from it.

    The artifact is slot-neutral on purpose, which means it arrives carrying the label of the
    slot it was built from -- so between the write and this, two filesystems on one disk answer
    to the same label. Nothing may select a slot until that is over: the environment block is
    written after this returns, so an install interrupted in the window stages no candidate and
    the hub keeps booting what it already had.
    """
    # e2fsck first: tune2fs will not touch the UUID of a checksummed filesystem it has not seen
    # checked, and the artifact arrives with the source slot's UUID as well as its label.
    _run([options.e2fsck_binary, "-fp", device], check=False)
    _run([options.tune2fs_binary, "-U", "random", device], check=False)
    _run([options.e2label_binary, device, "root_" + slot])
    found = _run([options.e2label_binary, device], check=False).stdout.strip()
    if found != "root_" + slot:
        raise UpdateError("slot " + slot + " still reports label " + repr(found) + " after relabel")
    return found


def staged_state(health, active_slot, target, manifest, applied_at, attempts):
    state = health.initial_slot_state()
    state["active"] = active_slot
    state["good"] = {slot: slot == active_slot for slot in SLOTS}
    state["boot_candidate"] = target
    state["attempts_remaining"] = {slot: 0 for slot in SLOTS}
    state["attempts_remaining"][target] = attempts
    state["last_update"] = {
        "applied_at": applied_at,
        "bundle_id": manifest["bundle_id"],
        "status": "installed",
        "target_slot": target,
        "version": manifest["version"],
    }
    return health.validate_state(state)


def stage_candidate(health, state, options, events):
    """Write both representations, the record first, with the ESP open only for the write."""
    health.write_json(options.state_record, state)
    events.append(
        {"step": "stage-slot-state", "status": "written", "detail": "wrote " + options.state_record}
    )
    remounted = False
    if options.remount_esp:
        _run([options.mount_binary, "-o", "remount,rw", options.esp_mount])
        remounted = True
    try:
        health.write_grub_environment(options.grubenv, health.grub_environment(state))
    finally:
        if remounted:
            _run([options.mount_binary, "-o", "remount,ro", options.esp_mount], check=False)
    events.append(
        {
            "step": "stage-environment-block",
            "status": "written",
            "detail": "wrote " + options.grubenv,
        }
    )


def install(options):
    health = _load("hub_firstboot_health", options.health)
    validator = _load("validate_update_bundle", options.validator)
    events = []
    media_device = None

    if options.from_usb:
        source, media_device = find_bundle_on_media(options, events)
    else:
        source = options.bundle
        events.append({"step": "scan-media", "status": "skipped", "detail": "bundle given: " + source})

    try:
        validation = validator.validate_bundle(source, options.architecture, options.public_key)
        events.append(
            {
                "step": "validate-bundle",
                "status": "passed",
                "detail": "signatures checked: " + str(validation["signatures_checked"]),
            }
        )

        bundle = validator._load_bundle(source)
        manifest = json.loads(bundle.read_bytes("manifest.json").decode("utf-8"))
        artifacts = validator._artifact_records(manifest)
        roots = [artifact for artifact in artifacts if artifact["role"] == "root"]
        if len(roots) != 1:
            raise UpdateError("bundle must carry exactly one root artifact")
        root_artifact = roots[0]

        with open(options.cmdline) as handle:
            active = booted_slot(handle.read())
        target = other_slot(active)
        device = target_device(target, options.blkid_binary)
        events.append(
            {
                "step": "select-inactive-slot",
                "status": "passed",
                "detail": "running slot " + active + ", installing into slot " + target
                + " at " + device,
            }
        )

        written, digest = write_root_artifact(
            bundle, root_artifact["path"], device, root_artifact["sha256"]
        )
        events.append(
            {
                "step": "write-root-artifact",
                "status": "written",
                "detail": str(written) + " bytes to " + device + ", sha256 " + digest,
            }
        )

        label = relabel_slot(device, target, options)
        events.append(
            {"step": "label-slot", "status": "written", "detail": device + " is now " + label}
        )

        applied_at = options.now or _now()
        state = staged_state(health, active, target, manifest, applied_at, options.attempts)
        stage_candidate(health, state, options, events)
    finally:
        if media_device is not None and not options.keep_media_mounted:
            _umount(SCAN_MOUNTPOINT, options.umount_binary)

    return {
        "schema": SCHEMA,
        "status": "installed-waiting-for-reboot",
        "applied_at": applied_at,
        "media_device": media_device,
        "bundle": {
            "path": source,
            "bundle_id": manifest["bundle_id"],
            "version": manifest["version"],
            "architecture": manifest["architecture"],
            "root_sha256": digest,
            "root_bytes": written,
            "signatures_checked": validation["signatures_checked"],
        },
        "target": {"active_slot": active, "target_slot": target, "device": device, "label": label},
        "slot_state": state,
        "events": events,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Village Well hub update service")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-usb", action="store_true", help="scan removable media for a bundle")
    source.add_argument("--bundle", help="install this bundle directory or tar")
    parser.add_argument("--architecture", default=None, help="refuse a bundle not built for this")
    parser.add_argument("--public-key", default=PUBLIC_KEY)
    parser.add_argument("--health", default=HEALTH)
    parser.add_argument("--validator", default=VALIDATOR)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--now", help="fixed timestamp, for reproducible output")
    parser.add_argument("--state-record", default="/state/enable-ai/slot-state.json")
    parser.add_argument("--grubenv", default="/boot/efi/grubenv")
    parser.add_argument("--esp-mount", default="/boot/efi")
    parser.add_argument("--cmdline", default=CMDLINE)
    parser.add_argument("--mountinfo", default=MOUNTINFO)
    parser.add_argument("--mount-binary", default="/bin/mount")
    parser.add_argument("--umount-binary", default="/bin/umount")
    parser.add_argument("--blkid-binary", default="/usr/sbin/blkid")
    parser.add_argument("--e2fsck-binary", default="/usr/sbin/e2fsck")
    parser.add_argument("--e2label-binary", default="/usr/sbin/e2label")
    parser.add_argument("--tune2fs-binary", default="/usr/sbin/tune2fs")
    parser.add_argument("--lsblk", default="/usr/bin/lsblk")
    parser.add_argument("--no-remount-esp", dest="remount_esp", action="store_false")
    parser.add_argument("--keep-media-mounted", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the install report as JSON")
    options = parser.parse_args(argv)

    try:
        report = install(options)
    except (UpdateError, OSError, ValueError) as error:
        print("update failed: " + str(error), file=sys.stderr)
        return 1

    if options.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        for event in report["events"]:
            print("{step}: {status}: {detail}".format(**event))
        print(
            "installed "
            + report["bundle"]["version"]
            + " into slot "
            + report["target"]["target_slot"]
            + "; reboot to try it"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
