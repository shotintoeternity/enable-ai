#!/usr/bin/python3
"""The userspace half of the WP1 A/B design, as it runs on a hub.

This file is installed verbatim into the image as
``/usr/local/sbin/enable-ai-firstboot-health`` and started by
``enable-ai-firstboot-health.service``. It is steps 4 to 7 of the boot flow in
``docs/OS_IMAGE.md``: check that the slot the bootloader selected is actually healthy, then
either promote it or mark it bad and reboot into the previous good slot.

The bootloader half already ran. GRUB chose a slot, charged its attempt counter, and saved the
counter to the environment block on the ESP. That leaves two representations of one state, and
this script is the only thing that writes both:

* ``/boot/efi/grubenv`` -- what GRUB reads and writes. Authoritative for ``active_slot``,
  ``boot_candidate`` and the attempt counters, because GRUB is what last changed them.
* ``/state/enable-ai/slot-state.json`` -- the audit record. Authoritative for ``good`` and
  ``last_update``, which GRUB never sees.

It runs on the interpreter Debian ships and imports nothing outside the standard library, so
the hub needs no wheels from a network. Every path is taken relative to ``--root`` and every
side effect has an off switch, so the test suite exercises the real code against a temporary
directory instead of against a mounted filesystem.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone


STATE_SCHEMA = "enable-ai/os-slot-state/1"
REPORT_SCHEMA = "enable-ai/os-firstboot-health/1"
SLOTS = ("a", "b")

# Paths inside the hub, all resolved under --root.
STATE_RECORD = "state/enable-ai/slot-state.json"
STATE_TEMPLATE = "usr/share/enable-ai/slot-state.json"
LAST_GOOD_BOOT = "state/enable-ai/last-good-boot"
BOOT_REPORT = "state/enable-ai/last-boot.json"
GRUBENV = "boot/efi/grubenv"
OS_VERSION = "etc/enable-ai/os-version"
CMDLINE = "proc/cmdline"
MOUNTINFO = "proc/self/mountinfo"

# The mounts the health check has to see in the mount table. Every one of them is a real
# directory in the read-only root -- it has to be, or nothing could mount on it -- so testing
# for the directory would pass on a hub whose partition never mounted.
REQUIRED_MOUNTS = ("/boot/efi", "/state", "/library")

ESP_MOUNT = "/boot/efi"

# The environment block is a fixed 1024 bytes: a header line, one key=value line per entry,
# then `#` padding. GRUB rewrites it in place, so this script does too: it never grows the file
# and never creates it. The projection and the byte layout are pinned in the test suite against
# scripts/build_os_image_artifact.py, which writes the same block at build time.
GRUBENV_HEADER = "# GRUB Environment Block\n"
GRUBENV_SIZE = 1024
GRUBENV_KEYS = ("active_slot", "boot_candidate", "attempts_a", "attempts_b")


class HealthError(RuntimeError):
    """The health check could not run, or the slot state it found is not usable."""


# --- slot state ------------------------------------------------------------------------------


def initial_slot_state():
    """The slot state a freshly built image carries: slot A active, no candidate staged."""
    return {
        "schema": STATE_SCHEMA,
        "active": "a",
        "boot_candidate": None,
        "good": {"a": True, "b": False},
        "attempts_remaining": {"a": 0, "b": 0},
        "last_update": None,
    }


def _validate_shape(state):
    """Everything about a slot state record that does not depend on which slot is active."""
    if not isinstance(state, dict):
        raise HealthError("slot state must be a JSON object")
    if state.get("schema") != STATE_SCHEMA:
        raise HealthError("slot state schema must be " + STATE_SCHEMA)
    if state.get("active") not in SLOTS:
        raise HealthError("slot state active must be 'a' or 'b'")
    candidate = state.get("boot_candidate")
    if candidate is not None and candidate not in SLOTS:
        raise HealthError("slot state boot_candidate must be null, 'a' or 'b'")
    for field in ("good", "attempts_remaining"):
        values = state.get(field)
        if not isinstance(values, dict) or set(values) != set(SLOTS):
            raise HealthError("slot state " + field + " must carry one entry per slot")
    for slot in SLOTS:
        attempts = state["attempts_remaining"][slot]
        if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 0:
            raise HealthError("slot state attempts_remaining for " + slot + " must be a count")
    last_update = state.get("last_update")
    if last_update is not None and not isinstance(last_update, dict):
        raise HealthError("slot state last_update must be null or an object")
    return state


def validate_state(state):
    """The invariants scripts/simulate_slot_rollback.py enforces, enforced again on the hub."""
    _validate_shape(state)
    if not state["good"][state["active"]]:
        raise HealthError("active slot " + state["active"] + " is not marked good")
    return state


def _copy(state):
    return json.loads(json.dumps(state))


def _other_slot(slot):
    return "b" if slot == "a" else "a"


def grub_environment(state):
    """Project the slot state onto the four keys the bootloader reads and writes."""
    candidate = state["boot_candidate"]
    attempts = state["attempts_remaining"]
    return {
        "active_slot": state["active"],
        "boot_candidate": "" if candidate is None else candidate,
        "attempts_a": str(attempts["a"]),
        "attempts_b": str(attempts["b"]),
    }


def grub_environment_block(environment):
    """Render the fixed-size environment block GRUB rewrites in place."""
    block = GRUBENV_HEADER + "".join(
        "{0}={1}\n".format(key, environment[key]) for key in GRUBENV_KEYS
    )
    if len(block) > GRUBENV_SIZE:
        raise HealthError("grub environment does not fit in a 1024-byte environment block")
    return (block + "#" * (GRUBENV_SIZE - len(block))).encode("ascii")


def parse_grub_environment(text):
    """Read the entries out of an environment block, ignoring the header and the padding."""
    environment = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        environment[key.strip()] = value.strip()
    return environment


def merge_state(record, environment):
    """Build the working state from the audit record and the bootloader's copy.

    The split is decided once, here, rather than left to whichever writer ran last. GRUB owns
    the slot selection and the attempt counters because GRUB is what last changed them; the
    JSON record owns ``good`` and ``last_update`` because GRUB never sees them.
    """
    state = _copy(record) if record is not None else initial_slot_state()
    # Only the shape is checked before the overlay. Checking the active slot is good too would
    # reject a record the environment block is about to correct, which is the case this function
    # exists to handle.
    _validate_shape(state)
    if not environment:
        return validate_state(state)

    active = environment.get("active_slot")
    if active not in SLOTS:
        raise HealthError("environment block active_slot must be 'a' or 'b'")
    candidate = environment.get("boot_candidate") or None
    if candidate is not None and candidate not in SLOTS:
        raise HealthError("environment block boot_candidate must be empty, 'a' or 'b'")
    state["active"] = active
    state["boot_candidate"] = candidate
    for slot in SLOTS:
        raw = environment.get("attempts_" + slot, "0")
        if not raw.isdigit():
            raise HealthError("environment block attempts_" + slot + " must be a count")
        state["attempts_remaining"][slot] = int(raw)
    # A slot only becomes active after a health check passed on it, so an active slot the record
    # has not caught up with is a record written before the previous boot finished, not a hub
    # running unverified software.
    state["good"][active] = True
    return validate_state(state)


def _mark_candidate_bad(state, candidate):
    state = _copy(state)
    if not any(good for slot, good in state["good"].items() if slot != candidate):
        raise HealthError("cannot mark slot " + candidate + " bad with no other good slot")
    state["good"][candidate] = False
    state["attempts_remaining"][candidate] = 0
    state["boot_candidate"] = None
    last_update = state.get("last_update")
    if isinstance(last_update, dict) and last_update.get("target_slot") == candidate:
        last_update["status"] = "rolled-back"
    return validate_state(state)


def record_health(state, selected, healthy):
    """Apply the first health-check result for the slot that was just started.

    This is the same transition scripts/simulate_slot_rollback.py simulates, and the test suite
    pins the two against each other so the hub cannot drift away from the simulated proof.
    """
    validate_state(state)
    state = _copy(state)
    candidate = state["boot_candidate"]

    if healthy:
        state["good"][selected] = True
        if candidate == selected:
            state["active"] = selected
            state["boot_candidate"] = None
            state["attempts_remaining"][selected] = 0
            last_update = state.get("last_update")
            if isinstance(last_update, dict) and last_update.get("target_slot") == selected:
                last_update["status"] = "promoted"
            return validate_state(state), {
                "step": "health-check",
                "status": "promoted",
                "slot": selected,
                "detail": "health check passed, slot " + selected + " is now active",
            }
        return validate_state(state), {
            "step": "health-check",
            "status": "passed",
            "slot": selected,
            "detail": "health check passed on the previous good slot " + selected,
        }

    if candidate != selected:
        raise HealthError(
            "health check failed on active slot "
            + selected
            + " with no candidate to roll back from"
        )
    fallback = state["active"]
    state = _mark_candidate_bad(state, selected)
    return state, {
        "step": "health-check",
        "status": "rolled-back",
        "slot": selected,
        "fallback_slot": fallback,
        "detail": (
            "health check failed, slot "
            + selected
            + " marked bad and "
            + fallback
            + " kept active"
        ),
    }


def reconcile(state, recorded_candidate):
    """Mirror a decision the bootloader made without userspace into the audit record.

    GRUB can finish a candidate on its own. When every attempt is spent it clears
    ``boot_candidate`` and boots the active slot, which is boot-flow step 7; nothing has told
    the JSON record, which still says an update is ``installed`` and waiting. The mirror image
    of that is a promotion this script wrote to the environment block before it managed to write
    the record. Both are the same shape -- the record names a candidate the block no longer
    does -- and both are settled here, before any health decision is taken.
    """
    if recorded_candidate is None or state["boot_candidate"] == recorded_candidate:
        return state, []
    if state["active"] == recorded_candidate:
        state = _copy(state)
        state["good"][recorded_candidate] = True
        last_update = state.get("last_update")
        if isinstance(last_update, dict) and last_update.get("target_slot") == recorded_candidate:
            last_update["status"] = "promoted"
        return validate_state(state), [
            {
                "step": "mirror-promotion",
                "status": "promoted",
                "slot": recorded_candidate,
                "detail": (
                    "slot "
                    + recorded_candidate
                    + " is already active in the environment block, recording the promotion"
                ),
            }
        ]
    fallback = state["active"]
    state = _mark_candidate_bad(state, recorded_candidate)
    return state, [
        {
            "step": "exhaust-boot-attempts",
            "status": "rolled-back",
            "slot": recorded_candidate,
            "fallback_slot": fallback,
            "detail": (
                "slot "
                + recorded_candidate
                + " used every boot attempt without a health mark, so the bootloader returned "
                "to slot "
                + fallback
            ),
        }
    ]


# --- reading the hub -------------------------------------------------------------------------


def _read_text(path):
    with open(path, "r") as handle:
        return handle.read()


def booted_slot(cmdline):
    """The slot the bootloader actually started, taken from the kernel command line."""
    for word in cmdline.split():
        if word.startswith("root=LABEL=root_"):
            slot = word[len("root=LABEL=root_") :]
            if slot in SLOTS:
                return slot
            raise HealthError("kernel command line names an unknown root slot: " + word)
    raise HealthError("kernel command line carries no root=LABEL=root_<slot>")


def mount_table(mountinfo):
    """The mount points in /proc/self/mountinfo and their options, keyed by mount point."""
    table = {}
    for line in mountinfo.splitlines():
        fields = line.split()
        if len(fields) < 6:
            continue
        point = fields[4]
        for escape, character in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
            point = point.replace(escape, character)
        table[point] = fields[5].split(",")
    return table


def mounted_paths(mountinfo):
    """Just the mount points, with the octal escapes /proc/self/mountinfo uses undone."""
    return set(mount_table(mountinfo))


def run_checks(root):
    """Steps 4's checks. Returns one record per check; a hub is healthy when all of them pass."""
    checks = []

    version_path = os.path.join(root, OS_VERSION)
    try:
        version = _read_text(version_path).strip()
        checks.append(
            {"check": "os-version-readable", "passed": True, "detail": "os version " + version}
        )
    except OSError as exc:
        checks.append(
            {
                "check": "os-version-readable",
                "passed": False,
                "detail": "cannot read /" + OS_VERSION + ": " + str(exc),
            }
        )

    table = mount_table(_read_text(os.path.join(root, MOUNTINFO)))
    read_only = "ro" in table.get("/", [])
    checks.append(
        {
            "check": "root-read-only",
            "passed": read_only,
            "detail": (
                "the root slot is mounted read-only"
                if read_only
                else "the root slot is not mounted read-only"
            ),
        }
    )
    for target in REQUIRED_MOUNTS:
        present = target in table
        checks.append(
            {
                "check": "mounted:" + target,
                "passed": present,
                "detail": (
                    target + " is mounted"
                    if present
                    else target + " is not in the mount table; the partition did not mount"
                ),
            }
        )
    return checks


