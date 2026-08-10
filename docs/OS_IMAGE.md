# Hub OS Image Plan

Status as of 9 August 2026: implementation plan, first ARM64 image artifact,
a local signed USB update apply proof, and a local A/B slot state-machine rollback simulation.
The image has now been boot-tested under emulation and **it does not boot**. The findings and
the evidence are in [Boot test results](#boot-test-results) below.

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
    "bundle_id": "enable-ai-hub-os-2026.08.09-local-usb-proof",
    "version": "2026.08.09-local-proof",
    "target_slot": "b",
    "status": "installed",
    "applied_at": "2026-08-09T00:00:00Z"
  }
}
```

`last_update` is `null` on a freshly built image and carries the record above once an update
has been installed. Its `status` moves `installed` → `promoted` when the candidate passes its
first health check, and `installed` → `rolled-back` when it does not. The operator-facing
result reported by the updater uses the longer form `installed-waiting-for-reboot` for a
candidate that is staged but has not yet booted.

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
- `state` or `library` partition is missing or fails filesystem checks. These are `nofail`
  mounts precisely so this trigger can fire; see
  [Failed data mounts](#failed-data-mounts-must-reach-the-health-check).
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

[`scripts/build_os_image_artifact.py`](../scripts/build_os_image_artifact.py) is the first
concrete build command. It builds the real image only on a Linux builder with the required
Debian image tools available; on other machines it can still print the exact plan without
claiming an artifact was produced:

```text
make os-image-plan VERSION=2026.08.09 ARCH=arm64
```

A real build runs:

```text
sudo python3 scripts/build_os_image_artifact.py \
  --version 2026.08.09 \
  --architecture arm64 \
  --output-dir dist \
  --work-dir .build/os-image-arm64
```

The script follows the partition layout above, debootstraps Debian `bookworm`, installs a
Debian kernel and initramfs, writes a UEFI GRUB boot artifact that starts `root_a` read-only,
creates empty `root_b`, `state`, and `library` partitions, and publishes a build record with
the command log and image SHA-256.

The first local artifact was built on 9 August 2026 for ARM64 through a Docker-hosted Linux
builder. The image itself is local build output and is not committed to git, but the build
record and command log are committed as
[`measurements/wp1-os-image-arm64/build-record.json`](../measurements/wp1-os-image-arm64/build-record.json)
and [`measurements/wp1-os-image-arm64/build.log`](../measurements/wp1-os-image-arm64/build.log):

```text
dist/enable-ai-hub-os-2026.08.09-arm64.img
dist/enable-ai-hub-os-2026.08.09-arm64.img.sha256
dist/enable-ai-hub-os-2026.08.09-arm64.build.json
dist/enable-ai-hub-os-2026.08.09-arm64.build.log
```

The SHA-256 recorded in `dist/enable-ai-hub-os-2026.08.09-arm64.img.sha256` is:

```text
3de1ed956d8ac3e9c3c9e3da981f0f8a19594cc72232e2590c7a69588d3c942c
```

`shasum -a 256 -c` passed, and `parted` reported the expected GPT layout with `boot`,
`root_a`, `root_b`, `state`, and `library` partitions. The build record status remains
`built-not-boot-tested` until the image has started in a VM or on ARM hardware.

WP1 build scripts must produce these files for each architecture:

```text
dist/
  enable-ai-hub-os-<version>-<arch>.img
  enable-ai-hub-os-<version>-<arch>.img.sha256
  enable-ai-hub-os-<version>-<arch>.build.json
  enable-ai-hub-os-<version>-<arch>.build.log
  enable-ai-hub-os-<version>-<arch>.img.sig
  enable-ai-hub-update-<version>-<arch>.tar
  enable-ai-hub-update-<version>-<arch>.tar.sha256
  enable-ai-hub-update-<version>-<arch>.tar.sig
```

The full disk image is for initial flashing. The update bundle is for A/B updates and USB
delivery. Both publish hashes; release images and bundles must also be signed.

## Local USB Update Apply Proof

[`scripts/apply_update_bundle_to_image.py`](../scripts/apply_update_bundle_to_image.py)
implements the first install-stage proof for the USB path. It uses
[`scripts/validate_update_bundle.py`](../scripts/validate_update_bundle.py) first, optionally
verifies detached OpenSSL signatures, writes `root.img` into the inactive root slot of a
local disk image, and records the candidate slot state that the bootloader/userspace handoff
must persist on a real hub.

The proof command shape is:

```text
make usb-update-image-apply \
  IMAGE=.demo/wp1-usb-update-local-image/hub.img \
  BUNDLE=.demo/wp1-usb-update-local-image/usb/enable-ai-update \
  ARCH=arm64 \
  PUBLIC_KEY=.demo/wp1-usb-update-local-image/update-signing.pub \
  BUILD_RECORD=.demo/wp1-usb-update-local-image/build-record.json \
  LOG=measurements/wp1-usb-update-local-image/apply-log.json \
  SLOT_STATE=measurements/wp1-usb-update-local-image/slot-state.json \
  APPLIED_AT=2026-08-09T00:00:00Z
