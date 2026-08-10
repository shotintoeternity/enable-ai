"""Build the first Enable AI Debian hub OS image artifact.

The real build path is intentionally plain: debootstrap a minimal Debian root, install a
kernel, add the Enable AI boot/state files, create a UEFI disk image with the partition layout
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
# The live slot state record lives on the state partition: the root slot is mounted read-only,
# so the record cannot live there and still be written after a boot. The root carries the
# template a hub starts from, and /var/lib/enable-ai is a symlink onto the state partition so
# the path services use is writable too.
SLOT_STATE_RECORD = "state/enable-ai/slot-state.json"
SLOT_STATE_TEMPLATE = "usr/share/enable-ai/slot-state.json"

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
        "artifacts": artifact_names(version, architecture),
        "required_tools": list(REQUIRED_TOOLS),
        "boot": {
            "firmware": "UEFI",
            "grub_target": "arm64-efi" if architecture == "arm64" else "x86_64-efi",
            "active_root_label": "root_a",
            "environment_block": f"EAIBOOT:/{GRUBENV_NAME}",
            "max_boot_attempts": MAX_BOOT_ATTEMPTS,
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


def _menu_entry(slot, kernel_name, initrd_name):
    label = f"root_{slot}"
    return [
        f"menuentry 'Enable AI Hub OS root {slot.upper()}' --id slot_{slot} {{",
        f"  search --no-floppy --label {label} --set=root",
        # /vmlinuz and /initrd.img are symlinks Debian maintains at the root of the slot, so
        # this entry survives a candidate whose kernel version differs from this build's. The
        # fallback is the kernel this build actually installed, for a slot without the symlinks.
        "  if [ -f /vmlinuz -a -f /initrd.img ]; then",
        f"    linux /vmlinuz root=LABEL={label} ro quiet",
        "    initrd /initrd.img",
        "  else",
        f"    linux /boot/{kernel_name} root=LABEL={label} ro quiet",
        f"    initrd /boot/{initrd_name}",
        "  fi",
        "}",
    ]


def grub_config(kernel_name, initrd_name):
    """The A/B boot flow from docs/OS_IMAGE.md, as a GRUB config."""
    env = f"($envdev)/{GRUBENV_NAME}"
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
        *_menu_entry("a", kernel_name, initrd_name),
        *_menu_entry("b", kernel_name, initrd_name),
        "",
    ]
    return "\n".join(lines)


def _write_os_files(rootfs, version):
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
    _write_text(
        rootfs / "etc/fstab",
        "\n".join(
            [
                "LABEL=root_a / ext4 ro,errors=remount-ro 0 1",
                f"LABEL=EAIBOOT /boot/efi vfat ro,{data_mount_options} 0 2",
                f"LABEL=state /state ext4 rw,{data_mount_options} 0 2",
                f"LABEL=library /library ext4 rw,{data_mount_options} 0 2",
                "",
            ]
        ),
    )
    _write_text(
        rootfs / "etc/systemd/system/enable-ai-firstboot-health.service",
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
    # The health check is installed verbatim from scripts/hub_firstboot_health.py. It promotes
    # the slot the bootloader selected, or marks it bad and reboots into the previous good one,
    # writing both the JSON record and the GRUB environment block.
    health = rootfs / FIRSTBOOT_HEALTH_PATH
    health.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIRSTBOOT_HEALTH_SOURCE, health)
    health.chmod(0o755)
    wants = rootfs / "etc/systemd/system/multi-user.target.wants"
    wants.mkdir(parents=True, exist_ok=True)
    service_link = wants / "enable-ai-firstboot-health.service"
    if not service_link.exists():
        service_link.symlink_to("../enable-ai-firstboot-health.service")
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
    _write_text(grub_cfg, grub_config(kernel_name, initrd_name))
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


def build_image(args):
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
                "linux-image-arm64" if args.architecture == "arm64" else "linux-image-amd64",
                # The first-boot health check is Python, so the image needs an interpreter with
                # a standard library. `python3-minimal` is not enough: it ships no `json`, which
                # the slot state record is written in.
                "python3",
                "systemd-sysv",
            ],
            log,
        )
        _write_os_files(rootfs, args.version)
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