def _expected_slot(state):
    candidate = state["boot_candidate"]
    return state["active"] if candidate is None else candidate


# --- writing the hub -------------------------------------------------------------------------


def _fsync_path(path):
    handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def write_json(path, document):
    """Replace a JSON file atomically, so a power cut leaves the previous record intact.

    The temporary name carries the writing process's pid. A fixed `.new` suffix made the write
    atomic against a power cut but not against a second writer: two processes building the same
    temporary name means one rename moves the file and the other finds its own source already
    gone, losing whichever record it was holding. A pid is unique among the processes alive at
    once, which is exactly the set that can collide here; one process writes these sequentially.
    """
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    temporary = "{0}.new.{1}".format(path, os.getpid())
    try:
        with open(temporary, "w") as handle:
            handle.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(temporary, path)
    except BaseException:
        # A temporary left behind is not harmless: the next run of this pid would overwrite it
        # anyway, but a state partition littered with half-written records is a state partition
        # nobody can read by hand. The original is untouched either way -- the rename is what
        # replaces it, and it did not happen.
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    if directory:
        _fsync_path(directory)


def write_grub_environment(path, environment):
    """Overwrite the environment block in place, exactly the way GRUB does.

    The file is opened for update rather than truncated and never changes size. A block that is
    missing or the wrong size is not repaired here: GRUB reads it before anything in userspace
    runs, and silently minting a new one would hide a damaged ESP behind a working boot.
    """
    block = grub_environment_block(environment)
    if not os.path.isfile(path):
        raise HealthError("environment block is missing: " + path)
    if os.path.getsize(path) != GRUBENV_SIZE:
        raise HealthError("environment block is not " + str(GRUBENV_SIZE) + " bytes: " + path)
    with open(path, "r+b") as handle:
        handle.seek(0)
        handle.write(block)
        handle.flush()
        os.fsync(handle.fileno())


