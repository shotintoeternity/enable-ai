"""Boot-test the A/B rows a fresh flash never reaches: a staged candidate slot.

``boot_test_os_image.py`` proves the boot every hub does most often. It cannot prove any of the
others, and it cannot even prove that GRUB reads its environment block: the config seeds
``active_slot=a``, ``boot_candidate=`` and both counters to zero before ``load_env``, and a
freshly built block holds those same four values. A boot where ``load_env`` worked and a boot
where it silently did not are the same boot. Only a block that disagrees with the seed tells
them apart, and only a staged candidate produces one.

So this stages one. Four scenarios, each a sequence of boots over one persistent qcow2 overlay:

``usb-update``
    Plug in a stick carrying a signed bundle and let the hub's own update service install it.
    This is the operator's path end to end: verify, write the inactive slot, stage the
    candidate, reboot, promote -- with nothing staged by hand, and the stick unplugged before
    the candidate boots.

``candidate-promoted``
    Clone slot A into slot B, stage the candidate, reboot. GRUB must select slot B, the health
    check must promote it, and the boot after that must come up on B as the active slot.

``candidate-health-failure``
    The same, with one defect in the candidate root that the health check catches. GRUB selects
    slot B, the health check marks it bad and reboots, and the hub lands back on slot A.

``candidate-exhausted``
    Stage a candidate into a slot with no kernel in it. GRUB spends both attempts on it, one per
    boot, and on the third boot clears the candidate and falls through to slot A on its own --
    the boot-failure rollback, done by the bootloader with no userspace involved.

Nothing here writes to the image artifact: qemu runs against a qcow2 overlay whose backing file
is the image, so the recorded sha256 stays valid. The overlay persists across the boots of one
scenario, because that is the whole point -- what one boot writes is what the next boot reads.

The three ``candidate-*`` scenarios stage their candidate from inside the guest with
``scripts/stage_boot_candidate.py``, a fixture that writes the state an install leaves behind.
They keep doing it that way on purpose: what they test is what the bootloader and the health
check do with a candidate, and reaching those states through a real install every time would
make them slower and no more truthful. ``candidate-exhausted`` could not use a real install at
all -- it needs a slot with no kernel in it, which is the one thing an installer will not
produce. ``usb-update`` is the row that does use the real thing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import boot_test_os_image as boot_test


SCHEMA = "enable-ai/os-image-candidate-boot-test/1"

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "measurements" / "wp1-os-image-candidate-boot-test"
FIXTURE = SCRIPT_DIR / "stage_boot_candidate.py"

EXIT_STATUS = boot_test.EXIT_STATUS
TRANSCRIPT = boot_test.TRANSCRIPT
SHELL_PROMPT = boot_test.SHELL_PROMPT

# Where the fixture lands in the guest. /run is a tmpfs, so it does not touch either root slot
# and it is gone by the next boot -- a staged candidate must not depend on it still being there.
FIXTURE_REMOTE = "/run/stage-boot-candidate.py"

CANDIDATE_SLOT = "b"
CANDIDATE_ATTEMPTS = 2
CANDIDATE_VERSION = "boot-test-candidate"

# GRUB names the entry it is about to start. This is the only per-boot evidence of the
# bootloader's choice that survives without a console login, and it is what the boots with no
# userspace -- the ones where the candidate slot has no kernel -- are read from.
BOOTING_A = "Booting `Enable AI Hub OS root A'"
BOOTING_B = "Booting `Enable AI Hub OS root B'"

# What GRUB says when the entry it selected has no kernel to load. Slot B is an empty
# filesystem in the exhausted scenario, so this is the expected end of those boots.
NO_KERNEL = "error: file `/boot/"


class ScenarioError(RuntimeError):
    """The scenario could not be run."""


# --- the staging fixture -----------------------------------------------------------------------


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fixture_text(path=FIXTURE):
    """The fixture as it will exist in the guest: every line, each ending in one newline."""
    return "".join(line + "\n" for line in Path(path).read_text(encoding="utf-8").splitlines())


FIXTURE_DIGEST = _sha256_text(fixture_text())


# --- scenario vocabulary -----------------------------------------------------------------------


def claim(text, where, contains=(), absent=()):
    """One thing a boot must show. ``where`` is ``transcript`` or the command that answers it."""
    return {
        "claim": text,
        "where": where,
        "contains": list(contains),
        "absent": list(absent),
    }


def boot(name, purpose, *, login=True, send_fixture=False, commands=(), end="poweroff",
         until=None, claims=(), media=False):
    return {
        "boot": name,
        "purpose": purpose,
        "login": login,
        "send_fixture": send_fixture,
        # Whether this boot has the update stick plugged in. Only the install boot does: an
        # update that only installs while its media is still attached has not really installed.
        "media": media,
        "commands": list(commands),
        # poweroff: log in, ask, shut down cleanly. self: the guest ends the boot itself, which
        # with -no-reboot is what a health-check rollback looks like. until: watch for a string
        # and then stop qemu, for a boot that never reaches userspace at all.
        "end": end,
        "until": until,
        "claims": list(claims),
    }


# Wait for the boot to finish before touching anything the boot is still writing.
#
# This found the getty ordering defect by walking into it. `enable-ai-firstboot-health.service`
# was ordered `Before=multi-user.target`, which orders it before the target is *reached* and not
# before the units wanted by it -- so the getty started in parallel, and the login prompt could
# appear while the health check was still deciding. Staging into that window meant two processes
# writing /state/enable-ai/slot-state.json through the same `.json.new` temporary name, and
# whichever renamed second found its source already gone. That is exactly what happened on the
# one scenario with no slot copy to slow it down; the clone in the other two took long enough
# that the race never showed, which is the worst way for a harness to be correct.
#
# The image carries both halves of the fix now -- the getty waits for the verdict, the temporary
# name carries a pid -- and this wait stays regardless. A harness that reads state while a boot
# is still settling is asking a question with no defined answer.
SETTLE = (("systemctl is-system-running --wait", EXIT_STATUS),)

CLONE_SLOT_B = (
    # A candidate root arrives as an update bundle's root.img. There is no bundle here, so the
    # candidate is a copy of the running slot: same kernel, same units, same health check.
    ("dd if=/dev/vda2 of=/dev/vda3 bs=4M", TRANSCRIPT),
    # The copy carries slot A's label and UUID. Both have to change before anything resolves
    # root_b, and tune2fs refuses to touch a checksummed filesystem it has not seen checked.
    ("e2fsck -fp /dev/vda3", TRANSCRIPT),
    # No tty on stdin: tune2fs asks before touching a checksummed filesystem, and a console
    # driver that has to answer a prompt it did not expect is a console driver that hangs.
    ("tune2fs -U random /dev/vda3 < /dev/null", TRANSCRIPT),
    ("e2label /dev/vda3 root_b", EXIT_STATUS),
    ("e2label /dev/vda3", TRANSCRIPT),
    ("mkdir -p /run/candidate", EXIT_STATUS),
    ("mount /dev/vda3 /run/candidate", EXIT_STATUS),
    # Nothing else is done to the copy. The image names no slot in its own /etc/fstab, so the
    # bytes that boot slot A boot slot B once the filesystem carries slot B's label -- which is
    # the point of the label change above, and the whole reason this is a copy and not a build.
    ("cat /run/candidate/etc/fstab", TRANSCRIPT),
    ("grep -c root_ /run/candidate/etc/fstab", TRANSCRIPT),
)

BREAK_CANDIDATE = (
    # os-version-readable is the first check run_checks() makes and the cheapest one to fail
    # from a console: a candidate that cannot say what it is has no business being promoted.
    ("rm -f /run/candidate/etc/enable-ai/os-version", EXIT_STATUS),
    ("test ! -e /run/candidate/etc/enable-ai/os-version", EXIT_STATUS),
)

UNMOUNT_CANDIDATE = (("umount /run/candidate", EXIT_STATUS),)

STAGE_CANDIDATE = (
    ("sha256sum " + FIXTURE_REMOTE, TRANSCRIPT),
    # The ESP is mounted read-only, exactly as it is on a running hub. The window is opened for
    # the write and closed again, which is what hub_firstboot_health.py does too.
    ("mount -o remount,rw /boot/efi", EXIT_STATUS),
    (
        "python3 {0} --slot {1} --attempts {2} --version {3}".format(
            FIXTURE_REMOTE, CANDIDATE_SLOT, CANDIDATE_ATTEMPTS, CANDIDATE_VERSION
        ),
        EXIT_STATUS,
    ),
    ("mount -o remount,ro /boot/efi", EXIT_STATUS),
    ("cat /state/enable-ai/slot-state.json", EXIT_STATUS),
    ("tr -d '#' < /boot/efi/grubenv", EXIT_STATUS),
    ("sync", EXIT_STATUS),
)

# What a boot that reached userspace is asked. Every one is read-only.
LANDED_CHECKS = (
    ("cat /proc/cmdline", TRANSCRIPT),
    ("findmnt -no SOURCE,TARGET /", TRANSCRIPT),
    ("findmnt -no SOURCE,TARGET /boot/efi", EXIT_STATUS),
    ("findmnt -no SOURCE,TARGET /state", EXIT_STATUS),
    ("findmnt -no SOURCE,TARGET /library", EXIT_STATUS),
    ("systemctl is-system-running --wait", EXIT_STATUS),
    ("systemctl --failed --no-legend --plain", EXIT_STATUS),
    ("cat /state/enable-ai/slot-state.json", EXIT_STATUS),
    ("cat /state/enable-ai/last-boot.json", EXIT_STATUS),
    ("tr -d '#' < /boot/efi/grubenv", EXIT_STATUS),
)

CMDLINE = "cat /proc/cmdline"
SLOT_STATE = "cat /state/enable-ai/slot-state.json"
BOOT_REPORT = "cat /state/enable-ai/last-boot.json"
GRUBENV = "tr -d '#' < /boot/efi/grubenv"
ROOT_MOUNT = "findmnt -no SOURCE,TARGET /"

STAGED_CLAIMS = (
    claim(
        "the staging fixture arrived in the guest intact",
        "sha256sum " + FIXTURE_REMOTE,
        contains=(FIXTURE_DIGEST,),
    ),
    claim(
        "the staged record names slot b with two attempts left",
        SLOT_STATE,
        contains=('"boot_candidate": "b"', '"b": 2', '"status": "installed"'),
    ),
    claim(
        "the environment block the bootloader reads says the same",
        GRUBENV,
        contains=("active_slot=a", "boot_candidate=b", "attempts_b=2"),
    ),
)


def _stage_boot(name, purpose, clone, break_candidate=False):
    commands = list(SETTLE)
    if clone:
        commands.extend(CLONE_SLOT_B)
        if break_candidate:
            commands.extend(BREAK_CANDIDATE)
        commands.extend(UNMOUNT_CANDIDATE)
    commands.extend(STAGE_CANDIDATE)
    claims = list(STAGED_CLAIMS)
    if clone:
        claims.insert(
            0,
            claim(
                "the candidate slot carries its own root label",
                "e2label /dev/vda3",
                contains=("root_b",),
            ),
        )
        claims.insert(
            1,
            claim(
                "the copied root names no slot of its own, so it needed no correction",
                "grep -c root_ /run/candidate/etc/fstab",
                contains=("0",),
            ),
        )
    return boot(name, purpose, send_fixture=True, commands=commands, claims=claims)


LIBRARY_MARKER = "/library/enable-ai/boot-test-marker"
UPDATE_REPORT = "cat /state/enable-ai/update-report.json"

USB_UPDATE_INSTALL = (
    ("mkdir -p /library/enable-ai", EXIT_STATUS),
    ("echo installed-before-the-update > " + LIBRARY_MARKER, EXIT_STATUS),
    ("lsblk -nro NAME,TYPE,LABEL", TRANSCRIPT),
    # The operator's command, exactly as an operator would type it. --architecture is what makes
    # a bundle built for another board a refusal rather than an install.
    (
        "enable-ai-update --from-usb --architecture arm64 --json "
        "> /state/enable-ai/update-report.json",
        EXIT_STATUS,
    ),
    (UPDATE_REPORT.replace("cat ", "grep -o '\"status\": \"[a-z-]*\"' "), TRANSCRIPT),
    ("cat /state/enable-ai/slot-state.json", EXIT_STATUS),
    ("tr -d '#' < /boot/efi/grubenv", EXIT_STATUS),
    ("sync", EXIT_STATUS),
)

SCENARIOS = {
    "usb-update": {
        "title": "A signed update installed from removable media boots and is promoted",
        "proves": (
            "the update service on the hub verifies a signed bundle, writes it into the inactive "
            "slot, stages the candidate, and the hub boots and promotes what it installed"
        ),
        "media": True,
        "boots": [
            boot(
                "install",
                "install a signed bundle from the stick, with nothing staged by hand",
                media=True,
                commands=tuple(SETTLE) + USB_UPDATE_INSTALL,
                claims=[
                    claim(
                        "the update service installed the bundle and is waiting for a reboot",
                        UPDATE_REPORT.replace("cat ", "grep -o '\"status\": \"[a-z-]*\"' "),
                        contains=['"status": "installed-waiting-for-reboot"'],
                    ),
                    claim(
                        "it staged the slot the hub is not running from",
                        SLOT_STATE,
                        contains=['"boot_candidate": "b"', '"b": 2', '"status": "installed"'],
                    ),
                    claim(
                        "the bootloader was told about it too",
                        GRUBENV,
                        contains=["active_slot=a", "boot_candidate=b", "attempts_b=2"],
                    ),
                ],
            ),
            boot(
                "installed",
                "the boot that runs what was installed, with the stick removed",
                commands=LANDED_CHECKS + (("cat " + LIBRARY_MARKER, EXIT_STATUS),),
                claims=[
                    claim(
                        "GRUB booted the slot the update service staged",
                        "transcript",
                        contains=[BOOTING_B],
                        absent=[BOOTING_A],
                    ),
                    claim("the kernel mounted the updated slot", CMDLINE,
                          contains=["root=LABEL=root_b"]),
                    claim("the updated partition is the running root", ROOT_MOUNT,
                          contains=["/dev/vda3"]),
                    claim("no unit failed", "systemctl --failed --no-legend --plain",
                          absent=["loaded"]),
                    claim(
                        "the health check promoted the installed slot",
                        SLOT_STATE,
                        contains=['"active": "b"', '"boot_candidate": null', '"status": "promoted"'],
                    ),
                    claim(
                        "the library survived the update",
                        "cat " + LIBRARY_MARKER,
                        contains=["installed-before-the-update"],
                    ),
                ],
            ),
        ],
    },
    "candidate-promoted": {
        "title": "An update staged into slot B boots and is promoted",
        "proves": (
            "the bootloader reads the environment block, selects the staged candidate, and the "
            "health check promotes it to the active slot"
        ),
        "boots": [
            _stage_boot(
                "stage",
                "copy slot A into slot B, correct its root label, and stage it as the candidate",
                clone=True,
            ),
            boot(
                "candidate",
                "the boot GRUB should give to the candidate, and the health check should promote",
                commands=LANDED_CHECKS,
                claims=[
                    claim(
                        "GRUB read the environment block and selected the candidate entry",
                        "transcript",
                        contains=[BOOTING_B],
                        absent=[BOOTING_A],
                    ),
                    claim(
                        "the kernel was told to mount the candidate slot",
                        CMDLINE,
                        contains=["root=LABEL=root_b"],
                    ),
                    claim("the candidate partition is the running root", ROOT_MOUNT,
                          contains=["/dev/vda3"]),
                    claim("no unit failed", "systemctl --failed --no-legend --plain",
                          absent=["loaded"]),
                    claim(
                        "the health check promoted the candidate",
                        SLOT_STATE,
                        contains=['"active": "b"', '"boot_candidate": null', '"status": "promoted"'],
                    ),
                    claim(
                        "both slots are now good",
                        SLOT_STATE,
                        contains=['"a": true', '"b": true'],
                    ),
                    claim(
                        "the promotion was written back to the environment block",
                        GRUBENV,
                        contains=["active_slot=b", "attempts_b=0"],
                        absent=["boot_candidate=b"],
                    ),
                    claim(
                        "the boot report says the candidate slot was the one that booted",
                        BOOT_REPORT,
                        contains=['"booted_slot": "b"', '"status": "promoted"'],
                    ),
                ],
            ),
            boot(
                "promoted",
                "the boot after promotion, on the slot that is now active with no candidate",
                commands=LANDED_CHECKS,
                claims=[
                    claim("GRUB booted slot B as the active slot", "transcript",
                          contains=[BOOTING_B], absent=[BOOTING_A]),
                    claim("the kernel mounted slot B", CMDLINE, contains=["root=LABEL=root_b"]),
                    claim(
                        "no candidate is staged any more",
                        GRUBENV,
                        contains=["active_slot=b", "boot_candidate="],
                        absent=["boot_candidate=b"],
                    ),
                    claim(
                        "the health check passed on the slot it is already active on",
                        BOOT_REPORT,
                        contains=['"booted_slot": "b"', '"status": "passed"'],
                    ),
                    claim(
                        "the environment block needed no correction",
                        BOOT_REPORT,
                        contains=['"step": "write-environment-block"', '"status": "unchanged"'],
                    ),
                ],
            ),
        ],
    },
    "candidate-health-failure": {
        "title": "A candidate that fails its health check is marked bad and rolled back",
        "proves": (
            "the health check runs on the candidate the bootloader selected, refuses to promote "
            "it, and reboots the hub back onto the previous good slot"
        ),
        "boots": [
            _stage_boot(
                "stage",
                "stage a candidate whose root cannot answer the first health check",
                clone=True,
                break_candidate=True,
            ),
            boot(
                "candidate",
                "the candidate boot, which must fail its health check and reboot itself",
                login=False,
                end="self",
                claims=[
                    claim(
                        "GRUB selected the candidate entry",
                        "transcript",
                        contains=[BOOTING_B],
                        absent=[BOOTING_A],
                    ),
                    claim(
                        "the health unit failed on the candidate",
                        "transcript",
                        # systemd prints the unit id and the description together and
                        # ellipsizes to the console width, so neither half is safe to match
                        # whole. Both of these survive the cut.
                        contains=["Failed to start enable-ai-", "first boot health mark"],
                    ),
                    claim(
                        "the hub rebooted itself out of the candidate",
                        "transcript",
                        contains=["reboot: Restarting system"],
                    ),
                    # Nothing here claims the candidate never reached a login prompt. getty is
                    # not ordered after the health unit, so a prompt can appear in the seconds
                    # between the failed check and the reboot landing -- it did, in the run this
                    # was written from. That race says nothing about the rollback; the kernel's
                    # own reboot line and what the next boot found do.
                ],
            ),
            boot(
                "rolled-back",
                "the boot after the rollback, which must come up on the previous good slot",
                commands=LANDED_CHECKS,
                claims=[
                    claim("GRUB booted slot A", "transcript", contains=[BOOTING_A],
                          absent=[BOOTING_B]),
                    claim("the kernel mounted slot A", CMDLINE, contains=["root=LABEL=root_a"]),
                    claim("slot A is the running root", ROOT_MOUNT, contains=["/dev/vda2"]),
                    claim(
                        "the candidate is marked bad and the update rolled back",
                        SLOT_STATE,
                        contains=['"active": "a"', '"b": false', '"status": "rolled-back"'],
                    ),
                    claim(
                        "no candidate is staged any more",
                        GRUBENV,
                        contains=["active_slot=a", "boot_candidate=", "attempts_b=0"],
                        absent=["boot_candidate=b"],
                    ),
                    claim("no unit failed on the slot rolled back to",
                          "systemctl --failed --no-legend --plain", absent=["loaded"]),
                ],
            ),
        ],
    },
    "candidate-exhausted": {
        "title": "A candidate that never boots exhausts its attempts and the bootloader gives up",
        "proves": (
            "the attempt counter is charged before the kernel starts, saved across a boot that "
            "never reaches userspace, and cleared by the bootloader alone when it runs out"
        ),
        "boots": [
            _stage_boot(
                "stage",
                "stage a candidate into the empty slot the build made, with no kernel in it",
                clone=False,
            ),
            boot(
                "attempt-1",
                "the first attempt: GRUB must charge it, then find nothing to boot",
                login=False,
                end="until",
                until=NO_KERNEL,
                claims=[
                    claim("GRUB selected the candidate entry", "transcript",
                          contains=[BOOTING_B], absent=[BOOTING_A]),
                    claim("the candidate slot has no kernel to load", "transcript",
                          contains=[NO_KERNEL]),
                    claim("no kernel started", "transcript", absent=["login:"]),
                ],
            ),
            boot(
                "attempt-2",
                "the second and last attempt, spent the same way",
                login=False,
                end="until",
                until=NO_KERNEL,
                claims=[
                    claim("GRUB selected the candidate entry again", "transcript",
                          contains=[BOOTING_B], absent=[BOOTING_A]),
                    claim("the candidate slot still has no kernel", "transcript",
                          contains=[NO_KERNEL]),
                ],
            ),
            boot(
                "fell-through",
                "the boot after the attempts run out, which the bootloader must give to slot A",
                commands=LANDED_CHECKS,
                claims=[
                    claim(
                        "the bootloader gave up on the candidate and booted the active slot",
                        "transcript",
                        contains=[BOOTING_A],
                        absent=[BOOTING_B],
                    ),
                    claim("the kernel mounted slot A", CMDLINE, contains=["root=LABEL=root_a"]),
                    claim(
                        "the bootloader spent both attempts and cleared the candidate itself",
                        GRUBENV,
                        contains=["active_slot=a", "boot_candidate=", "attempts_b=0"],
                        absent=["boot_candidate=b"],
                    ),
                    claim(
                        "userspace mirrored a rollback it did not make",
                        BOOT_REPORT,
                        contains=['"step": "exhaust-boot-attempts"', '"status": "rolled-back"'],
                    ),
                    claim(
                        "the environment block was already right, so GRUB is what wrote it",
                        BOOT_REPORT,
                        contains=['"step": "write-environment-block"', '"status": "unchanged"'],
                    ),
                    claim(
                        "the record marks the slot that never booted bad",
                        SLOT_STATE,
                        contains=['"active": "a"', '"b": false', '"status": "rolled-back"'],
                    ),
                ],
            ),
        ],
    },
}


# --- running one boot --------------------------------------------------------------------------


def _prepare_scenario_disks(image, firmware, work_dir):
    """Firmware, varstore and a copy-on-write overlay, made once and kept across the boots.

    ``boot_test_os_image`` rebuilds its overlay for every run, which is right for a test whose
    boots are independent. Here they are not: what one boot writes to the ESP is the whole
    subject of the next one.
    """
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    code = work_dir / "edk2-code.fd"
    shutil.copyfile(firmware, code)
    with code.open("r+b") as handle:
        handle.truncate(max(boot_test.FLASH_BYTES, code.stat().st_size))

    varstore = work_dir / "edk2-vars.fd"
    with varstore.open("wb") as handle:
        handle.truncate(boot_test.FLASH_BYTES)

    overlay = work_dir / "overlay.qcow2"
    if overlay.exists():
        overlay.unlink()
    subprocess.run(
        ["qemu-img", "create", "-f", "qcow2", "-F", "raw", "-b",
         str(Path(image).resolve()), str(overlay)],
        check=True,
        capture_output=True,
    )
    return code, varstore, overlay


def _capture(console, echoed, printed, marker):
    """The command's own output, between the tty's echo of the marker and the shell's."""
    body = console.text[echoed:printed - len(marker)]
    _, _, output = body.partition("\n")
    return output.replace("\r", "").strip("\n")


