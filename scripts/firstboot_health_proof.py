"""Run the real first-boot health check against a staged hub tree, and record what it did.

``scripts/hub_firstboot_health.py`` is the userspace half of the WP1 A/B design and is installed
verbatim into the image. This driver stages the parts of a hub the check reads -- the slot state
record, the GRUB environment block on the ESP, the kernel command line, and the mount table --
runs the installed program as a subprocess, and records the state it left behind.

It is not a simulation. ``scripts/simulate_slot_rollback.py`` models the state machine; this runs
the code the hub runs, including the writes, and captures its exit status. What it does not do is
boot a kernel: the command line and the mount table are staged files rather than a running
kernel's, so this proves the promotion, the rollback and the two writes, not that any of it was
reached from a bootloader.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


SCHEMA = "enable-ai/os-firstboot-health-proof/1"
ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_os_image_artifact  # noqa: E402
import simulate_slot_rollback  # noqa: E402

HEALTH_SOURCE = build_os_image_artifact.FIRSTBOOT_HEALTH_SOURCE
_SPEC = importlib.util.spec_from_file_location("hub_firstboot_health", HEALTH_SOURCE)
hub_firstboot_health = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(hub_firstboot_health)

DEFAULT_NOW = "2026-08-10T00:00:00Z"
OS_VERSION = "2026.08.09"

# A mount table in the shape /proc/self/mountinfo has it. The health check reads mount points
# from field 5 rather than testing for a directory, because every mount point exists as a real
# directory in the read-only root whether or not anything mounted on it.
MOUNTINFO_LINES = {
    "/": "24 1 8:2 / / ro,relatime shared:1 - ext4 /dev/vda2 ro",
    "/boot/efi": "36 24 8:1 / /boot/efi ro,relatime shared:2 - vfat /dev/vda1 ro",
    "/state": "37 24 8:4 / /state rw,relatime shared:3 - ext4 /dev/vda4 rw",
    "/library": "38 24 8:5 / /library rw,relatime shared:4 - ext4 /dev/vda5 rw",
}

ALL_MOUNTS = tuple(MOUNTINFO_LINES)

SCENARIOS = (
    {
        "id": "fresh-flash",
        "title": "Fresh flash",
        "verification_row": "Fresh flash",
        "description": (
            "A hub flashed and booted for the first time. The state partition is empty, so there "
            "is no record to read; the check starts from the template in the root slot, finds the "
            "boot healthy, and seeds the record. This is also every ordinary boot afterwards: no "
            "candidate, nothing new for the bootloader, so the environment block is left alone."
        ),
        "staged_candidate": False,
        "staged_record": False,
        "grub_charged_attempts": 0,
        "grub_cleared_candidate": False,
        "booted_slot": "a",
        "mounts": ALL_MOUNTS,
        "expect_exit": 0,
        "expect_status": "passed",
        "expect_active": "a",
        "expect_commands": (),
    },
    {
        "id": "healthy-update",
        "title": "Healthy update",
        "verification_row": "Healthy update",
        "description": (
            "The bootloader selected the staged candidate and charged one of its two attempts. "
            "Every health check passes, so userspace promotes the candidate and clears it."
        ),
        "staged_candidate": True,
        "grub_charged_attempts": 1,
        "grub_cleared_candidate": False,
        "booted_slot": "b",
        "mounts": ALL_MOUNTS,
        "expect_exit": 0,
        "expect_status": "promoted",
        "expect_active": "b",
    },
    {
        "id": "health-failure",
        "title": "Health failure",
        "verification_row": "Health failure",
        "description": (
            "The candidate boots, but the library partition is not in the mount table. The check "
            "marks the candidate bad, keeps the previous good slot active, and reboots."
        ),
        "staged_candidate": True,
        "grub_charged_attempts": 1,
        "grub_cleared_candidate": False,
        "booted_slot": "b",
        "mounts": ("/", "/boot/efi", "/state"),
        "expect_exit": 1,
        "expect_status": "rolled-back",
        "expect_active": "a",
        "expect_commands": ("mount -o remount,rw /boot/efi", "mount -o remount,ro /boot/efi", "reboot"),
    },
    {
        "id": "boot-failure",
        "title": "Boot failure",
        "verification_row": "Boot failure",
        "description": (
            "The candidate never reached this check, so the bootloader spent both attempts and "
            "cleared the candidate on its own. Userspace mirrors that decision into the record "
            "the bootloader cannot write."
        ),
        "staged_candidate": True,
        "grub_charged_attempts": 0,
        "grub_cleared_candidate": True,
        "booted_slot": "a",
        "mounts": ALL_MOUNTS,
        "expect_exit": 0,
        "expect_status": "passed",
        "expect_active": "a",
    },
    {
        "id": "data-mount-failure",
        "title": "Data mount failure with no candidate",
        "verification_row": "Failed data mounts",
        "description": (
            "No update is staged and the library partition did not mount. There is nothing to "
            "roll back to, so the hub keeps the slot it has, fails the unit, and leaves the "
            "operator a console rather than an emergency prompt."
        ),
        "staged_candidate": False,
        "grub_charged_attempts": 0,
        "grub_cleared_candidate": False,
        "booted_slot": "a",
        "mounts": ("/", "/boot/efi", "/state"),
        "expect_exit": 1,
        "expect_status": "degraded",
        "expect_active": "a",
    },
)

SCENARIO_IDS = tuple(scenario["id"] for scenario in SCENARIOS)

RECORDER = "\n".join(
    [
        "#!/bin/sh",
        "# Records the argument list instead of touching the machine, so the proof can show the",
        "# health check really did remount the ESP and really did ask for a reboot.",
        'printf "%s\\n" "$0 $*" >> "LOGFILE"',
        "exit 0",
        "",
    ]
)


class ProofError(RuntimeError):
    """The staged hub could not be built, or the health check did not do what it must."""


def _scenario(scenario_id):
    for scenario in SCENARIOS:
        if scenario["id"] == scenario_id:
            return scenario
    raise ProofError("unknown scenario: " + scenario_id)


def _write(path, text, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)


def staged_state(scenario):
    """The slot state the hub starts the boot with, as the USB installer left it."""
    if not scenario["staged_candidate"]:
        return build_os_image_artifact.initial_slot_state()
    return simulate_slot_rollback.stage_candidate(build_os_image_artifact.initial_slot_state())


def bootloader_environment(scenario, state):
    """The environment block as GRUB leaves it, after it has charged the attempt it spent."""
    environment = dict(build_os_image_artifact.grub_environment(state))
    candidate = state["boot_candidate"]
    if candidate is not None:
        if scenario["grub_cleared_candidate"]:
            # Every attempt spent: GRUB clears the candidate and falls through to the active
            # slot. That is the whole boot-failure rollback, done without userspace.
            environment["boot_candidate"] = ""
            environment["attempts_" + candidate] = "0"
        else:
            environment["attempts_" + candidate] = str(scenario["grub_charged_attempts"])
    return environment


def stage_hub(directory, scenario):
    """Write the files the health check reads, then the two fake tools it may call."""
    if directory.exists():
        shutil.rmtree(str(directory))
    state = staged_state(scenario)
    environment = bootloader_environment(scenario, state)

    _write(directory / "etc/enable-ai/os-version", OS_VERSION + "\n")
    _write(
        directory / build_os_image_artifact.SLOT_STATE_TEMPLATE,
        json.dumps(build_os_image_artifact.initial_slot_state(), indent=2, sort_keys=True) + "\n",
    )
    if scenario.get("staged_record", True):
        _write(
            directory / build_os_image_artifact.SLOT_STATE_RECORD,
            json.dumps(state, indent=2, sort_keys=True) + "\n",
        )
    grubenv = directory / hub_firstboot_health.GRUBENV
    grubenv.parent.mkdir(parents=True, exist_ok=True)
    grubenv.write_bytes(build_os_image_artifact.grub_environment_block(environment))

    _write(
        directory / "proc/cmdline",
        "BOOT_IMAGE=/vmlinuz root=LABEL=root_{0} ro quiet\n".format(scenario["booted_slot"]),
    )
    _write(
        directory / "proc/self/mountinfo",
        "".join(MOUNTINFO_LINES[point] + "\n" for point in scenario["mounts"]),
    )
    # The mount points exist in the read-only root even for the partitions that did not mount.
    for point in ALL_MOUNTS:
        (directory / point.lstrip("/")).mkdir(parents=True, exist_ok=True)

    commands = directory / "commands.log"
    for name in ("mount", "reboot"):
        _write(
            directory / "fake" / name,
            RECORDER.replace("LOGFILE", str(commands)),
            mode=0o755,
        )
    return state, environment, commands


def _recorded_commands(commands):
    """The tools the health check called, with the staging directory taken off the front."""
    if not commands.exists():
        return []
    recorded = []
    for line in commands.read_text(encoding="utf-8").splitlines():
        tool, _, arguments = line.partition(" ")
        recorded.append((os.path.basename(tool) + " " + arguments).strip())
    return recorded


def run_scenario(scenario_id, work_dir, now=DEFAULT_NOW):
    scenario = _scenario(scenario_id)
    directory = Path(work_dir) / scenario["id"]
    state, environment, commands = stage_hub(directory, scenario)

    completed = subprocess.run(
        [
            sys.executable,
            str(HEALTH_SOURCE),
            "--root",
            str(directory),
            "--now",
            now,
            "--json",
            "--mount-binary",
            str(directory / "fake/mount"),
            "--reboot-binary",
            str(directory / "fake/reboot"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    if not completed.stdout.strip():
        raise ProofError(
            "health check produced no report for " + scenario["id"] + ": " + completed.stderr
        )
    report = json.loads(completed.stdout)

    record_path = directory / build_os_image_artifact.SLOT_STATE_RECORD
    # A hub with an empty state partition has no record until this check writes one. That the
    # file exists afterwards is part of what the fresh-flash scenario proves.
    record = json.loads(record_path.read_text(encoding="utf-8"))
    block = (directory / hub_firstboot_health.GRUBENV).read_bytes()
    result = {
        "scenario": scenario["id"],
        "title": scenario["title"],
        "verification_row": scenario["verification_row"],
        "description": scenario["description"],
        "staged_slot_state": state,
        "record_staged": scenario.get("staged_record", True),
        "bootloader_environment_before": environment,
        "booted_slot": scenario["booted_slot"],
        "mounted": list(scenario["mounts"]),
        "exit_code": completed.returncode,
        "stderr": completed.stderr.strip().splitlines(),
        "report": report,
        "slot_state_after": record,
        "bootloader_environment_after": hub_firstboot_health.parse_grub_environment(
            block.decode("ascii")
        ),
        "environment_block_bytes": len(block),
        "commands_run": _recorded_commands(commands),
    }
    _check(scenario, result)
    return result


def _check(scenario, result):
    """The proof asserts its own expectations, so a transcript cannot record a silent regression."""
    if result["exit_code"] != scenario["expect_exit"]:
        raise ProofError(
            "{0}: exit {1}, expected {2}".format(
                scenario["id"], result["exit_code"], scenario["expect_exit"]
            )
        )
    if result["report"]["status"] != scenario["expect_status"]:
        raise ProofError(
            "{0}: status {1}, expected {2}".format(
                scenario["id"], result["report"]["status"], scenario["expect_status"]
            )
        )
    if result["slot_state_after"]["active"] != scenario["expect_active"]:
        raise ProofError(
            "{0}: active slot {1}, expected {2}".format(
                scenario["id"], result["slot_state_after"]["active"], scenario["expect_active"]
            )
        )
    if result["environment_block_bytes"] != hub_firstboot_health.GRUBENV_SIZE:
        raise ProofError(scenario["id"] + ": the environment block changed size")
    expected = build_os_image_artifact.grub_environment(result["slot_state_after"])
    if result["bootloader_environment_after"] != expected:
        raise ProofError(
            scenario["id"] + ": the environment block and the slot state record disagree"
        )
    wanted = scenario.get("expect_commands")
    if wanted is not None and tuple(result["commands_run"]) != tuple(wanted):
        raise ProofError(
            "{0}: ran {1}, expected {2}".format(
                scenario["id"], result["commands_run"], list(wanted)
            )
        )


def run_all(work_dir, now=DEFAULT_NOW):
    return [run_scenario(scenario["id"], work_dir, now) for scenario in SCENARIOS]


def markdown(results):
    lines = [
        "# WP1 first-boot health check proof",
        "",
        "Produced by `make firstboot-health-proof`, which runs "
        "[`scripts/hub_firstboot_health.py`](../../scripts/hub_firstboot_health.py) -- the file "
        "installed into the image as `/usr/local/sbin/enable-ai-firstboot-health` -- against a "
        "staged hub tree. No kernel was booted: the command line and the mount table are staged "
        "files, so this proves the promotion, the rollback and both writes, not that a bootloader "
        "reached them.",
        "",
    ]
    for result in results:
        lines.extend(
            [
                "## {0}".format(result["title"]),
                "",
                "Scenario `{0}`, verification row `{1}` in `docs/OS_IMAGE.md`.".format(
                    result["scenario"], result["verification_row"]
                ),
                "",
                result["description"],
                "",
                "Checks: "
                + ", ".join(
                    "`{0}` {1}".format(check["check"], "pass" if check["passed"] else "FAIL")
                    for check in result["report"]["checks"]
                )
                + ".",
                "",
                "| Step | Slot | Status | Detail |",
                "|---|---|---|---|",
            ]
        )
        for event in result["report"]["events"]:
            lines.append("| {step} | {slot} | {status} | {detail} |".format(**event))
        after = result["slot_state_after"]
        environment = result["bootloader_environment_after"]
        lines.extend(
            [
                "",
                "Exit status `{0}`. Active slot `{1}`, good slots {2}.".format(
                    result["exit_code"],
                    after["active"],
                    ", ".join(
                        "`" + slot + "`" for slot in ("a", "b") if after["good"][slot]
                    ),
                ),
                "",
                "Environment block after: `active_slot={0}` `boot_candidate={1}` "
                "`attempts_a={2}` `attempts_b={3}`.".format(
                    environment["active_slot"],
                    environment["boot_candidate"] or "(empty)",
                    environment["attempts_a"],
                    environment["attempts_b"],
                ),
                "",
                "Commands the check ran: "
                + (", ".join("`" + line + "`" for line in result["commands_run"]) or "none")
                + ".",
                "",
            ]
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scenario", nargs="?", default="all", choices=("all",) + SCENARIO_IDS
    )
    parser.add_argument(
        "--work-dir",
        default=".demo/wp1-firstboot-health",
        help="where the staged hub trees are written",
    )
    parser.add_argument("--now", default=DEFAULT_NOW, help="fixed timestamp for reproducible output")
    parser.add_argument("--output", help="write the proof transcript as JSON")
    parser.add_argument("--markdown", help="write the rendered transcript as Markdown")
    parser.add_argument("--json", action="store_true", help="print the transcript as JSON")
    args = parser.parse_args(argv)

    try:
        if args.scenario == "all":
            results = run_all(args.work_dir, args.now)
        else:
            results = [run_scenario(args.scenario, args.work_dir, args.now)]
    except (ProofError, OSError, ValueError) as exc:
        print("firstboot health proof failed: " + str(exc), file=sys.stderr)
        return 1

    document = {
        "schema": SCHEMA,
        "checked_at": args.now,
        "health_check": "scripts/" + HEALTH_SOURCE.name,
        "installed_as": "/" + build_os_image_artifact.FIRSTBOOT_HEALTH_PATH,
        "booted": False,
        "scenarios": results,
    }
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rendered = markdown(results)
    if args.markdown:
        rendered_path = Path(args.markdown)
        rendered_path.parent.mkdir(parents=True, exist_ok=True)
        rendered_path.write_text(rendered + "\n", encoding="utf-8")

    if args.json:
        json.dump(document, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