def _remount(mount_binary, target, mode):
    subprocess.check_call([mount_binary, "-o", "remount," + mode, target])


def _write_environment_block(state, options):
    """Remount the ESP read-write for exactly as long as the write takes, and only if needed.

    This runs on every boot, and most boots have nothing to tell the bootloader: no candidate was
    staged, so the block already says what it should. Comparing first means the common case never
    opens a read-write window on the ESP at all.
    """
    path = os.path.join(options.root, GRUBENV)
    block = grub_environment_block(grub_environment(state))
    if os.path.isfile(path) and os.path.getsize(path) == GRUBENV_SIZE:
        with open(path, "rb") as handle:
            if handle.read() == block:
                return "unchanged"
    remounted = False
    if options.remount_esp:
        _remount(options.mount_binary, ESP_MOUNT, "rw")
        remounted = True
    try:
        write_grub_environment(path, grub_environment(state))
    finally:
        if remounted:
            _remount(options.mount_binary, ESP_MOUNT, "ro")
    return "written"


def commit(state, options, events):
    """Write both representations of the state, the record first. Returns what failed.

    Order matters in one direction. The record is on a partition mounted read-write; the
    environment block is on an ESP mounted read-only, so the block is the write more likely to
    fail. Writing the record first means a failed block write leaves a hub whose bootloader state
    is one boot behind its audit trail -- and the audit trail says what was attempted. The other
    order would leave no trace at all.

    Neither failure aborts the run. A rollback that cannot write its record must still get as far
    as the block, and a decision that cannot write either must still be reported and rebooted:
    the attempt counter is what finally resolves it, and it only counts down across boots.
    """
    def _record():
        write_json(os.path.join(options.root, STATE_RECORD), state)
        return "written"

    failures = []
    for step, target, write in (
        ("write-slot-state", STATE_RECORD, _record),
        ("write-environment-block", GRUBENV, lambda: _write_environment_block(state, options)),
    ):
        try:
            status = write()
        except (HealthError, OSError, subprocess.CalledProcessError) as exc:
            failures.append(step)
            events.append(
                {
                    "step": step,
                    "status": "unwritable",
                    "slot": state["active"],
                    "detail": str(exc),
                }
            )
        else:
            events.append(
                {
                    "step": step,
                    "status": status,
                    "slot": state["active"],
                    "detail": (
                        "/" + target + " already says this"
                        if status == "unchanged"
                        else "written to /" + target
                    ),
                }
            )
    return failures