def _send_fixture(console, text, timeout):
    """Type the staging fixture into the guest, a line at a time, and leave it on the tmpfs."""
    delimiter = "EAI_FIXTURE_EOF"
    console.send("cat > {0} <<'{1}'\n".format(FIXTURE_REMOTE, delimiter))
    for line in text.splitlines():
        console.send(line + "\n")
        time.sleep(0.02)
    seen = len(console.text)
    console.send(delimiter + "\n")
    return console.wait_for(SHELL_PROMPT, timeout=timeout, since=seen) >= 0


def _run_commands(console, commands, timeout):
    """Ask the console each command in turn, keeping its exit status and what it printed."""
    checks = []
    for index, (command, verdict) in enumerate(commands):
        marker = boot_test._check_marker(index)
        seen = len(console.text)
        console.send("{0}; echo {1}$?\n".format(command, marker))
        echoed = console.wait_for(marker, timeout=timeout, since=seen)
        printed = console.wait_for(marker, timeout=timeout, since=echoed) if echoed >= 0 else -1
        if printed < 0:
            return checks, "the console stopped answering after: " + command
        status = console.text[printed:].split("\n", 1)[0].strip()
        checks.append(
            {
                "command": command,
                "verdict": verdict,
                "exit_status": int(status) if status.isdigit() else None,
                "output": _capture(console, echoed, printed, marker),
            }
        )
    return checks, None


