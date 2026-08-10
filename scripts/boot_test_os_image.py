"""Boot-test a built hub OS image under qemu and record what the console said.

The image artifact from ``build_os_image_artifact.py`` is checksum-verified but says nothing
about whether a machine will start from it. This runs the real boot chain -- UEFI firmware,
GRUB, kernel, initramfs, systemd, and the first-boot health unit -- inside qemu and writes the
serial transcript next to a machine-readable record.

Two modes exist because they answer different questions:

``as-built``
    Boot the artifact exactly as it is. This is the honest test of the shipped image.

``grub-modules``
    Boot the same artifact but load ``part_gpt``/``ext2`` from the GRUB command line first.
    This isolates whether a GRUB config defect is the only thing between the image and a
    working boot, without rebuilding the image on a Linux host.

The disk artifact is never written to: qemu runs against a qcow2 overlay whose backing file is
the image, so the recorded sha256 stays valid.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


SCHEMA = "enable-ai/os-image-boot-test/1"

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "measurements" / "wp1-os-image-boot-test"

FIRMWARE_CANDIDATES = (
    "/opt/homebrew/share/qemu/edk2-aarch64-code.fd",
    "/usr/local/share/qemu/edk2-aarch64-code.fd",
    "/usr/share/AAVMF/AAVMF_CODE.fd",
    "/usr/share/qemu-efi-aarch64/QEMU_EFI.fd",
    "/usr/share/edk2/aarch64/QEMU_EFI.fd",
)

# The pflash pair on the qemu "virt" board is two 64 MiB banks.
FLASH_BYTES = 64 * 1024 * 1024

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>()][A-Za-z0-9]?")

GRUB_MODULE_COMMANDS = (
    "insmod part_gpt",
    "insmod ext2",
    "insmod search_label",
    "insmod linux",
    "search --no-floppy --label root_a --set=root",
)

# Every stage of the chain, in the order a healthy boot passes through them: a stage name and
# the console patterns that prove the stage was reached. These have to survive `quiet` on the
# kernel command line, which suppresses the banners a boot log usually identifies itself by.
# What still gets through is a printk timestamp and systemd's own status column, so match
# those rather than "Linux version" or "Welcome to Debian".
STAGES = (
    ("uefi_firmware", (r"UEFI firmware",)),
    ("grub_started", (r"GNU GRUB",)),
    ("kernel_started", (r"\[\s*\d+\.\d{6}\]", r"EFI stub:", r"Linux version")),
    (
        "userspace_started",
        (r"systemd\[1\]", r"\[\s*OK\s*\]", r"\[FAILED\]", r"\[DEPEND\]", r"emergency mode"),
    ),
    ("health_unit_ran", (r"enable-ai-firstboot-health", r"Enable AI first boot health mark")),
    ("login_prompt", (r"\blogin:",)),
)

# Substrings that mean the boot definitively failed, mapped to a plain diagnosis.
FAILURES = (
    ("no such device: root_a", "GRUB could not resolve the root_a filesystem label"),
    ("you need to load the kernel first", "GRUB never loaded a kernel"),
    ("Failed to boot both default and fallback entries", "GRUB exhausted every boot entry"),
    ("Kernel panic", "kernel panicked"),
    ("Unable to mount root fs", "kernel could not mount the root filesystem"),
    ("Failed to mount state.mount", "the state partition did not mount"),
    ("Failed to mount library.mount", "the library partition did not mount"),
    ("Failed to mount boot-efi.mount", "the ESP did not mount"),
    ("You are in emergency mode", "systemd dropped to emergency mode instead of rolling back"),
    (
        "the root account is locked",
        "the emergency shell is unreachable: the root account is locked",
    ),
)


class BootTestError(RuntimeError):
    """The boot test could not be run."""


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _clean(text):
    return ANSI.sub("", text)


def _find_firmware(explicit):
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise BootTestError(f"UEFI firmware not found: {path}")
        return path
    for candidate in FIRMWARE_CANDIDATES:
        if Path(candidate).is_file():
            return Path(candidate)
    raise BootTestError(
        "No AArch64 UEFI firmware found. Install it (macOS: brew install qemu, Debian: "
        "apt-get install qemu-efi-aarch64) or pass --firmware."
    )


def _require_qemu():
    binary = shutil.which("qemu-system-aarch64")
    if not binary:
        raise BootTestError(
            "qemu-system-aarch64 not found. Install qemu (macOS: brew install qemu, Debian: "
            "apt-get install qemu-system-arm)."
        )
    return binary


def _verify_image(image, build_record):
    """Confirm the image on disk is the artifact the build record describes."""
    image = Path(image)
    if not image.is_file():
        raise BootTestError(f"Image not found: {image}")
    digest = _sha256(image)
    if not build_record:
        return {"image_sha256": digest, "expected_sha256": None, "sha256_verified": None}
    record_path = Path(build_record)
    if not record_path.is_file():
        raise BootTestError(f"Build record not found: {record_path}")
    expected = json.loads(record_path.read_text(encoding="utf-8")).get("image_sha256")
    if expected and expected != digest:
        raise BootTestError(
            f"Image sha256 {digest} does not match the build record value {expected}. "
            "The boot test would not be testing the recorded artifact."
        )
    return {
        "image_sha256": digest,
        "expected_sha256": expected,
        "sha256_verified": bool(expected),
    }


def _prepare_disks(image, firmware, work_dir):
    """Build a throwaway varstore and a copy-on-write overlay over the pristine image."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    code = work_dir / "edk2-code.fd"
    shutil.copyfile(firmware, code)
    # Some distributions ship a firmware blob smaller than the flash bank; pad it so qemu
    # accepts it as pflash.
    with code.open("r+b") as handle:
        handle.truncate(max(FLASH_BYTES, code.stat().st_size))

    varstore = work_dir / "edk2-vars.fd"
    with varstore.open("wb") as handle:
        handle.truncate(FLASH_BYTES)

    overlay = work_dir / "overlay.qcow2"
    if overlay.exists():
        overlay.unlink()
    subprocess.run(
        [
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-F",
            "raw",
            "-b",
            str(Path(image).resolve()),
            str(overlay),
        ],
        check=True,
        capture_output=True,
    )
    return code, varstore, overlay