def _write_report(options, report):
    try:
        write_json(os.path.join(options.root, BOOT_REPORT), report)
    except OSError as exc:
        # The report is evidence, not a health requirement. A hub whose state partition is gone
        # has already failed a check above; it must not also fail here and lose the reason.
        print("could not write the boot report: " + str(exc), file=sys.stderr)


# --- the health check itself -----------------------------------------------------------------


def firstboot_health(options):
    """Run the checks, then promote the slot or roll back to the previous good one."""
    root = options.root
    record = None
    record_path = os.path.join(root, STATE_RECORD)
    template_path = os.path.join(root, STATE_TEMPLATE)
    for path in (record_path, template_path):
        if os.path.isfile(path):
            record = json.loads(_read_text(path))
            break
    environment = {}
    grubenv_path = os.path.join(root, GRUBENV)
    if os.path.isfile(grubenv_path):
        with open(grubenv_path, "rb") as handle:
            environment = parse_grub_environment(handle.read().decode("ascii", "replace"))

    recorded_candidate = record.get("boot_candidate") if isinstance(record, dict) else None
    state = merge_state(record, environment)
    state, events = reconcile(state, recorded_candidate)

    selected = booted_slot(_read_text(os.path.join(root, CMDLINE)))
    expected = _expected_slot(state)
    checks = run_checks(root)
    checks.insert(
        0,
        {
            "check": "selected-slot",
            "passed": selected == expected,
            "detail": (
                "booted the expected slot " + selected
                if selected == expected
                else "booted slot " + selected + " but the state expects slot " + expected
            ),
        },
    )
    healthy = all(check["passed"] for check in checks)
    failed = [check["check"] for check in checks if not check["passed"]]
    events.append(
        {
            "step": "run-health-checks",
            "status": "passed" if healthy else "failed",
            "slot": selected,
            "detail": (
                "every health check passed"
                if healthy
                else "failed checks: " + ", ".join(failed)
            ),
        }
    )

    rolling_back = not healthy and state["boot_candidate"] == selected
    report = {
        "schema": REPORT_SCHEMA,
        "checked_at": options.now,
        "booted_slot": selected,
        "expected_slot": expected,
        "healthy": healthy,
        "checks": checks,
    }

    failures = []
    if healthy or rolling_back:
        state, event = record_health(state, selected, healthy)
        events.append(event)
        # The decision is this event, not whatever happened last. The writes below are how the
        # decision is kept, and reading the status off the final event would report "written" for
        # a rollback and never reboot.
        decision = event["status"]
        failures = commit(state, options, events)
    else:
        # A health failure on the active slot with no candidate is a disk or hardware fault, not
        # a bad update. Rebooting into the other slot would not fix it, so the hub keeps the
        # slot it has, reports a failed unit, and leaves the operator a console to diagnose it
        # from. docs/OS_IMAGE.md decides this case.
        decision = "degraded"
        events.append(
            {
                "step": "no-rollback-target",
                "status": decision,
                "slot": selected,
                "detail": (
                    "slot " + selected + " is active with no candidate to roll back from"
                ),
            }
        )

    report["final_state"] = state
    report["events"] = events
    report["status"] = decision
    report["write_failures"] = failures
    _write_report(options, report)

    if healthy and not failures:
        last_good = os.path.join(root, LAST_GOOD_BOOT)
        with open(last_good, "w") as handle:
            handle.write(options.now + "\n")

    return report


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Village Well hub first boot health mark")
    parser.add_argument("--root", default="/", help="filesystem root, for testing off a hub")
    parser.add_argument("--now", help="fixed timestamp, for reproducible test output")
    parser.add_argument(
        "--no-remount-esp",
        dest="remount_esp",
        action="store_false",
        help="do not remount /boot/efi read-write around the environment block write",
    )
    parser.add_argument("--mount-binary", default="/bin/mount")
    parser.add_argument(
        "--no-reboot",
        dest="reboot",
        action="store_false",
        help="do not reboot after a rollback",
    )
    parser.add_argument("--reboot-binary", default="/sbin/reboot")
    parser.add_argument("--json", action="store_true", help="print the boot report as JSON")
    options = parser.parse_args(argv)
    if options.now is None:
        options.now = _now()

    try:
        report = firstboot_health(options)
    except (HealthError, OSError, ValueError) as exc:
        print("firstboot health check failed: " + str(exc), file=sys.stderr)
        return 1

    if options.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        for event in report["events"]:
            print("{step}: {status}: {detail}".format(**event))

    if report["write_failures"]:
        # The decision was made but not fully kept. The bootloader's attempt counter is what
        # resolves that on the next boot; what this owes the operator is a failed unit saying so.
        print(
            "could not write: " + ", ".join(report["write_failures"]),
            file=sys.stderr,
        )
    elif report["healthy"]:
        return 0
    if report["status"] == "rolled-back":
        print(
            "rolling back to slot " + report["final_state"]["active"] + " and rebooting",
            file=sys.stderr,
        )
        if options.reboot:
            subprocess.check_call([options.reboot_binary])
        return 1
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