def _login(console, password, timeout):
    seen = len(console.text)
    console.send(boot_test.CONSOLE_USER + "\n")
    if console.wait_for("Password:", timeout=timeout, since=seen) < 0:
        return "the login prompt never asked for a password"
    seen = len(console.text)
    console.send(password + "\n")
    if console.wait_for(SHELL_PROMPT, timeout=timeout, since=seen) < 0:
        return "the root credential was not accepted at the console"
    seen = len(console.text)
    console.send("stty cols 200\n")
    console.wait_for(SHELL_PROMPT, timeout=timeout, since=seen)
    return None


def _evaluate(claims, transcript, checks):
    """Decide every claim the boot made against what the console and the transcript said."""
    outputs = {check["command"]: check["output"] for check in checks}
    decided = []
    for item in claims:
        where = item["where"]
        if where == "transcript":
            haystack = transcript
            missing_source = False
        else:
            haystack = outputs.get(where, "")
            missing_source = where not in outputs
        if missing_source:
            detail = "the command that answers this was never run: " + where
            passed = False
        else:
            absent = [needle for needle in item["absent"] if needle in haystack]
            unmet = [needle for needle in item["contains"] if needle not in haystack]
            passed = not absent and not unmet
            detail = "shown" if passed else "; ".join(
                ["missing: " + needle for needle in unmet]
                + ["present but must not be: " + needle for needle in absent]
            )
        decided.append(
            {"claim": item["claim"], "where": where, "passed": passed, "detail": detail}
        )
    return decided


