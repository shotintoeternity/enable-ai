# Hub OS Image Plan

Status as of 7 August 2026: implementation plan. No flashable image has been built yet.

This is the first WP1 artifact: the minimal Debian image shape and the A/B rollback design
that future image-building scripts must implement. The plan is intentionally conservative:
plain partitions, signed update bundles, explicit boot state, and no hidden dependency on a
cloud update service.

## Goals

- Boot a hub into a minimal Debian-based system that can run the local model service, content
  index, mesh services, and maintenance tools.
- Keep the root filesystem immutable during normal operation.
- Apply an update into the inactive root slot, then prove that slot can boot before it becomes
  permanent.
- Roll back automatically when a candidate slot fails to boot or fails its first health check.
- Accept signed update bundles from a USB stick as a first-class update channel.

## Non-goals

- General-purpose desktop Linux.
- Remote fleet management.
- A custom bootloader.
- A single-board-computer-only image. The same design must work on x86-64 hubs and ARM hubs,
  even if the bootloader plumbing differs.

## Image Layout

The disk has one small boot area, two root slots, and mutable data partitions:

| Partition | Filesystem | Contents | Mount mode |
|---|---|---|---|
| `boot` | FAT32 or ext4, platform-dependent | Kernel, initramfs, bootloader config, slot metadata pointer | Read-only after boot |
| `root_a` | squashfs or ext4 | Debian userspace and first-party services | Read-only |
| `root_b` | squashfs or ext4 | Inactive or candidate Debian userspace | Read-only |
| `state` | ext4 | Slot state, logs needed for rollback diagnosis, local service config | Read-write |
| `library` | ext4 or btrfs | Content packs, search indexes, model files, TTS voices | Read-write |

The immutable root contains only software. Models, content packs, generated indexes, local
configuration, and usage counters live outside the root slot so an OS rollback does not
delete the local library.

The root filesystem is mounted read-only. Writable paths are bind-mounted from `state` only
where a service needs them, for example `/var/log`, `/var/lib/enable-ai`, and `/etc/enable-ai`.

## Slot State

The `state` partition stores one machine-readable slot record:

```json
{
  "schema": "enable-ai/os-slot-state/1",
  "active": "a",
  "boot_candidate": null,
  "good": {"a": true, "b": false},
  "attempts_remaining": {"a": 0, "b": 0},
  "last_update": {
    "bundle_id": "enable-ai-hub-os-2026.08.07",
    "target_slot": "b",
    "status": "installed"
  }
}
```

The bootloader also stores the active slot and attempt counter in its native environment, so
rollback can happen even if userspace never starts. Userspace mirrors that state into the
JSON record after every successful boot for auditability.

## Boot Flow

1. The bootloader selects `boot_candidate` when one exists; otherwise it selects `active`.
2. If a candidate is selected, the bootloader decrements that slot's attempt counter before
   starting the kernel.
3. The initramfs mounts the selected root slot read-only and mounts `state`.
4. `enable-ai-firstboot-health.service` starts before the public API and checks:
   kernel command line selected the expected slot, root mounted read-only, `state` and
   `library` mounted, model/library metadata readable, and required local services can start.
5. When the health check passes, userspace marks the selected slot `good`, clears
   `boot_candidate`, and makes that slot `active`.
6. When the health check fails, userspace marks the candidate bad and reboots into the
   previous good slot.
7. When userspace never reaches the health check, the bootloader attempt counter reaches zero
   and the next boot returns to the previous good slot.

The previous good slot is not overwritten until a newer candidate has completed a healthy
boot. A hub must always have one known-good root slot unless the disk itself has failed.

## Update Flow

[`UPDATE_BUNDLES.md`](UPDATE_BUNDLES.md) and
[`scripts/validate_update_bundle.py`](../scripts/validate_update_bundle.py) define the update
package format and the local signature verification path.

An update bundle contains:

- `manifest.json`: bundle id, version, target architecture, root image hash, boot artifact
  hashes, minimum compatible state schema, and post-install health checks.
- `root.img`: the new root filesystem image for the inactive slot.
- `boot/`: kernel, initramfs, device-tree files where needed, and bootloader snippets.
- `signatures/`: detached signatures for the manifest and every image artifact.

The update service performs the same steps for USB and network-delivered bundles:

1. Verify every signature against keys already present in the active root.
2. Verify hashes in `manifest.json`.
3. Reject a bundle whose architecture, minimum state schema, or model/content compatibility
   does not match the hub.
4. Write the new root image to the inactive slot.
5. Write boot artifacts without deleting the currently active artifacts.
6. Set `boot_candidate` to the updated slot and set `attempts_remaining` to `2`.
7. Reboot into the candidate.

USB delivery is a supported channel, not an emergency bypass. The updater watches mounted
removable media for:

```text
enable-ai-update/
  manifest.json
  root.img
  boot/
  signatures/
```

A local operator can insert the USB stick, run `enable-ai-update --from-usb`, and receive a
plain status result: rejected, installed and waiting for reboot, promoted, or rolled back.

## Rollback Triggers

The hub rolls back when any of these conditions occur during a candidate boot:

- Kernel does not start before the bootloader attempt counter reaches zero.
- Root slot cannot be mounted read-only.
- `state` or `library` partition is missing or fails filesystem checks.
- Required services fail before the first health mark: local API, model service supervisor,
  content index service, and update service.
- The health check cannot read model and content metadata from `library`.
- The candidate root reports an incompatible state schema.

Rollback switches only the root and boot artifacts. It does not downgrade or delete content
packs, model files, measurements, or local configuration from `library` and `state`.

## Service Set

The minimal image starts with:

- `enable-ai-detect` hardware probing and backend selection.
- Model service supervisor for llama.cpp and related speech services.
- Content-pack index and retrieval service.
- OpenAI-compatible local API service.
- Update service for signed bundles and USB scans.
- Mesh services: Wi-Fi access point, batman-adv/802.11s where configured, and Meshtastic
  bridge where hardware is present.
- Local maintenance shell over keyboard/display or serial console.

Everything else is opt-in through content packs or deployment configuration.

## Build Artifacts

Future WP1 build scripts must produce these files for each architecture:

```text
dist/
  enable-ai-hub-os-<version>-<arch>.img
  enable-ai-hub-os-<version>-<arch>.img.sha256
  enable-ai-hub-os-<version>-<arch>.img.sig
  enable-ai-hub-update-<version>-<arch>.tar
  enable-ai-hub-update-<version>-<arch>.tar.sha256
  enable-ai-hub-update-<version>-<arch>.tar.sig
```

The full disk image is for initial flashing. The update bundle is for A/B updates and USB
delivery. Both are signed and both publish hashes.

## Verification Plan

The first flashable implementation is not done until these tests pass on at least one x86-64
hub and one ARM hub:

| Test | Expected result |
|---|---|
| Fresh flash | Boots to slot A, root is read-only, services start, slot A is marked good |
| Healthy update | Installs bundle into slot B, boots B, health mark promotes B to active |
| Corrupt root image | Signature or hash verification rejects the bundle before slot state changes |
| Boot failure | Candidate exhausts boot attempts and bootloader returns to previous good slot |
| Health failure | Candidate boots but service health fails, userspace marks it bad and reboots |
| USB update | Same signed bundle installs from `enable-ai-update/` on removable media |
| Library preservation | Content packs and model files survive both promotion and rollback |

The deliberately corrupted update in the roadmap maps to the `Corrupt root image`,
`Boot failure`, and `Health failure` rows above. All three cases must be exercised because
they fail at different layers.
