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
    _write_text(
        rootfs / "usr/local/sbin/enable-ai-firstboot-health",
        "\n".join(
            [
                "#!/bin/sh",
                "set -eu",
                "# The data mounts are nofail, so a mount failure arrives here instead of",
                "# stopping the boot. That makes this check the only thing that notices: the",
                "# mount points exist in the read-only root whether or not anything mounted",
                "# on them, so `test -d` would pass on an unmounted hub.",
                "test -r /etc/enable-ai/os-version",
                "mountpoint -q /boot/efi",
                "mountpoint -q /state",
                "mountpoint -q /library",
                "mkdir -p /state/enable-ai",
                "printf '%s\\n' \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\" > /state/enable-ai/last-good-boot",
                "",
            ]
        ),
    )
    (rootfs / "usr/local/sbin/enable-ai-firstboot-health").chmod(0o755)
    wants = rootfs / "etc/systemd/system/multi-user.target.wants"
    wants.mkdir(parents=True, exist_ok=True)
    service_link = wants / "enable-ai-firstboot-health.service"
    if not service_link.exists():
        service_link.symlink_to("../enable-ai-firstboot-health.service")
    _write_text(
        rootfs / "var/lib/enable-ai/slot-state.json",
        json.dumps(
            {
                "schema": STATE_SCHEMA,
                "active": "a",
                "boot_candidate": None,
                "good": {"a": True, "b": False},
                "attempts_remaining": {"a": 0, "b": 0},
                "last_update": None,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )


def _kernel_paths(rootfs):
    boot = rootfs / "boot"
    kernels = sorted(boot.glob("vmlinuz-*"))
    initrds = sorted(boot.glob("initrd.img-*"))
    if not kernels or not initrds:
        raise BuildError("Debian rootfs has no kernel/initramfs in /boot")
    return kernels[-1].name, initrds[-1].name


def _build_grub_efi(work_dir, architecture, kernel_name, initrd_name, log):
    grub_cfg = work_dir / "grub.cfg"
    _write_text(
        grub_cfg,
        "\n".join(
            [
                # grub-mkstandalone embeds these modules but does not activate them, so a
                # config that only calls `search` fails with "no such device" before it can
                # read a partition table or an ext4 slot. Load them explicitly first.
                "insmod part_gpt",
                "insmod ext2",
                "insmod search_label",
                "insmod linux",
                "set timeout=1",
                "set default=0",
                "menuentry 'Enable AI Hub OS root A' {",
                "  search --no-floppy --label root_a --set=root",
                f"  linux /boot/{kernel_name} root=LABEL=root_a ro quiet",
                f"  initrd /boot/{initrd_name}",
                "}",
                "",
            ]
        ),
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