```

The recorded proof is
[`measurements/wp1-usb-update-local-image/apply-log.json`](../measurements/wp1-usb-update-local-image/apply-log.json).
It shows the signed bundle was validated before any image write, the root artifact was copied
to `root_b`, and slot B was staged with two boot attempts. On this macOS development machine
the ext4 `state` partition is not edited in-place; the staged state is recorded as
[`measurements/wp1-usb-update-local-image/slot-state.json`](../measurements/wp1-usb-update-local-image/slot-state.json)
until the updater is run inside a Linux VM or on hub hardware.

## Local A/B Rollback Simulation

[`scripts/simulate_slot_rollback.py`](../scripts/simulate_slot_rollback.py) is the first
executable form of the boot flow above. Until this slice it existed only as the prose in this
document: nothing in the repository read a slot state record, decremented a boot attempt, or
chose a rollback target.

```text
make slot-rollback-simulate
make slot-rollback-simulate SCENARIO=health-failure
```

The simulator stages a candidate into the inactive slot, charges a boot attempt before each
boot rather than after it, applies the first health-check result, and then either promotes the
candidate or returns to the previous good slot. It refuses transitions the design forbids:

- Staging a candidate into the slot that is currently active.
- Selecting a slot that is neither marked good nor the current boot candidate.
- Marking the last known-good slot bad, which would leave the hub with nothing to boot.
- Treating a failed health check on the active slot as a rollback when there is no candidate
  to roll back from.
- Slot state with a negative attempt counter, a missing slot entry, or an active slot that is
  not marked good.

The state it stages is asserted in the test suite to be byte-identical to the state
[`scripts/apply_update_bundle_to_image.py`](../scripts/apply_update_bundle_to_image.py) writes
after a real bundle install, so the two write paths cannot drift apart. The simulator also
loads the recorded installer sidecar
[`measurements/wp1-usb-update-local-image/slot-state.json`](../measurements/wp1-usb-update-local-image/slot-state.json)
as a starting state.

The three recorded transcripts are
[`measurements/wp1-ab-rollback-simulation/rollback-simulation.json`](../measurements/wp1-ab-rollback-simulation/rollback-simulation.json)
and their rendered form
[`measurements/wp1-ab-rollback-simulation/rollback-simulation.md`](../measurements/wp1-ab-rollback-simulation/rollback-simulation.md):

| Scenario | Boots | Result |
|---|---|---|
| `healthy-update` | candidate passes its health check | slot B promoted to active, slot A stays good |
| `health-failure` | candidate boots, health check fails | slot B marked bad, slot A stays active |
| `boot-failure` | candidate never reaches the health check twice | attempts reach zero, slot A stays active |

This is a state-machine transcript, not a boot test. It proves the rollback decision logic and
nothing about a kernel. The bootloader half is still missing from the build script, which
writes a single static `root_a` GRUB entry with no `root_b` menu entry, no `grubenv` candidate
selection, and no attempt-counter decrement, and the shipped
`enable-ai-firstboot-health` script still only writes a timestamp instead of reading and
updating slot state. Both remain open WP1 work.

## Boot Test Results

[`scripts/boot_test_os_image.py`](../scripts/boot_test_os_image.py) (`make os-image-boot-test`)
boots the image artifact under `qemu-system-aarch64 -machine virt` with edk2 UEFI firmware and
records the serial console. qemu runs against a qcow2 overlay, so the artifact keeps the
sha256 in its build record; the script refuses to run if it does not.

Evidence: [`measurements/wp1-os-image-boot-test/`](../measurements/wp1-os-image-boot-test/).

The first run of `enable-ai-hub-os-2026.08.09-arm64.img` found four defects stacked behind one
another. Each was only visible once the one before it was worked around.

| # | Defect | Where it stops |
|---|---|---|
| 1 | GRUB never loads `part_gpt`/`ext2`, so `search --label root_a` finds nothing | Bootloader. No kernel is ever loaded. |
| 2 | `/boot/efi` does not exist in the root slot | `boot-efi.mount` fails, taking `local-fs.target` with it |
| 3 | `/state` and `/library` do not exist in the shipped root slot | `state.mount` and `library.mount` fail |
| 4 | A failed mount drops to emergency mode, and the root account is locked | Unrecoverable: no rollback, and `sulogin` refuses the operator |

Defect 1 is what the `as-built` run hits, and it is fatal on its own: GRUB draws its menu,
then reports `no such device: root_a` and exhausts every entry. `grub-mkstandalone` embeds the
modules in `BOOTAA64.EFI` but does not activate them, and a GRUB command line confirms it --
`ls` shows only `(hd0)` with no partitions, and after `insmod part_gpt` and `insmod ext2` the
identical `search --no-floppy --label root_a` resolves to `hd0,gpt2`. The build script now
writes those `insmod` lines into `grub.cfg`.

The `grub-modules` run loads the two modules by hand and boots the same artifact past GRUB, so
defects 2-4 are what the image does once a kernel is running. The kernel starts, the initramfs
mounts `root_a` read-only, systemd starts -- and then all three data mounts fail because their
mount points are missing from the read-only root. The partitions themselves are correct:
`blkid` inside the guest lists all five with the expected labels, types and UUIDs.

Defect 3 is a discrepancy between the artifact and the source that built it. The committed
build script does create `/state` and `/library`, and `mkfs.ext4 -d` was measured inside the
guest to copy empty directories, so a rebuild from current source will contain them. The
shipped image does not, which means it was not built from the committed script. `/boot/efi`
was genuinely missing from the script and has been added.

Defect 4 is the design finding rather than a build bug. A hub whose data partition fails to
mount does not roll back to the previous good slot -- it parks at an emergency prompt that
nobody can log into, which is the exact outcome the A/B design in this document exists to
prevent. The `Boot failure` and `Health failure` rollback triggers above assume a failure the
bootloader or the health check can observe; a failed `local-fs.target` is neither. The
decision that resolves it is [Failed data mounts](#failed-data-mounts-must-reach-the-health-check)
below.

What the emulated run does not establish: qemu `virt` with edk2 is not a Raspberry Pi 5 or an
RK3588 board, neither of which boots through this firmware path. It proves the image is
internally consistent enough to boot, not that it boots on hub hardware.

## Failed Data Mounts Must Reach the Health Check

This is the decision for defect 4. A failed `local-fs.target` does not get a new rollback
trigger. It gets routed into the one that already exists.

The trigger list above already says a hub rolls back when the `state` or `library` partition
"is missing or fails filesystem checks". That was never a policy gap. The gap was that a
required mount which fails stops systemd before anything can act on the policy: `local-fs.target`
fails, the boot diverts to `emergency.target`, and the health check that was supposed to notice
never runs. The hub does not decide to stay on a broken slot -- it never gets as far as
deciding.

So `/boot/efi`, `/state` and `/library` are mounted `nofail`:

```text
LABEL=root_a / ext4 ro,errors=remount-ro 0 1
LABEL=EAIBOOT /boot/efi vfat ro,nofail,x-systemd.before=local-fs.target 0 2
LABEL=state /state ext4 rw,nofail,x-systemd.before=local-fs.target 0 2
LABEL=library /library ext4 rw,nofail,x-systemd.before=local-fs.target 0 2
```

`nofail` on its own also drops the mount's ordering against `local-fs.target`, which would let
`enable-ai-firstboot-health.service` run while the mount was still being attempted and fail a
healthy hub. `x-systemd.before=local-fs.target` restores the ordering without restoring the
requirement: the target waits for each mount job to finish, and carries on whether it succeeded
or not.

The root slot keeps no `nofail`. A root that will not mount is the initramfs's problem and is
already covered by the bootloader attempt counter.

The health check has to be the thing that notices, and the obvious check does not work. Every
mount point exists as a real directory in the read-only root -- it has to, or nothing could
mount on it -- so `test -d /state` passes on a hub whose `state` partition never mounted. The
check reads the mount table instead:

```sh
mountpoint -q /boot/efi
mountpoint -q /state
mountpoint -q /library
```

A failure now lands on a path the design already describes:

| Slot booted | Data mount fails | Outcome |
|---|---|---|
| Candidate | yes | Health check fails, `Health failure` rollback, next boot returns to the previous good slot |
| Active, no candidate | yes | Nothing to roll back to. The hub reaches `multi-user.target` with a failed health unit and a usable local console |

The second row is a disk or hardware fault, not a bad update, and rebooting into the other slot
would not fix it. Rolling back is the wrong answer there; the simulator already refuses to treat
a health failure on the active slot as a rollback. What that hub owes its operator is a login,
not an emergency prompt -- the failed unit is diagnosable over the local maintenance console,
and `library` and `state` are exactly where the diagnosis has to happen.

That console is not yet built. The image ships with no root password and no operator account, so
any boot that does still divert to `emergency.target` -- for a reason other than a data mount --
remains as unrecoverable as the boot test found it. Making the local maintenance console
reachable is open WP1 work tracked in [`TASKS.md`](../TASKS.md), and is a requirement for a
release image rather than something a `nofail` flag can fix.

Both halves of this are in the build script but not in any artifact yet. They are proved by the
test suite and by reading `grub.cfg` and `/etc/fstab`, not by a boot; the rebuilt image still has
to be booted before the `Health failure` row can move.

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

Where each row stands locally:

- `Corrupt root image` is proved at the install layer.
  [`scripts/validate_update_bundle.py`](../scripts/validate_update_bundle.py) rejects a bad
  hash, a missing signature, a foreign architecture and a path-traversing member, and the
  installer leaves the inactive slot bytes untouched when it does.
- `Healthy update`, `Boot failure` and `Health failure` are simulated at the slot state-machine
  layer by [`scripts/simulate_slot_rollback.py`](../scripts/simulate_slot_rollback.py).
- No row is proved at the boot layer. Every row in this table still needs a booted image on a
  VM and on hub hardware before WP1 can be called done. The first emulated boot attempt is
  recorded in [Boot test results](#boot-test-results); the image did not boot, so no row
  advanced.