class SerialConsole:
    """Drive a qemu serial console: read continuously, send input when a prompt appears."""

    def __init__(self, process):
        self._process = process
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self):
        while True:
            chunk = self._process.stdout.read(1)
            if not chunk:
                return
            with self._lock:
                self._buffer.extend(chunk)

    @property
    def text(self):
        with self._lock:
            return _clean(bytes(self._buffer).decode("utf-8", errors="replace"))

    def wait_for(self, needle, timeout, since=0):
        """Block until ``needle`` appears past offset ``since``; return its end offset."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = self.text.find(needle, since)
            if found >= 0:
                return found + len(needle)
            if self._process.poll() is not None:
                return -1
            time.sleep(0.2)
        return -1

    def send(self, keys):
        self._process.stdin.write(keys.encode())
        self._process.stdin.flush()


def _qemu_command(binary, code, varstore, overlay, memory_mib):
    return [
        binary,
        "-machine",
        "virt",
        "-cpu",
        "cortex-a72",
        "-m",
        str(memory_mib),
        "-smp",
        "2",
        "-drive",
        f"if=pflash,format=raw,readonly=on,file={code}",
        "-drive",
        f"if=pflash,format=raw,file={varstore}",
        "-drive",
        f"if=none,file={overlay},format=qcow2,id=hd0",
        "-device",
        "virtio-blk-pci,drive=hd0",
        "-display",
        "none",
        "-serial",
        "stdio",
        "-no-reboot",
    ]


def _drive_grub_modules(console, kernel_version, kernel_cmdline_extra):
    """Take the GRUB command line and boot root_a with the partition modules loaded."""
    if console.wait_for("GNU GRUB", timeout=90) < 0:
        return {"entered_grub_shell": False, "reason": "GRUB menu never appeared"}

    # The menu boots its default entry after a 1s timeout and then parks on a "press any key"
    # notice. Settle on a known screen before typing: Escape leaves any submenu, and the
    # command line is only reachable from the menu itself.
    for _ in range(6):
        console.send("\x1b")
        time.sleep(0.5)
    seen = len(console.text)
    console.send("c")
    if console.wait_for("grub>", timeout=30, since=seen) < 0:
        return {"entered_grub_shell": False, "reason": "GRUB command line never opened"}

    issued = []
    for command in GRUB_MODULE_COMMANDS:
        seen = len(console.text)
        console.send(command + "\n")
        issued.append(command)
        if console.wait_for("grub>", timeout=30, since=seen) < 0:
            return {
                "entered_grub_shell": True,
                "commands_issued": issued,
                "reason": f"GRUB stopped responding after: {command}",
            }

    boot_commands = [
        f"linux /boot/vmlinuz-{kernel_version} root=LABEL=root_a ro quiet{kernel_cmdline_extra}",
        f"initrd /boot/initrd.img-{kernel_version}",
        "boot",
    ]
    for command in boot_commands:
        seen = len(console.text)
        console.send(command + "\n")
        issued.append(command)
        if command != "boot" and console.wait_for("grub>", timeout=30, since=seen) < 0:
            return {
                "entered_grub_shell": True,
                "commands_issued": issued,
                "reason": f"GRUB rejected: {command}",
            }
    return {"entered_grub_shell": True, "commands_issued": issued, "reason": None}


def _analyse(transcript):
    reached = {}
    for stage, patterns in STAGES:
        reached[stage] = any(re.search(pattern, transcript) for pattern in patterns)
    failures = [reason for needle, reason in FAILURES if needle in transcript]
    return reached, failures


def run_boot_test(args, mode):
    binary = _require_qemu()
    firmware = _find_firmware(args.firmware)
    identity = _verify_image(args.image, args.build_record)

    work_dir = Path(args.work_dir) / mode
    code, varstore, overlay = _prepare_disks(args.image, firmware, work_dir)

    command = _qemu_command(binary, code, varstore, overlay, args.memory_mib)
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    console = SerialConsole(process)
    interaction = {"entered_grub_shell": False, "commands_issued": [], "reason": None}
    try:
        if mode == "grub-modules":
            interaction = _drive_grub_modules(
                console, args.kernel_version, args.kernel_cmdline_extra
            )
        # Watch until a login prompt appears or the budget runs out. There is no earlier
        # success signal that is safe to stop on: an image can reach systemd and still fail.
        console.wait_for("login:", timeout=args.timeout)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    elapsed = round(time.monotonic() - started, 1)

    transcript = console.text
    reached, failures = _analyse(transcript)
    booted = reached["login_prompt"] or (reached["userspace_started"] and not failures)

    return {
        "mode": mode,
        "booted_to_userspace": booted,
        "stages_reached": reached,
        "failures": failures,
        "grub_interaction": interaction,
        "elapsed_seconds": elapsed,
        "qemu_command": command,
        "transcript": transcript,
        "image": identity,
    }


def _write_results(args, results):
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    runs = []
    for result in results:
        transcript = result.pop("transcript")
        # Keep repo-relative paths in the committed record; absolute scratch paths belong to
        # whoever ran it, not to the evidence.
        result["qemu_command"] = [
            token.replace(str(ROOT) + "/", "") for token in result["qemu_command"]
        ]
        log_name = f"serial-{result['mode']}.log"
        (output_dir / log_name).write_text(transcript, encoding="utf-8")
        result["serial_log"] = log_name
        runs.append(result)

    record = {
        "schema": SCHEMA,
        "image": Path(args.image).name,
        "image_sha256": runs[0]["image"]["image_sha256"],
        "sha256_matches_build_record": runs[0]["image"]["sha256_verified"],
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "emulated": True,
        "machine": "qemu-system-aarch64 -machine virt -cpu cortex-a72",
        "runs": [{key: value for key, value in run.items() if key != "image"} for run in runs],
    }
    record_path = output_dir / "boot-test.json"
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record_path, record


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--image",
        default=str(ROOT / "dist" / "enable-ai-hub-os-2026.08.09-arm64.img"),
        help="disk image artifact to boot",
    )
    parser.add_argument(
        "--build-record",
        default=str(ROOT / "measurements" / "wp1-os-image-arm64" / "build-record.json"),
        help="build record whose image_sha256 the image must match (pass '' to skip)",
    )
    parser.add_argument("--firmware", default=None, help="AArch64 UEFI code firmware blob")
    parser.add_argument(
        "--mode",
        choices=("as-built", "grub-modules", "both"),
        default="both",
        help="as-built boots the artifact untouched; grub-modules loads part_gpt/ext2 first",
    )
    parser.add_argument("--memory-mib", type=int, default=2048)
    parser.add_argument(
        "--kernel-version",
        default="6.1.0-50-arm64",
        help="kernel in the image's /boot, used by grub-modules mode to name vmlinuz/initrd",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="seconds to wait for a login prompt before giving up",
    )
    parser.add_argument(
        "--kernel-cmdline-extra",
        default="",
        help="appended to the kernel command line in grub-modules mode, e.g. ' console=ttyAMA0'",
    )
    parser.add_argument("--work-dir", default=None, help="scratch directory for overlay/varstore")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args(argv)
    if args.work_dir is None:
        args.work_dir = str(Path(args.output_dir) / "work")
    return args


def main(argv=None):
    args = parse_args(argv)
    modes = ("as-built", "grub-modules") if args.mode == "both" else (args.mode,)
    try:
        results = [run_boot_test(args, mode) for mode in modes]
    except BootTestError as error:
        print(f"boot test failed: {error}", file=sys.stderr)
        return 2

    record_path, record = _write_results(args, results)
    for run in record["runs"]:
        verdict = "booted" if run["booted_to_userspace"] else "did not boot"
        print(f"{run['mode']}: {verdict} ({run['elapsed_seconds']}s)")
        for stage, _ in STAGES:
            mark = "yes" if run["stages_reached"][stage] else "no "
            print(f"    {mark}  {stage}")
        for failure in run["failures"]:
            print(f"    fault: {failure}")
    print(f"\nrecord: {record_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