def _wait_for_exit(process, timeout, what):
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return "the guest did not " + what + " within " + str(timeout) + "s"
    return None


def run_one_boot(spec, context):
    """Start qemu on the scenario's overlay, drive one boot, and record what it showed."""
    command = boot_test._qemu_command(
        context["qemu"], context["code"], context["varstore"], context["overlay"],
        context["memory_mib"], media=context["usb_image"] if spec["media"] else None,
    )
    started = time.monotonic()
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0
    )
    console = boot_test.SerialConsole(process)
    checks = []
    reason = None
    ended = spec["end"]
    try:
        if spec["login"]:
            if console.wait_for("login:", timeout=context["timeout"]) < 0:
                reason = "no login prompt appeared to log in at"
            else:
                reason = _login(console, context["password"], context["check_timeout"])
            if reason is None and spec["send_fixture"]:
                if not _send_fixture(console, context["fixture_text"], context["check_timeout"]):
                    reason = "the staging fixture could not be written to the guest"
            if reason is None:
                checks, reason = _run_commands(
                    console, spec["commands"], context["check_timeout"]
                )
            # The shutdown has to be clean: what this boot wrote to the ESP and the state
            # partition is the input to the next one, and a killed qemu owes it nothing.
            if reason is None:
                console.send("poweroff\n")
                reason = _wait_for_exit(process, context["shutdown_timeout"], "shut down")
        elif ended == "until":
            # A boot that never reaches a kernel has nothing to shut down. GRUB parks on its
            # error; seeing the error is the end of the boot, and the attempt it charged was
            # saved before the entry ever ran.
            if console.wait_for(spec["until"], timeout=context["timeout"]) < 0:
                reason = "the boot never printed what it was expected to stop at"
        else:
            # end == "self": the guest ends the boot on its own. Nothing to send; with
            # -no-reboot, a health-check rollback rebooting is qemu exiting.
            reason = _wait_for_exit(process, context["timeout"], "end the boot on its own")
    except OSError as exc:
        # A guest that dies mid-command turns the next console write into a broken pipe. The
        # transcript up to that point is the evidence of what killed it, and it only exists in
        # this process's memory until the record is written, so this must not propagate.
        reason = "the console could not be driven: " + str(exc)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=20)
    elapsed = round(time.monotonic() - started, 1)

    transcript = console.text
    reached, failures = boot_test._analyse(transcript)
    claims = _evaluate(spec["claims"], transcript, checks)
    refused = [
        check for check in checks
        if check["verdict"] == EXIT_STATUS and check["exit_status"] != 0
    ]
    return {
        "boot": spec["boot"],
        "purpose": spec["purpose"],
        "passed": reason is None and not refused and all(item["passed"] for item in claims),
        "reason": reason,
        "stages_reached": reached,
        "console_faults": failures,
        "checks": checks,
        "refused_checks": [check["command"] for check in refused],
        "claims": claims,
        "elapsed_seconds": elapsed,
        "qemu_command": [token.replace(str(ROOT) + "/", "") for token in command],
        "transcript": transcript,
    }


