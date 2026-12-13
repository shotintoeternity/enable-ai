"""Build the first Village Well Debian hub OS image artifact.

The real build path is intentionally plain: debootstrap a minimal Debian root, install a
kernel, add the Village Well boot/state files, create a UEFI disk image with the partition layout
from docs/OS_IMAGE.md, and publish hashes plus a build record. It expects to run as root on a
Linux builder or inside a privileged/containerized Linux build environment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


SCHEMA = "enable-ai/os-image-build/1"
PLAN_SCHEMA = "enable-ai/os-image-build-plan/1"
STATE_SCHEMA = "enable-ai/os-slot-state/1"

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEBIAN_RELEASE = "bookworm"
DEFAULT_DEBIAN_MIRROR = "https://deb.debian.org/debian"

# The userspace half of the A/B design, installed verbatim. It is a real file in scripts/ rather
# than a string generated here so that the test suite can run it, and so `make lint` compiles it.
FIRSTBOOT_HEALTH_SOURCE = ROOT / "scripts/hub_firstboot_health.py"
FIRSTBOOT_HEALTH_PATH = "usr/local/sbin/enable-ai-firstboot-health"
GROW_LIBRARY_SOURCE = ROOT / "scripts/hub_grow_library.py"
GROW_LIBRARY_PATH = "usr/local/sbin/enable-ai-grow-library"
# The update service and the bundle validator it shares with the workstation path. The validator
# goes in a library directory rather than sbin because it is imported, not run by an operator.
UPDATE_SERVICE_SOURCE = ROOT / "scripts/hub_update_service.py"
UPDATE_SERVICE_PATH = "usr/local/sbin/enable-ai-update"
UPDATE_VALIDATOR_SOURCE = ROOT / "scripts/validate_update_bundle.py"
UPDATE_VALIDATOR_PATH = "usr/local/lib/enable-ai/validate_update_bundle.py"
# The key an update has to be signed with before this hub will install it. One key, installed at
# build time. Rotation and multiple trusted keys are deliberately not designed yet.
UPDATE_PUBLIC_KEY_PATH = "etc/enable-ai/update-signing.pub"
# The live slot state record lives on the state partition: the root slot is mounted read-only,
# so the record cannot live there and still be written after a boot. The root carries the
# template a hub starts from, and /var/lib/enable-ai is a symlink onto the state partition so
# the path services use is writable too.
SLOT_STATE_RECORD = "state/enable-ai/slot-state.json"
SLOT_STATE_TEMPLATE = "usr/share/enable-ai/slot-state.json"

#: **The image is a flash artifact and these numbers are not a hub's disk.** Settled 24 August
#: 2026 and written up in `docs/OS_IMAGE.md`; the short version is that `docs/HARDWARE.md` has
#: always said a Hub A carries 1-2 TB of NVMe and "the content library, not the model, sets
#: this", while this list gave `/library` 512 MiB and nothing joined the two facts.
#:
#: The root slots stay small on purpose: an update bundle carries a whole root slot and the
#: update service already spends 94 seconds hashing 1.5 GiB of one, so an image sized for a
#: library would make every kernel change verify tens of gigabytes. `/library` is the last
#: partition and is a **seed** -- `enable-ai-grow-library` extends it to fill whatever disk the
#: image was written to, on the first boot, before it is mounted.
#:
#: What 512 MiB cannot hold, all measured and none of it optional:
#:
#:   Qwen3-1.7B-Q8_0        1,834,426,016 B   3.4x this partition
#:   Qwen3-4B-Q4_K_M        2,497,280,256 B   4.7x
#:   Qwen3-8B-Q4_K_M        5,027,783,488 B   9.4x
#:   Piper en_US-ljspeech      63,531,379 B
#:
#: The smallest useful hub is a model plus a voice, and the smallest model is 3.4x the space
#: there is for it. 512 MiB was never too small for the archive; it was too small for a hub
#: that answers one question.
PARTITIONS = [
    {"name": "boot", "label": "EAIBOOT", "filesystem": "vfat", "start_mib": 1, "size_mib": 128},
    {
        "name": "root_a",
        "label": "root_a",
        "filesystem": "ext4",
        "start_mib": 129,
        "size_mib": 1536,
    },
    {
        "name": "root_b",
        "label": "root_b",
        "filesystem": "ext4",
        "start_mib": 1665,
        "size_mib": 1536,
    },
    {"name": "state", "label": "state", "filesystem": "ext4", "start_mib": 3201, "size_mib": 256},
    {
        "name": "library",
        "label": "library",
        "filesystem": "ext4",
        "start_mib": 3457,
        "size_mib": 512,
    },
]
IMAGE_SIZE_MIB = 4096

# The GRUB environment block is a fixed 1024-byte file: a header line, one key=value line per
# entry, and `#` padding. GRUB rewrites it in place, which is why the size is fixed and why the
# build writes it directly instead of depending on grub-editenv being installed on the builder.
GRUBENV_NAME = "grubenv"
GRUBENV_HEADER = "# GRUB Environment Block\n"
GRUBENV_SIZE = 1024
# GRUB script has no arithmetic, so the attempt decrement is a comparison ladder and needs a
# known ceiling. The installer stages 2. A counter above the ceiling drops straight to 0, so it
# buys the candidate one more boot rather than an unbounded number of them.
MAX_BOOT_ATTEMPTS = 3

# The local maintenance console. tty1 comes first so a hub with a keyboard and a display still
# sees kernel messages; the serial device comes last so it owns /dev/console, which is what
# systemd-getty-generator turns into a serial-getty and what a headless hub -- or the qemu boot
# test -- has to log in through.
SERIAL_CONSOLES = {"arm64": "ttyAMA0", "amd64": "ttyS0", "x86_64": "ttyS0"}
SERIAL_CONSOLE_BAUD = 115200
VT_GETTY_UNIT = "getty@tty1.service"
GETTY_TEMPLATE_PATH = "/lib/systemd/system/getty@.service"
FIRSTBOOT_HEALTH_UNIT = "enable-ai-firstboot-health.service"
GROW_LIBRARY_UNIT = "enable-ai-grow-library.service"
# Both getty templates, because both produce a login prompt on a hub: getty@ for the screen
# (autovt@ is a symlink to it, so it is covered too) and serial-getty@ for whatever device
# systemd-getty-generator finds on the kernel command line. Drop-ins on a template apply to
# every instance of it, including the instances a generator invents at boot, so neither name
# needs a device in it -- which keeps this board-agnostic, the same as the console arguments.
GETTY_TEMPLATES = ("getty@.service", "serial-getty@.service")
GETTY_ORDERING_DROPIN = "10-after-enable-ai-firstboot-health.conf"
SHADOW_PATH = "etc/shadow"
# The two hash schemes Debian bookworm's libcrypt accepts and the two documented commands
# produce: sha512crypt from `openssl passwd -6`, yescrypt from `mkpasswd -m yescrypt`. Anything
# else is refused rather than written, because a hash /etc/shadow cannot verify is a console
# that looks configured and accepts no password -- the defect this whole section exists to fix.
ROOT_PASSWORD_HASH_PREFIXES = ("$6$", "$y$")

REQUIRED_TOOLS = (
    "debootstrap",
    "grub-mkstandalone",
    "mkfs.ext4",
    "mkfs.vfat",
    "mcopy",
    "mmd",
    "parted",
    "truncate",
    "dd",
)


class BuildError(RuntimeError):
    """The OS image artifact could not be built."""


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _run(command, log, *, cwd=None, env=None):
    printable = " ".join(str(part) for part in command)
    log.write(f"$ {printable}\n")
    log.flush()
    result = subprocess.run(
        [str(part) for part in command],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    log.write(result.stdout)
    if result.stdout and not result.stdout.endswith("\n"):
        log.write("\n")
    log.write(f"[exit {result.returncode}]\n\n")
    log.flush()
    if result.returncode != 0:
        raise BuildError(f"command failed: {printable}")


def artifact_names(version, architecture):
    stem = f"enable-ai-hub-os-{version}-{architecture}"
    return {
        "image": f"{stem}.img",
        "image_sha256": f"{stem}.img.sha256",
        "build_record": f"{stem}.build.json",
        "command_log": f"{stem}.build.log",
    }


def console_arguments(architecture):
    """The kernel command line arguments that make the maintenance console reachable."""
    device = SERIAL_CONSOLES.get(architecture)
    if device is None:
        raise BuildError(f"no serial console device is known for architecture: {architecture}")
    return f"console=tty1 console={device},{SERIAL_CONSOLE_BAUD}"


# The root filesystem's mount options travel on the kernel command line rather than in
# /etc/fstab. An fstab entry for `/` has to name a device, and the only name available is the
# slot's label -- which makes the root artifact deployable to exactly one slot. See
# docs/OS_IMAGE.md, "One root artifact, either slot".
ROOT_MOUNT_OPTIONS = "errors=remount-ro"


def build_plan(version, architecture, release=DEFAULT_DEBIAN_RELEASE, mirror=DEFAULT_DEBIAN_MIRROR):
    return {
        "schema": PLAN_SCHEMA,
        "version": version,
        "architecture": architecture,
        "debian_release": release,
        "debian_mirror": mirror,
        "image_size_mib": IMAGE_SIZE_MIB,
        "partition_table": "gpt",
        "partitions": PARTITIONS,
        # Recorded in the build plan because the partition sizes above are meaningless without
        # it: they describe the artifact, and this describes what the artifact becomes.
        "library_growth": {
            "unit": GROW_LIBRARY_UNIT,
            "program": "/" + GROW_LIBRARY_PATH,
            "grows": "library",
            "when": "the library partition is last on the disk and ends more than 64 MiB short of it",
            "on_failure": "the hub boots on the library it has; this is not a rollback trigger",
        },
        "artifacts": artifact_names(version, architecture),
        "required_tools": list(REQUIRED_TOOLS),
        "boot": {
            "firmware": "UEFI",
            "grub_target": "arm64-efi" if architecture == "arm64" else "x86_64-efi",
            "active_root_label": "root_a",
            "environment_block": f"EAIBOOT:/{GRUBENV_NAME}",
            "max_boot_attempts": MAX_BOOT_ATTEMPTS,
        },
        "console": {
            "kernel_arguments": console_arguments(architecture),
            "serial_device": SERIAL_CONSOLES.get(architecture),
            "serial_baud": SERIAL_CONSOLE_BAUD,
            "virtual_terminal_getty": VT_GETTY_UNIT,
            # Every login prompt waits for the slot verdict. See _write_os_files.
            "getty_ordered_after": FIRSTBOOT_HEALTH_UNIT,
            # The build has to be given one; it is never defaulted. See _install_root_password.
            "root_login": "root-password-hash-required",
        },
    }


def _require_tools(tools):
    missing = [tool for tool in tools if shutil.which(tool) is None]
    if missing:
        raise BuildError("missing required build tools: " + ", ".join(missing))


def _require_linux_root():
    if platform.system() != "Linux":
        raise BuildError("the real image build must run on Linux")
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        raise BuildError("the real image build must run as root")


def _grub_target(architecture):
    if architecture == "arm64":
        return "arm64-efi"
    if architecture in {"amd64", "x86_64"}:
        return "x86_64-efi"
    raise BuildError(f"unsupported architecture for UEFI GRUB build: {architecture}")


def _debootstrap_arch(architecture):
    return "amd64" if architecture == "x86_64" else architecture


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


def grub_environment(slot_state):
    """Project the slot state record onto the keys the bootloader reads and writes.

    The JSON record is the audit trail; this is the bootloader's working copy. `good` is not
    projected because GRUB never needs it: the active slot is good by construction, and a
    candidate is selected by ``boot_candidate`` plus a live attempt counter, not by ``good``.
    """
    candidate = slot_state["boot_candidate"]
    attempts = slot_state["attempts_remaining"]
    return {
        "active_slot": slot_state["active"],
        "boot_candidate": "" if candidate is None else candidate,
        "attempts_a": str(attempts["a"]),
        "attempts_b": str(attempts["b"]),
    }


def grub_environment_block(environment):
    """Render the fixed-size GRUB environment block GRUB rewrites in place."""
    block = GRUBENV_HEADER + "".join(f"{key}={value}\n" for key, value in environment.items())
    if len(block) > GRUBENV_SIZE:
        raise BuildError("grub environment does not fit in a 1024-byte environment block")
    return (block + "#" * (GRUBENV_SIZE - len(block))).encode("ascii")


def _decrement_ladder(variable, indent):
    """GRUB script has no arithmetic, so decrementing a small counter is a comparison ladder."""
    lines = []
    for value in range(MAX_BOOT_ATTEMPTS, 1, -1):
        keyword = "if" if value == MAX_BOOT_ATTEMPTS else "elif"
        lines.append(f'{indent}{keyword} [ "${variable}" = "{value}" ]; then')
        lines.append(f"{indent}  set {variable}={value - 1}")
    lines.append(f"{indent}else")
    lines.append(f"{indent}  set {variable}=0")
    lines.append(f"{indent}fi")
    return lines


def _candidate_branch(slot, keyword):
    """The bootloader half of the boot flow for one candidate slot."""
    env = f"($envdev)/{GRUBENV_NAME}"
    return [
        f'{keyword} [ "$boot_candidate" = "{slot}" ]; then',
        f'  if [ "$attempts_{slot}" = "0" ]; then',
        "    # Every attempt was spent without userspace marking the slot good. Clear the",
        "    # candidate and fall through to the active slot: this is the boot-failure rollback.",
        "    set boot_candidate=",
        f"    save_env --file {env} boot_candidate",
        "  else",
        "    # Charge the attempt before the kernel starts, so a hub that hangs after this",
        "    # point has still spent it. Save immediately: a crash must not refund it.",
        *_decrement_ladder(f"attempts_{slot}", "    "),
        f"    save_env --file {env} attempts_{slot}",
        f"    set selected={slot}",
        "  fi",
    ]


def _menu_entry(slot, kernel_name, initrd_name, console):
    label = f"root_{slot}"
    return [
        f"menuentry 'Enable AI Hub OS root {slot.upper()}' --id slot_{slot} {{",
        f"  search --no-floppy --label {label} --set=root",
        # /vmlinuz and /initrd.img are symlinks Debian maintains at the root of the slot, so
        # this entry survives a candidate whose kernel version differs from this build's. The
        # fallback is the kernel this build actually installed, for a slot without the symlinks.
        "  if [ -f /vmlinuz -a -f /initrd.img ]; then",
        f"    linux /vmlinuz root=LABEL={label} ro rootflags={ROOT_MOUNT_OPTIONS} quiet {console}",
        "    initrd /initrd.img",
        "  else",
        f"    linux /boot/{kernel_name} root=LABEL={label} ro "
        f"rootflags={ROOT_MOUNT_OPTIONS} quiet {console}",
        f"    initrd /boot/{initrd_name}",
        "  fi",
        "}",
    ]


def grub_config(kernel_name, initrd_name, architecture):
    """The A/B boot flow from docs/OS_IMAGE.md, as a GRUB config."""
    env = f"($envdev)/{GRUBENV_NAME}"
    console = console_arguments(architecture)
    lines = [
        "# Generated by scripts/build_os_image_artifact.py. Do not edit on the hub: the",
        "# bootloader's mutable state lives in the environment block, not in this file.",
        "",
        # grub-mkstandalone embeds these modules but does not activate them, so a config that
        # only calls `search` fails with "no such device" before it can read a partition table
        # or an ext4 slot. Load them explicitly first.
        "insmod part_gpt",
        "insmod fat",
        "insmod ext2",
        "insmod search_label",
        "insmod loadenv",
        "insmod linux",
        "",
        "# grub-mkstandalone embeds this config in a memdisk, so $prefix is not a real",
        "# filesystem and cannot hold state GRUB has to write back. The environment block",
        "# lives on the ESP instead, which is why it is found by label rather than by prefix.",
        "search --no-floppy --label EAIBOOT --set=envdev",
        "set active_slot=a",
        "set boot_candidate=",
        "set attempts_a=0",
        "set attempts_b=0",
        'if [ -n "$envdev" ]; then',
        f"  load_env --file {env} active_slot boot_candidate attempts_a attempts_b",
        "fi",
        "",
        "# Select the candidate when one is staged and still has attempts, otherwise the",
        "# active slot. A slot that is neither is never selected.",
        'set selected="$active_slot"',
        *_candidate_branch("a", "if"),
        *_candidate_branch("b", "elif"),
        "fi",
        "",
        'set default="slot_$selected"',
        "set timeout=1",
        "",
        *_menu_entry("a", kernel_name, initrd_name, console),
        *_menu_entry("b", kernel_name, initrd_name, console),
        "",
    ]
    return "\n".join(lines)


def validate_root_password_hash(password_hash):
    """Refuse anything /etc/shadow would accept and then never match.

    A plaintext password pasted here is the dangerous case: it is a legal shadow field, so the
    build succeeds and the image looks configured, and the console rejects every password the
    operator types. That is the same unreachable console this credential exists to prevent, only
    harder to diagnose, so it is refused at the build rather than discovered at a hub.
    """
    if not password_hash.startswith(ROOT_PASSWORD_HASH_PREFIXES):
        raise BuildError(
            "the root password must be a crypt(3) hash starting with "
            + " or ".join(ROOT_PASSWORD_HASH_PREFIXES)
            + " (openssl passwd -6, or mkpasswd -m yescrypt), not a plaintext password"
        )
    if ":" in password_hash or any(character.isspace() for character in password_hash):
        raise BuildError("the root password hash contains a character /etc/shadow cannot hold")
    return password_hash


def set_root_password(shadow_text, password_hash):
    """Return ``/etc/shadow`` with root's password field replaced by ``password_hash``.

    debootstrap leaves ``root:*:``, which no password matches, so ``sulogin`` refuses the
    operator at an emergency prompt and ``login`` refuses them at a getty. This is a plain field
    substitution rather than a ``chroot ... usermod`` for the same reason the environment block
    is written as bytes rather than through ``grub-editenv``: it is the part that has to be
    right, and this way the test suite checks it on a machine with no Debian on it.
    """
    validate_root_password_hash(password_hash)
    lines = shadow_text.splitlines()
    rewritten = []
    found = False
    for line in lines:
        fields = line.split(":")
        if fields[0] == "root" and len(fields) >= 2:
            fields[1] = password_hash
            line = ":".join(fields)
            found = True
        rewritten.append(line)
    if not found:
        raise BuildError("the Debian rootfs has no root entry in /etc/shadow")
    return "\n".join(rewritten) + "\n"


def _install_root_password(rootfs, password_hash):
    """Make the maintenance console reachable by giving root a password."""
    shadow = rootfs / SHADOW_PATH
    if not shadow.is_file():
        raise BuildError(f"the Debian rootfs has no {SHADOW_PATH}")
    shadow.write_text(
        set_root_password(shadow.read_text(encoding="utf-8"), password_hash), encoding="utf-8"
    )
    shadow.chmod(0o640)


def _write_os_files(rootfs, version, update_public_key=None):
    # Mount points must exist in the immutable root: it is mounted read-only, so a missing
    # directory is not something the running system can create. Every fstab entry below needs
    # its target here, /boot/efi included.
    (rootfs / "state").mkdir(parents=True, exist_ok=True)
    (rootfs / "library").mkdir(parents=True, exist_ok=True)
    (rootfs / "boot/efi").mkdir(parents=True, exist_ok=True)
    _write_text(rootfs / "etc/hostname", "enable-ai-hub\n")
    _write_text(rootfs / "etc/enable-ai/os-version", version + "\n")
    # `nofail` keeps a data mount failure out of local-fs.target. A required mount that fails
    # stops the boot at an emergency shell, which is the one outcome the A/B design exists to
    # prevent: no rollback trigger can observe it. `nofail` alone would also drop the ordering
    # against local-fs.target, so the health check could run before the mount was attempted;
    # x-systemd.before puts that ordering back without making the mount required.
    data_mount_options = "nofail,x-systemd.before=local-fs.target"
    # No entry for `/`. An fstab line has to name a device, and the only name this image could
    # give the root slot is its label -- which would make one built artifact bootable in one
    # slot and wrong in the other, because an update writes the same bytes into whichever slot
    # is inactive. The kernel command line already names the slot the bootloader chose, and
    # carries the mount options too; systemd takes `/` from the mount table it inherits.
    _write_text(
        rootfs / "etc/fstab",
        "\n".join(
            [
                f"LABEL=EAIBOOT /boot/efi vfat ro,{data_mount_options} 0 2",
                f"LABEL=state /state ext4 rw,{data_mount_options} 0 2",
                f"LABEL=library /library ext4 rw,{data_mount_options} 0 2",
                "",
            ]
        ),
    )
    _write_text(
        rootfs / "etc/systemd/system" / FIRSTBOOT_HEALTH_UNIT,
        "\n".join(
            [
                "[Unit]",
                "Description=Enable AI first boot health mark",
                "DefaultDependencies=no",
                "After=local-fs.target",
                "Before=multi-user.target",
                "",
                "[Service]",
                "Type=oneshot",
                "ExecStart=/usr/local/sbin/enable-ai-firstboot-health",
                "",
                "[Install]",
                "WantedBy=multi-user.target",
                "",
            ]
        ),
    )
    # **`/library` is grown to the disk, not sized in the image.** The image is 4 GiB because
    # that is what gets written to media and carried in an update bundle; `docs/HARDWARE.md`
    # says a Hub A carries 1-2 TB of NVMe, and until this unit existed nothing joined those two
    # facts, so a hub flashed onto a terabyte had a 512 MiB library and no way to reach the
    # rest. It runs before `library.mount` because resizing a mounted ext4 is a different and
    # slower operation, and before the health check because the health check asks whether
    # `/library` is mounted.
    _write_text(
        rootfs / "etc/systemd/system" / GROW_LIBRARY_UNIT,
        "\n".join(
            [
                "[Unit]",
                "Description=Enable AI grow the library partition to fill its disk",
                "DefaultDependencies=no",
                "After=systemd-udev-settle.service",
                "Before=library.mount local-fs.target",
                # The library partition is what is being resized, so this must not be ordered
                # after something that mounts it. `ConditionPathExists` on the device is not
                # used: the program finds its own partition by label and says so in its record
                # when it cannot, which is a better answer than a unit that silently did not run.
                "",
                "[Service]",
                "Type=oneshot",
                "RemainAfterExit=yes",
                "ExecStart=/usr/local/sbin/enable-ai-grow-library",
                # Growing is best-effort by design. A hub that could not grow boots on the
                # library it has; the other slot is on the same disk with the same geometry, so
                # rollback cannot fix geometry and a failed unit here would only make a working
                # hub look broken.
                "SuccessExitStatus=0 1",
                "",
                "[Install]",
                "WantedBy=local-fs.target",
                "",
            ]
        ),
    )
    grow = rootfs / GROW_LIBRARY_PATH
    grow.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(GROW_LIBRARY_SOURCE, grow)
    grow.chmod(0o755)

    # The health check is installed verbatim from scripts/hub_firstboot_health.py. It promotes
    # the slot the bootloader selected, or marks it bad and reboots into the previous good one,
    # writing both the JSON record and the GRUB environment block.
    health = rootfs / FIRSTBOOT_HEALTH_PATH
    health.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIRSTBOOT_HEALTH_SOURCE, health)
    health.chmod(0o755)
    # The update service, and the bundle validator it imports. Both verbatim from scripts/ for
    # the same reason the health check is: what runs on the hub is what the test suite covers,
    # rather than a copy that drifted.
    updater = rootfs / UPDATE_SERVICE_PATH
    updater.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(UPDATE_SERVICE_SOURCE, updater)
    updater.chmod(0o755)
    validator = rootfs / UPDATE_VALIDATOR_PATH
    validator.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(UPDATE_VALIDATOR_SOURCE, validator)
    validator.chmod(0o644)
    # The trusted signing key. A hub with no key installed would have an update service that can
    # check nothing, so the build refuses to produce one -- the same reasoning as the console
    # credential, one step further along.
    if update_public_key is None:
        raise BuildError(
            "no update signing key was given: an image whose update service trusts no key can "
            "verify no bundle, and installing unverified bundles is worse than not installing"
        )
    _write_text(rootfs / UPDATE_PUBLIC_KEY_PATH, update_public_key)
    wants = rootfs / "etc/systemd/system/multi-user.target.wants"
    wants.mkdir(parents=True, exist_ok=True)
    service_link = wants / FIRSTBOOT_HEALTH_UNIT
    if not service_link.exists():
        service_link.symlink_to("../" + FIRSTBOOT_HEALTH_UNIT)
    # The growth unit is wanted by local-fs.target rather than multi-user.target, because it has
    # to run before the mount rather than after everything is up.
    local_fs_wants = rootfs / "etc/systemd/system/local-fs.target.wants"
    local_fs_wants.mkdir(parents=True, exist_ok=True)
    grow_link = local_fs_wants / GROW_LIBRARY_UNIT
    if not grow_link.is_symlink():
        grow_link.symlink_to("../" + GROW_LIBRARY_UNIT)
    # The keyboard/display half of the maintenance console. Debian's getty.target.wants ships
    # only getty-static.service, which starts tty2-tty6 and skips tty1, and the preset that
    # would enable getty@tty1 does not run inside a debootstrap chroot. Write the symlink
    # `systemctl enable getty@tty1.service` writes, so a hub with a screen has a login on the
    # console it boots on. The serial half needs no symlink here: console= on the kernel command
    # line is what systemd-getty-generator reads, and naming a device that a board does not have
    # would only add a failed unit.
    getty_wants = rootfs / "etc/systemd/system/getty.target.wants"
    getty_wants.mkdir(parents=True, exist_ok=True)
    getty_link = getty_wants / VT_GETTY_UNIT
    # is_symlink rather than exists: the template it points at is absolute and belongs to the
    # image, so on the build host the link is dangling and exists() would answer False forever.
    if not getty_link.is_symlink():
        getty_link.symlink_to(GETTY_TEMPLATE_PATH)
    # No login prompt before the slot has a verdict. `Before=multi-user.target` on the health
    # check orders it before the target is *reached*, not before the units that target wants,
    # and the getty is one of them -- so without this an operator can log in and start work on
    # a slot still being decided, and two writers can meet in /state. The ordering goes on the
    # getty side because the same trap is waiting on the other one: `Before=getty.target` would
    # order the check before the target and not before the gettys wanted by it.
    #
    # After= and not Requires=: a health check that fails must still leave a console to find
    # out why. A health check that hangs holds the prompt for the oneshot's start timeout and
    # then the getty starts anyway, which is the right way round -- a delayed console beats a
    # console that lies about which slot it is on.
    for template in GETTY_TEMPLATES:
        _write_text(
            rootfs / "etc/systemd/system" / (template + ".d") / GETTY_ORDERING_DROPIN,
            "\n".join(["[Unit]", f"After={FIRSTBOOT_HEALTH_UNIT}", ""]),
        )
    # The template is what a hub with an empty state partition starts from. It is read-only, like
    # the rest of the root slot; the record the health check writes is on the state partition.
    _write_text(
        rootfs / SLOT_STATE_TEMPLATE,
        json.dumps(initial_slot_state(), indent=2, sort_keys=True) + "\n",
    )
    # Services write to /var/lib/enable-ai, which cannot be a directory in a read-only root. The
    # symlink puts it on the state partition, where the slot state record already lives, so an OS
    # rollback does not take local service data with it.
    service_state = rootfs / "var/lib/enable-ai"
    service_state.parent.mkdir(parents=True, exist_ok=True)
    if not service_state.is_symlink():
        service_state.symlink_to("/state/enable-ai")


def _kernel_paths(rootfs):
    boot = rootfs / "boot"
    kernels = sorted(boot.glob("vmlinuz-*"))
    initrds = sorted(boot.glob("initrd.img-*"))
    if not kernels or not initrds:
        raise BuildError("Debian rootfs has no kernel/initramfs in /boot")
    return kernels[-1].name, initrds[-1].name


def _build_grub_efi(work_dir, architecture, kernel_name, initrd_name, log):
    grub_cfg = work_dir / "grub.cfg"
    _write_text(grub_cfg, grub_config(kernel_name, initrd_name, architecture))
    (work_dir / GRUBENV_NAME).write_bytes(
        grub_environment_block(grub_environment(initial_slot_state()))
    )
    efi = work_dir / "BOOTAA64.EFI" if architecture == "arm64" else work_dir / "BOOTX64.EFI"
    _run(
        [
            "grub-mkstandalone",
            "-O",
            _grub_target(architecture),
            "-o",
            efi,
            f"boot/grub/grub.cfg={grub_cfg}",
        ],
        log,
    )
    return efi


def _make_filesystems(work_dir, rootfs, architecture, log):
    images = {}
    esp = work_dir / "boot.vfat"
    efi = work_dir / "BOOTAA64.EFI" if architecture == "arm64" else work_dir / "BOOTX64.EFI"
    _run(
        ["mkfs.vfat", "-F", "32", "-n", "EAIBOOT", "-C", esp, str(PARTITIONS[0]["size_mib"] * 1024)],
        log,
    )
    _run(["mmd", "-i", esp, "::/EFI"], log)
    _run(["mmd", "-i", esp, "::/EFI/BOOT"], log)
    _run(["mcopy", "-i", esp, efi, "::/EFI/BOOT/" + efi.name], log)
    # The environment block sits at the ESP root, where the config finds it by label. GRUB
    # rewrites it in place, so it is copied whole and never grown.
    _run(["mcopy", "-i", esp, work_dir / GRUBENV_NAME, "::/" + GRUBENV_NAME], log)
    images["boot"] = esp

    for partition in PARTITIONS[1:]:
        path = work_dir / f"{partition['name']}.ext4"
        if partition["name"] == "root_a":
            _run(
                [
                    "mkfs.ext4",
                    "-q",
                    "-d",
                    rootfs,
                    "-L",
                    partition["label"],
                    path,
                    f"{partition['size_mib']}M",
                ],
                log,
            )
        else:
            _run(
                [
                    "mkfs.ext4",
                    "-q",
                    "-L",
                    partition["label"],
                    path,
                    f"{partition['size_mib']}M",
                ],
                log,
            )
        images[partition["name"]] = path
    return images


def _assemble_disk(image, filesystem_images, log):
    _run(["truncate", "-s", f"{IMAGE_SIZE_MIB}M", image], log)
    _run(["parted", "-s", image, "mklabel", "gpt"], log)
    for index, partition in enumerate(PARTITIONS, start=1):
        start = f"{partition['start_mib']}MiB"
        end = f"{partition['start_mib'] + partition['size_mib']}MiB"
        fs_type = "fat32" if partition["filesystem"] == "vfat" else "ext4"
        _run(["parted", "-s", image, "mkpart", partition["name"], fs_type, start, end], log)
        if partition["name"] == "boot":
            _run(["parted", "-s", image, "set", str(index), "esp", "on"], log)

    for partition in PARTITIONS:
        _run(
            [
                "dd",
                f"if={filesystem_images[partition['name']]}",
                f"of={image}",
                "bs=1M",
                f"seek={partition['start_mib']}",
                "conv=notrunc",
            ],
            log,
        )


def update_public_key(args):
    """The update signing key this build was given. Public material, so the literal form is fine."""
    if not args.update_public_key_file:
        raise BuildError(
            "--update-public-key-file is required: an image whose update service trusts no key "
            "can verify no bundle"
        )
    value = Path(args.update_public_key_file).read_text(encoding="utf-8")
    if "BEGIN PUBLIC KEY" not in value:
        raise BuildError(
            "the update signing key is not a PEM public key. openssl dgst -verify needs the "
            "public half, not a certificate and not the private key"
        )
    return value


def root_password_hash(args):
    """The console credential this build was given, from the file form or the literal form."""
    if args.root_password_hash_file:
        value = Path(args.root_password_hash_file).read_text(encoding="utf-8").strip()
    elif args.root_password_hash:
        value = args.root_password_hash.strip()
    else:
        raise BuildError(
            "--root-password-hash-file or --root-password-hash is required: an image whose root "
            "account is locked cannot be logged into at an emergency prompt or a getty, which "
            "makes every degraded boot unrecoverable"
        )
    if not value:
        raise BuildError("the root password hash is empty")
    return validate_root_password_hash(value)


def build_image(args):
    # The console credential is checked first, before the builder itself. It is the only
    # precondition that depends on nothing but the arguments, so checking it here means an
    # invocation that would produce an unreachable console is told so wherever it was typed --
    # not after twenty minutes of debootstrap, and not behind a Linux-only complaint.
    password_hash = root_password_hash(args)
    signing_key = update_public_key(args)
    _require_linux_root()
    _require_tools(REQUIRED_TOOLS)

    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    names = artifact_names(args.version, args.architecture)
    image = output_dir / names["image"]
    record_path = output_dir / names["build_record"]
    log_path = output_dir / names["command_log"]

    with log_path.open("w", encoding="utf-8") as log:
        rootfs = work_dir / "rootfs"
        if not rootfs.exists():
            _run(
                [
                    "debootstrap",
                    "--variant=minbase",
                    "--arch",
                    _debootstrap_arch(args.architecture),
                    args.debian_release,
                    rootfs,
                    args.debian_mirror,
                ],
                log,
            )
        _run(["chroot", rootfs, "apt-get", "update"], log)
        _run(
            [
                "chroot",
                rootfs,
                "apt-get",
                "install",
                "-y",
                "--no-install-recommends",
                "ca-certificates",
                "initramfs-tools",
                # The update service verifies detached signatures by asking openssl, which
                # debootstrap --variant=minbase does not install: it is priority important,
                # not required.
                "openssl",
                "linux-image-arm64" if args.architecture == "arm64" else "linux-image-amd64",
                # The first-boot health check is Python, so the image needs an interpreter with
                # a standard library. `python3-minimal` is not enough: it ships no `json`, which
                # the slot state record is written in.
                "python3",
                "systemd-sysv",
            ],
            log,
        )
        _write_os_files(rootfs, args.version, signing_key)
        _install_root_password(rootfs, password_hash)
        kernel_name, initrd_name = _kernel_paths(rootfs)
        _build_grub_efi(work_dir, args.architecture, kernel_name, initrd_name, log)
        filesystem_images = _make_filesystems(work_dir, rootfs, args.architecture, log)
        _assemble_disk(image, filesystem_images, log)

    digest = _sha256(image)
    sha_path = output_dir / names["image_sha256"]
    sha_path.write_text(f"{digest}  {image.name}\n", encoding="utf-8")

    record = build_plan(args.version, args.architecture, args.debian_release, args.debian_mirror)
    record["schema"] = SCHEMA
    record["built_on"] = {
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }
    record["image_sha256"] = digest
    # What the console records is that a credential was set and which scheme hashed it. The hash
    # itself stays out: a build record is committed to git, and a stolen hash is offline-guessable.
    record["console"]["root_login"] = "root-password-set"
    record["console"]["root_password_hash_scheme"] = password_hash[: password_hash.index("$", 1) + 1]
    record["command_log"] = names["command_log"]
    record["status"] = "built-not-boot-tested"
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="image version, for example 2026.08.09")
    parser.add_argument(
        "--architecture",
        choices=("arm64", "amd64", "x86_64"),
        required=True,
        help="target Debian architecture",
    )
    parser.add_argument(
        "--root-password-hash-file",
        help="file holding the crypt(3) hash for the root maintenance console (preferred: "
        "keeps the hash out of the shell history and out of ps)",
    )
    parser.add_argument(
        "--root-password-hash",
        help="crypt(3) hash for the root maintenance console, from openssl passwd -6 or "
        "mkpasswd -m yescrypt",
    )
    parser.add_argument(
        "--update-public-key-file",
        help="PEM public key an update bundle must be signed with before this hub installs it. "
        "Required: an image with no trusted key can verify nothing, and an update service that "
        "installs unverified bundles is worse than no update service",
    )
    parser.add_argument("--debian-release", default=DEFAULT_DEBIAN_RELEASE)
    parser.add_argument("--debian-mirror", default=DEFAULT_DEBIAN_MIRROR)
    parser.add_argument("--output-dir", default="dist")
    parser.add_argument("--work-dir", default=".build/os-image")
    parser.add_argument("--plan-only", action="store_true", help="print the build plan as JSON")
    args = parser.parse_args(argv)

    if args.plan_only:
        json.dump(
            build_plan(args.version, args.architecture, args.debian_release, args.debian_mirror),
            sys.stdout,
            indent=2,
            sort_keys=True,
        )
        sys.stdout.write("\n")
        return 0

    try:
        record = build_image(args)
    except (BuildError, OSError) as exc:
        print(f"os image build failed: {exc}", file=sys.stderr)
        return 1

    print(
        "built OS image artifact: {image} sha256={sha256}".format(
            image=record["artifacts"]["image"],
            sha256=record["image_sha256"],
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
