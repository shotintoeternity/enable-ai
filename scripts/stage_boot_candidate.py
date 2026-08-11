#!/usr/bin/python3
"""Stage an update candidate into the inactive slot, from inside a running hub.

This is the boot-test fixture that stands in for the update service. The shipped
image has no ``enable-ai-update`` yet, so something has to put a hub into the
state an installed update leaves behind: a candidate slot named, an attempt
budget, and both representations of that state written where the bootloader and
the health check will find them.

It does not verify a signature and it does not copy a root artifact.
``scripts/validate_update_bundle.py`` is what checks a real bundle, and
``scripts/candidate_boot_test.py`` is what puts a root filesystem in the slot.
What this owns is the state write, and it does that by importing the health
check the image already carries and calling its projection, so a staged
candidate cannot drift from what the hub writes itself.

Typed into the guest over the serial console by ``candidate_boot_test.py``, and
imported directly by the test suite, which pins its output against the state
``apply_update_bundle_to_image.py`` stages from a real bundle.
"""

import argparse
import importlib.machinery
import importlib.util


HEALTH = "/usr/local/sbin/enable-ai-firstboot-health"


def load_health(path=HEALTH):
    """Import the health check the image carries. It has no .py suffix on a hub."""
    loader = importlib.machinery.SourceFileLoader("hub_firstboot_health", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def staged_state(health, slot, attempts, version, staged_at):
    """The slot state an installed-and-waiting update leaves behind."""
    state = health.initial_slot_state()
    state["boot_candidate"] = slot
    state["attempts_remaining"][slot] = attempts
    state["last_update"] = {
        "applied_at": staged_at,
        "bundle_id": "boot-test-fixture",
        "status": "installed",
        "target_slot": slot,
        "version": version,
    }
    return health.validate_state(state)


def stage(options):
    health = load_health(options.health)
    state = staged_state(
        health, options.slot, options.attempts, options.version, options.staged_at
    )
    prefix = options.root.rstrip("/")
    health.write_json(prefix + "/" + health.STATE_RECORD, state)
    health.write_grub_environment(prefix + "/" + health.GRUBENV, health.grub_environment(state))
    return state


def main(argv=None):
    parser = argparse.ArgumentParser(description="stage an update candidate on a running hub")
    parser.add_argument("--slot", choices=("a", "b"), default="b")
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--version", default="boot-test-candidate")
    parser.add_argument("--staged-at", default="2026-08-11T00:00:00Z")
    parser.add_argument("--health", default=HEALTH, help="the health check to borrow from")
    parser.add_argument("--root", default="/", help="filesystem root, for testing off a hub")
    options = parser.parse_args(argv)
    state = stage(options)
    print("staged slot " + state["boot_candidate"] + " with " + str(options.attempts) + " attempts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