def run_scenario(name, context):
    scenario = SCENARIOS[name]
    if scenario.get("media") and not context["usb_image"]:
        raise ScenarioError(
            name + " installs from removable media, so --usb-image is required. Build one with "
            "scripts/build_update_bundle.py --usb-image."
        )
    code, varstore, overlay = _prepare_scenario_disks(
        context["image"], context["firmware"], Path(context["work_dir"]) / name
    )
    local = dict(context, code=code, varstore=varstore, overlay=overlay)
    boots = []
    for spec in scenario["boots"]:
        print("  {0}: {1}".format(spec["boot"], spec["purpose"]))
        result = run_one_boot(spec, local)
        boots.append(result)
        verdict = "passed" if result["passed"] else "FAILED"
        print("    {0} ({1}s)".format(verdict, result["elapsed_seconds"]))
        for item in result["claims"]:
            print("      {0}  {1}".format("yes" if item["passed"] else "no ", item["claim"]))
            if not item["passed"]:
                print("           {0}".format(item["detail"]))
        for command in result["refused_checks"]:
            print("      refused: {0}".format(command))
        if result["reason"]:
            print("      {0}".format(result["reason"]))
        if not result["passed"]:
            # A boot is the input to the next one. Carrying on past a failure would test a hub
            # that is not in the state the next boot assumes, and record the result as if it were.
            print("    stopping this scenario: the next boot would start from an unknown state")
            break
    return {
        "scenario": name,
        "title": scenario["title"],
        "proves": scenario["proves"],
        "passed": bool(boots) and all(item["passed"] for item in boots)
        and len(boots) == len(scenario["boots"]),
        "boots": boots,
    }


def _write_results(args, identity, scenarios, fixture_digest):
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for scenario in scenarios:
        for result in scenario["boots"]:
            transcript = result.pop("transcript")
            log_name = "serial-{0}-{1}.log".format(scenario["scenario"], result["boot"])
            (output_dir / log_name).write_text(transcript, encoding="utf-8")
            result["serial_log"] = log_name
    record = {
        "schema": SCHEMA,
        "image": Path(args.image).name,
        "image_sha256": identity["image_sha256"],
        "sha256_matches_build_record": identity["sha256_verified"],
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "emulated": True,
        "machine": "qemu-system-aarch64 -machine virt -cpu cortex-a72",
        "staging_fixture": {
            "path": "scripts/" + FIXTURE.name,
            "sha256": fixture_digest,
            "installed_at": FIXTURE_REMOTE,
        },
        "scenarios": scenarios,
    }
    path = output_dir / "candidate-boot-test.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path, record


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default=None,
                        help="disk image to boot (default: the image the build record names)")
    parser.add_argument("--build-record", default=str(boot_test.DEFAULT_BUILD_RECORD),
                        help="build record whose image_sha256 the image must match")
    parser.add_argument("--firmware", default=None, help="AArch64 UEFI code firmware blob")
    parser.add_argument("--scenario", default="all",
                        choices=("all",) + tuple(SCENARIOS), help="which scenario to run")
    parser.add_argument(
        "--usb-image",
        help="raw filesystem image carrying an enable-ai-update/ directory, attached as a second "
        "disk for the scenario that installs from it",
    )
    parser.add_argument("--root-password-file",
                        help="file holding the root console password. Staging needs a console, "
                             "so this run cannot happen without it")
    parser.add_argument("--root-password", help="root console password, literal form")
    parser.add_argument("--memory-mib", type=int, default=2048)
    parser.add_argument("--timeout", type=int, default=300,
                        help="seconds to wait for a boot to reach what it is watched for")
    parser.add_argument("--check-timeout", type=int, default=1800,
                        help="seconds to wait for one console command. A ceiling, not a delay: "
                        "installing an update hashes, verifies and writes 1.5 GiB under emulation")
    parser.add_argument("--shutdown-timeout", type=int, default=180,
                        help="seconds to wait for the guest to end the boot")
    parser.add_argument("--work-dir", default=None)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args(argv)
    if args.image is None:
        args.image = str(boot_test.default_image(args.build_record))
    if args.work_dir is None:
        args.work_dir = str(Path(args.output_dir) / "work")
    return args


def main(argv=None):
    try:
        args = parse_args(argv)
        password = boot_test.console_password(args)
        if not password:
            raise ScenarioError(
                "no console password was given. Every scenario stages its candidate from the "
                "hub's own console, so --root-password-file is required."
            )
        qemu = boot_test._require_qemu()
        firmware = boot_test._find_firmware(args.firmware)
        identity = boot_test._verify_image(args.image, args.build_record)
    except (ScenarioError, boot_test.BootTestError) as error:
        print("candidate boot test failed: {0}".format(error), file=sys.stderr)
        return 2

    text = fixture_text()
    context = {
        "qemu": qemu,
        "firmware": firmware,
        "image": args.image,
        "password": password,
        "fixture_text": text,
        "memory_mib": args.memory_mib,
        "timeout": args.timeout,
        "check_timeout": args.check_timeout,
        "shutdown_timeout": args.shutdown_timeout,
        "work_dir": args.work_dir,
        "usb_image": args.usb_image,
    }
    names = tuple(SCENARIOS) if args.scenario == "all" else (args.scenario,)
    scenarios = []
    for name in names:
        print("{0}: {1}".format(name, SCENARIOS[name]["title"]))
        scenarios.append(run_scenario(name, context))

    path, record = _write_results(args, identity, scenarios, _sha256_text(text))
    print("")
    for scenario in record["scenarios"]:
        print("{0}: {1}".format("passed" if scenario["passed"] else "FAILED", scenario["scenario"]))
    print("\nrecord: {0}".format(path))
    return 0 if all(scenario["passed"] for scenario in record["scenarios"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
