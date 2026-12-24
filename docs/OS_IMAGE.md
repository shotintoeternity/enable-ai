# Hub OS Image Plan

Status as of 10 August 2026: implementation plan, an ARM64 image artifact, a local
signed USB update apply proof, a local A/B slot state-machine rollback simulation, both halves
of the A/B implementation -- the bootloader's and userspace's -- and a reachable local
maintenance console.
The image has been rebuilt on a Linux builder from current source and boot-tested under
emulation, and **it boots**. GRUB resolves slot A and starts it, all four filesystems mount, the
first-boot health check passes and writes its record, and the operator logs in at the serial
console with the credential the build was given. **The A/B rollback works too**: with a
candidate staged into slot B, the bootloader selects it, promotes or rolls back as the health
check decides, and gives up on a candidate that spends every attempt without ever reaching a
kernel. The transcripts are in [Boot test results](#boot-test-results) and
[Staged candidate boot tests](#staged-candidate-boot-tests) below. None of it has run on hub
hardware.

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

**These sizes describe the artifact, not a hub's disk.** The image is 4096 MiB, of which
`library` is 512 MiB, and both numbers are about what has to be written to media rather than
about what a hub holds. `/library` is a **seed**: it is the last partition, and
`enable-ai-grow-library` extends it to fill whatever disk the image was flashed onto, on the
first boot, before it is mounted. See [Sizing a hub's disk](#sizing-a-hubs-disk), which is the
decision behind that and the arithmetic that forced it.

The root filesystem is mounted read-only. Writable paths come from `state` only where a service
needs them, for example `/var/log`, `/var/lib/enable-ai`, and `/etc/enable-ai`. `/var/lib/enable-ai`
is a symlink to `/state/enable-ai` rather than a bind mount: a symlink is one line in the image and
needs no unit ordering, and a hub whose `state` partition did not mount has a dangling path there
rather than an empty directory that looks like a working one. The health check notices either way,
because it reads the mount table.

## Sizing a hub's disk

Decided 24 August 2026. Until then the build gave `/library` **512 MiB** inside a **4096 MiB**
image and nothing anywhere said what a hub was supposed to carry, which made the question look
like a storage question. It is not one. The measured numbers settle it before any judgement is
applied.

| What | Size | Against a 512 MiB `/library` | Where the number is from |
|---|---|---|---|
| `Qwen3-1.7B-Q8_0.gguf` | 1,834,426,016 B | **3.4×** | [`MEASUREMENTS.md`](MEASUREMENTS.md) |
| `Qwen3-4B-Q4_K_M.gguf` | 2,497,280,256 B | **4.7×** | [`MEASUREMENTS.md`](MEASUREMENTS.md) |
| `Qwen3-8B-Q4_K_M.gguf` | 5,027,783,488 B | **9.4×** | [`MEASUREMENTS.md`](MEASUREMENTS.md) |
| Piper `en_US-ljspeech-medium` | 63,531,379 B | 0.12× | [`measurements/piper-en-us-ljspeech-medium/`](../measurements/piper-en-us-ljspeech-medium/) |
| Whole Gutenberg pack + index | 38.85 GB | **72×** | [`measurements/wp3-gutenberg-full-archive/`](../measurements/wp3-gutenberg-full-archive/) |
| Gutenberg catalogue | 29 MB | 0.06× | [`measurements/wp3-gutenberg-catalogue/`](../measurements/wp3-gutenberg-catalogue/) |

Whisper is the one entry with no number here. `ARCHITECTURE.md` names Whisper small/base a
default model and nothing in this project has downloaded one, so its size is an **upstream
figure rather than a measurement** and is deliberately left out of the table. It does not change
the conclusion.

**512 MiB was never too small for the archive. It was too small for a hub that answers one
question.** The smallest useful hub is a model and a voice; the smallest model is 3.4× the space
there was for it. Nothing in the build was checking, which is the part worth writing down —
this was not a judgement anybody made and lost, it was an arithmetic nobody did.

### The image is a flash artifact; the disk is the truth

[`HARDWARE.md`](HARDWARE.md) has said since it was written that a Hub A carries **1–2 TB of
NVMe** and a Hub B **2–4 TB**, and — in the same table cell — that *the content library, not the
model, sets this*. The intent was recorded. What was missing was anything that joined it to the
image, so a hub flashed onto a terabyte had a 512 MiB library and 996 GiB it could not reach.

So the sizes in the image stay, and the meaning of them changes:

- **The root slots stay small, deliberately.** An update bundle carries a whole root slot, and
  the update service already spends [94 seconds hashing 1.5 GiB](#one-artifact-larger-than-the-machine-checking-it)
  of one. An image sized for a library would make every kernel change verify tens of gigabytes
  on a machine with 2 GiB of RAM.
- **`/library` is a seed rather than a size.** It is the last partition, and it is grown to fill
  the disk on first boot.
- **`/library` may be a different disk entirely**, and that needs no new code: `/etc/fstab`
  mounts it by `LABEL=library`, so a hub whose library is a second NVMe mounts it with nothing
  changed. Growth simply does not apply there, and says so in its record rather than guessing.

### Growing it

`enable-ai-grow-library` ([`scripts/hub_grow_library.py`](../scripts/hub_grow_library.py)) is
installed verbatim into the image as `/usr/local/sbin/enable-ai-grow-library` and run by
`enable-ai-grow-library.service`, ordered `Before=library.mount local-fs.target` — resizing a
mounted ext4 is a slower and different operation, and the health check asks whether `/library`
is mounted, so this has to be finished before either.

Three things about it, each of which is a trap:

**The GPT backup header is at the end of the image, not the end of the disk.** Writing a 4 GiB
image to a 1 TB disk leaves the backup header at the 4 GiB mark describing a disk that stops
there, and no partition can be extended past it until it moves. `sfdisk --relocate gpt-bak-std`
is the first step. It is util-linux, which is essential, so this adds no package to the image.

**Growth is decided by geometry, not by a flag.** There is no *have I run before* marker. The
condition is *is the library partition last on the disk, and does it end more than 64 MiB short
of the disk end* — which is false on the second boot because the first boot made it false, false
on a hub flashed to a disk the size of its image, and false after an update, because an update
replaces a root slot and never repartitions. A marker file would have to live on `/state`, which
is a partition this runs before trusting. 64 MiB rather than one sector because disks are sold
in decimal gigabytes and partitioned in binary ones, and a card a few MiB larger than the image
is not a hub that needs its partition table rewritten on every boot it survives.

**The order of the steps is the correctness argument.** Relocate the backup header, extend the
partition, tell the running kernel the table changed, check the filesystem, extend the
filesystem. The filesystem grows **last** so that a hub which loses power mid-way comes back
with a large partition holding a small filesystem — a working hub that grows on its next boot —
rather than the reverse.

### Failing to grow is not a rollback trigger

This is stated separately because the instinct in this design is the opposite. The other slot is
on the same disk with the same geometry, so promoting it cannot fix a geometry problem; a hub
that could not grow should boot, run on the library it has, and say so. The unit carries
`SuccessExitStatus=0 1` and the program returns zero whatever happened, because a failed unit
here is a boot that looks broken over something that leaves the hub working. What it always
writes is `/state/enable-ai/last-grow.json`, naming the disk, the partition, whether it grew,
what it grew to, and the error if there was one.

### What this does and does not settle

It settles the layout: root slots sized for updates, `/library` sized by the disk. It does not
settle **what a hub should carry** — a curated few thousand titles chosen for a place, or the
whole 38.85 GB archive — and that stays a product question in [`TASKS.md`](../TASKS.md), now
without a storage answer standing in front of it. It also does not put a guard in the build yet.
The obvious one — *refuse an image whose `/library` cannot hold the model it ships with* — would
pass forever today, because the image ships no model: models arrive in packs, by the same design
that keeps an OS rollback from deleting the library. The guard that can actually fire belongs to
the pack-install command, which must refuse a pack larger than the mounted `/library`, and that
is its own row.

## Slot State

The `state` partition stores one machine-readable slot record, at
`/state/enable-ai/slot-state.json`. It has to live there rather than in the root slot: the root
is mounted read-only, so a record baked into it could be read after a boot but never updated.
The root slot carries the template a hub with an empty `state` partition starts from,
`/usr/share/enable-ai/slot-state.json`, and `/var/lib/enable-ai` is a symlink to
`/state/enable-ai` so the writable path services use resolves onto the same partition.

The record is:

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

Steps 1, 2 and 7 are implemented in the generated `grub.cfg`; see
[Bootloader A/B implementation](#bootloader-ab-implementation). Steps 4, 5, 6 and the userspace
half of 7 are implemented in
[`scripts/hub_firstboot_health.py`](../scripts/hub_firstboot_health.py); see
[Userspace A/B implementation](#userspace-ab-implementation). Step 4's list is the target; the
checks that exist today are the ones that do not need a service this project has not written
yet, and the section below says which those are.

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
plain status result: rejected, installed and waiting for reboot, promoted, or rolled back. That
command exists; see [the update service](#the-update-service) for what it does and what it
deliberately does not.

## The Update Service

Every part of the update flow above had been proved except the part an operator performs.
[`validate_update_bundle.py`](../scripts/validate_update_bundle.py) checked a bundle,
[`apply_update_bundle_to_image.py`](../scripts/apply_update_bundle_to_image.py) wrote one into a
disk image on a workstation, and the boot test staged the state an install leaves behind with a
fixture. Nothing installed an update on a running hub.

[`scripts/hub_update_service.py`](../scripts/hub_update_service.py) does, and it is installed
verbatim into the image as `/usr/local/sbin/enable-ai-update` -- the same arrangement the health
check has, for the same reason: what runs on the hub is the file the test suite exercises. The
bundle validator goes in beside it at `/usr/local/lib/enable-ai/`, because both paths through
the format have to agree about what a valid bundle is, and the surest way to agree is to be the
same file.

```text
enable-ai-update --from-usb --architecture arm64
```

### What it does, in order

1. **Find a bundle.** `--from-usb` lists block devices, skips the disk the hub is running from,
   and mounts each of the rest read-only looking for `enable-ai-update/`. The disk to skip comes
   from the mount table -- `/dev/vda2` means leave `/dev/vda` alone -- so an update can never be
   read out of the hub's own other slot.
2. **Verify.** Every hash in the manifest, and every detached signature against
   `/etc/enable-ai/update-signing.pub`. A bundle built for another architecture is refused here.
3. **Choose the slot.** The kernel command line says which slot is running; the update goes in
   the other one. The partition is found with `blkid -L root_b`, off the superblock, rather than
   through `/dev/disk/by-label` -- those symlinks belong to udev, and this has to work on a hub
   where udev has not populated them.
4. **Write the root artifact**, streamed, hashing what actually lands and refusing to continue
   if it does not match the manifest.
5. **Relabel the slot.**
6. **Stage the candidate** in both representations, the JSON record and the environment block,
   from the same projection the health check uses.

Step 7 of the update flow, rebooting, it does not do. An update service that reboots a hub out
from under the person standing at it has made a decision that is not its to make; it prints
what it installed and says to reboot.

### Why the relabel is a step, and why it is where it is

The root artifact is slot-neutral by design -- see
[one root artifact, either slot](#one-root-artifact-either-slot) -- which means it carries the
filesystem label of whatever slot it was built from. Written into slot B it arrives labelled
`root_a`, and for the moment between that write and the relabel, two filesystems on one disk
answer to the same name. `search --no-floppy --label root_a` would resolve to whichever GRUB
found first.

So the order is: write, relabel, and only then stage the candidate. Nothing selects a slot until
the labels are unambiguous again. An install interrupted anywhere before the last step leaves a
hub that stages no candidate and boots exactly what it was booting before, with a scratch slot
it was not using. That is the same reasoning as charging the boot attempt before the kernel
starts: put the irreversible step where an interruption is survivable.

### A hub that trusts one key

The build now requires `--update-public-key-file` and installs it at
`/etc/enable-ai/update-signing.pub`. It is required for the same reason the console credential
is: an image whose update service trusts no key can verify nothing, and an updater that installs
unverified bundles is worse than having none. `openssl` joins the package set, since
`--variant=minbase` does not carry it and the validator shells out to it.

One key, installed at build time. Rotation, multiple trusted keys, and revocation are not
designed yet, and the signing key used for the proof below is a throwaway generated for it.
`openssl dgst -sha256 -verify` is what checks a signature, which rules out ed25519 keys --
openssl will not put those through `dgst` -- so the key is EC P-256.

### Making a bundle

[`scripts/build_update_bundle.py`](../scripts/build_update_bundle.py)
(`make update-bundle-build`) is the other half that did not exist: the format had a validator and
an installer but nothing that produced one. It takes a root filesystem, writes the manifest and
the detached signatures, and lays the result out as the `enable-ai-update/` directory an operator
sees. With `--usb-image` it also writes the FAT32 filesystem that carries it.

A root artifact comes from a built image today, because that is where one exists:
`--from-image` reads the root slot's offset and length out of the build record's own partition
table and lifts the slot out. Everything is streamed, and the bundle is validated with the
public half before the command exits, rather than trusting that writing it correctly and reading
it correctly are the same thing.

### One artifact, larger than the machine checking it

The validator used to hash an artifact by reading it into memory. A root artifact is a whole
root filesystem -- 1.5 GiB in this layout -- and the machine that has to validate one is a hub
with 2 GiB of RAM, so the one place that check had to work is the one place it would have failed.
It hashes a chunk at a time now, through the same file handle abstraction the directory and tar
bundle classes already had.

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

- `villagewell-detect` hardware probing and backend selection.
- Model service supervisor for llama.cpp and related speech services.
- Content-pack index and retrieval service.
- OpenAI-compatible local API service.
- Reader-facing web interface, which is what a phone on the hub's network actually opens; see
  [`WEB_INTERFACE.md`](WEB_INTERFACE.md). It exists and runs on a workstation; nothing in this
  build installs it or gives it a unit yet.
- Update service for signed bundles and USB scans.
- Mesh services: Wi-Fi access point, batman-adv/802.11s where configured, and Meshtastic
  bridge where hardware is present.
- Local maintenance shell over keyboard/display or serial console; see
  [Local maintenance console](#local-maintenance-console).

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
  --version 2026.08.11 \
  --architecture arm64 \
  --root-password-hash-file /run/enable-ai-root-hash \
  --output-dir dist \
  --work-dir .build/os-image-arm64
```

The script follows the partition layout above, debootstraps Debian `bookworm`, installs a
Debian kernel and initramfs, writes a UEFI GRUB boot artifact and the environment block
described in [Bootloader A/B implementation](#bootloader-ab-implementation), gives root the
console credential described in [Local maintenance console](#local-maintenance-console), creates
empty `root_b`, `state`, and `library` partitions, and publishes a build record with the command
log and image SHA-256.

The credential has no default, so the build refuses to run without one; see that section for
where the hash comes from. `make os-image-plan` is unaffected -- printing the plan needs no
credential.

The current artifact was built on 11 August 2026 for ARM64 through a Docker-hosted Linux
builder -- a `debian:bookworm-slim` aarch64 container with the tools above, running privileged
so `debootstrap` can make device nodes and mount `/proc` in the chroot. No loop device is
needed: the filesystems are made with `mkfs.ext4 -d` and `mtools`, which is why a container is
enough. The image itself is local build output and is not committed to git, but the build
record and command log are committed as
[`measurements/wp1-os-image-arm64/build-record.json`](../measurements/wp1-os-image-arm64/build-record.json)
and [`measurements/wp1-os-image-arm64/build.log`](../measurements/wp1-os-image-arm64/build.log):

```text
dist/enable-ai-hub-os-2026.08.11-arm64.img
dist/enable-ai-hub-os-2026.08.11-arm64.img.sha256
dist/enable-ai-hub-os-2026.08.11-arm64.build.json
dist/enable-ai-hub-os-2026.08.11-arm64.build.log
```

The SHA-256 recorded in `dist/enable-ai-hub-os-2026.08.11-arm64.img.sha256` is:

```text
c8762986ef4422a0b34c09aee463ca090020a4c14606f5dd555cee307c13ba88
```

The build record says `built-not-boot-tested`, because that is what the build knew when it
wrote it and the committed copy is the build's own output rather than a field edited later.
Whether this artifact boots is a separate measurement with a separate record:
[Boot test results](#boot-test-results), which pins the same SHA-256.

The version string is the build date, and 11 August was built twice: once for
[one root artifact, either slot](#one-root-artifact-either-slot), and again when
[the update service](#the-update-service) was added to the image. The sha256 is what identifies
an artifact, not the filename, which is why every boot-test record pins one and refuses to run
against an image that does not match. The first 11 August build, `746a50a9...`, is in git
history with its own command log; nothing was measured on it that is claimed here.

This one replaces the 10 August artifact, `1fb12a9f...`, which booted and was the first one to. The
rebuild is what carries [one root artifact, either slot](#one-root-artifact-either-slot): the
root filesystem's mount options moved from `/etc/fstab` to the kernel command line, so nothing
in the image names the slot it happens to be installed in. That artifact in turn replaced the
9 August one, `3de1ed95...`, which did not boot and had not been built from the committed
script -- see defect 3 below.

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
  GRUBENV=measurements/wp1-usb-update-local-image/grubenv \
  APPLIED_AT=2026-08-09T00:00:00Z
```

The recorded proof is
[`measurements/wp1-usb-update-local-image/apply-log.json`](../measurements/wp1-usb-update-local-image/apply-log.json).
It shows the signed bundle was validated before any image write, the root artifact was copied
to `root_b`, and slot B was staged with two boot attempts.

The installer stages the candidate in both representations, because a candidate the bootloader
does not know about is not staged at all: GRUB reads the environment block, so an installer that
wrote only the JSON record would leave an update no reboot would ever select. Both come from the
one projection function in
[`scripts/build_os_image_artifact.py`](../scripts/build_os_image_artifact.py), so they cannot
name different candidates.

On this macOS development machine neither is edited in place -- the `state` partition is ext4 and
the ESP is FAT, and this host mounts neither -- so both are recorded as sidecars,
[`measurements/wp1-usb-update-local-image/slot-state.json`](../measurements/wp1-usb-update-local-image/slot-state.json)
and [`measurements/wp1-usb-update-local-image/grubenv`](../measurements/wp1-usb-update-local-image/grubenv),
until the updater is run inside a Linux VM or on hub hardware, where both partitions are already
mounted and the writes are ordinary file writes. The apply log records
`slot_state_written_to_image` and `grub_environment_written_to_image` as `false` rather than
letting the sidecars imply otherwise.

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
nothing about a kernel.

## Bootloader A/B Implementation

The simulator decides; GRUB is what carries the decision across a reboot. Until this slice the
build script wrote one static `root_a` menu entry, so steps 1, 2 and 7 of the boot flow above
existed only as prose. [`scripts/build_os_image_artifact.py`](../scripts/build_os_image_artifact.py)
now generates the config that implements them.

The bootloader's state lives in a GRUB environment block on the ESP:

```text
EAIBOOT:/grubenv
```

It has to be there rather than under `$prefix`. `grub-mkstandalone` packs the config into a
memdisk, so `$prefix` at run time is a read-only RAM image with nothing writable behind it. The
config finds the ESP the same way it finds a root slot, by label:

```text
search --no-floppy --label EAIBOOT --set=envdev
load_env --file ($envdev)/grubenv active_slot boot_candidate attempts_a attempts_b
```

Every variable is given a default before `load_env` runs, so a hub with a missing or unreadable
environment block boots slot A rather than nothing.

### Environment block and slot state

The environment block and `/state/enable-ai/slot-state.json` are two views of one state. The
projection is a single function, `grub_environment()`, so the two cannot drift silently:

| `grubenv` key | Slot state field | Notes |
|---|---|---|
| `active_slot` | `active` | `a` or `b` |
| `boot_candidate` | `boot_candidate` | empty string for JSON `null` |
| `attempts_a` | `attempts_remaining.a` | decimal string |
| `attempts_b` | `attempts_remaining.b` | decimal string |

`good` is not projected. GRUB never needs it: the active slot is good by construction, and a
candidate is selected by `boot_candidate` plus a live attempt counter. Keeping it out of the
bootloader's copy means there is no second place for it to be wrong.

The block is a fixed 1024 bytes -- a header line, the entries, then `#` padding -- because GRUB
rewrites it in place. The build writes those bytes directly rather than shelling out to
`grub-editenv`, which keeps the format testable on a machine that has no GRUB installed.

### Selecting and charging a slot

```text
set selected="$active_slot"
if [ "$boot_candidate" = "a" ]; then
  if [ "$attempts_a" = "0" ]; then
    set boot_candidate=
    save_env --file ($envdev)/grubenv boot_candidate
  else
    ...decrement attempts_a...
    save_env --file ($envdev)/grubenv attempts_a
    set selected=a
  fi
elif [ "$boot_candidate" = "b" ]; then
  ...
fi
```

The attempt is charged and saved before the kernel starts, matching the invariant the simulator
enforces. A candidate that hangs after this point has still spent the attempt; a hub that loses
power between `save_env` and the kernel has also spent it, which is the safe direction. The
exhausted branch clears `boot_candidate` and falls through to the active slot: that is the
`Boot failure` rollback, done by the bootloader alone with no userspace involved.

The decrement is a comparison ladder rather than arithmetic because GRUB script has no
arithmetic. That needs a ceiling, `MAX_BOOT_ATTEMPTS = 3`; the installer stages 2. Anything the
ladder does not recognise -- a counter above the ceiling, or a corrupted value -- drops straight
to `0`. That slot still boots once more, because the attempt is spent on the way in rather than
refused at the door, and the boot after it rolls back. A garbled counter therefore costs one
extra boot, not an unbounded number of them.

### Both slots

There are now two menu entries, `slot_a` and `slot_b`, each finding its own root by label and
selected by id from `$selected`. Each prefers the `/vmlinuz` and `/initrd.img` symlinks Debian
maintains at the root of the slot, falling back to the kernel filename this build installed:

```text
if [ -f /vmlinuz -a -f /initrd.img ]; then
  linux /vmlinuz root=LABEL=root_b ro quiet
  initrd /initrd.img
else
  linux /boot/vmlinuz-<version> root=LABEL=root_b ro quiet
  initrd /boot/initrd.img-<version>
fi
```

The symlinks matter for slot B specifically: a candidate arrives from an update bundle and its
kernel version is not this build's, so a hardcoded filename would boot the update only when the
kernel had not changed. The fallback keeps a slot without the symlinks bootable.

### What is proved

GRUB itself parses the generated config. The rendered `grub.cfg` was checked against real GRUB
2.06 rather than only against string assertions in the test suite:

```text
python3 -c "import importlib.util; s=importlib.util.spec_from_file_location('b','scripts/build_os_image_artifact.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(m.grub_config('vmlinuz-6.1.0-50-arm64','initrd.img-6.1.0-50-arm64','arm64'))" > grub.cfg
docker run --rm -i debian:bookworm sh -c 'apt-get update -qq && apt-get install -y -qq grub-common && cat > /tmp/grub.cfg && grub-script-check --verbose /tmp/grub.cfg'
```

`grub-script-check` accepted it, and accepted it again after
[Local maintenance console](#local-maintenance-console) added `console=` arguments to every
kernel line. That is a syntax check, not an execution: it says GRUB can parse every line, not
that the selection logic behaves. The one construct it cannot vouch for, `-a` in
`[ -f /vmlinuz -a -f /initrd.img ]`, was confirmed against `grub-core/commands/test.c` in the GRUB
2.06 release tarball, which handles `-a` and `-o`.

One path through it has now been executed. The 10 August image carries this config, and the
`as-built` boot test shows GRUB loading the modules, resolving `root_a`, and booting the entry
its `set default="slot_$selected"` names; see [Boot test results](#boot-test-results).

That path does not exercise the environment block, and saying it did would be the easiest
mistake to make here. The config seeds `active_slot=a`, `boot_candidate=` and both counters to
zero before `load_env`, and a freshly built block holds those same four values, so a boot where
`load_env` worked and a boot where it silently failed produce the same menu and the same kernel
line. Only a block that disagrees with the seed can tell them apart, and only a staged candidate
produces one.

A staged candidate now has. [Staged candidate boot tests](#staged-candidate-boot-tests) runs
the other half: a block that names slot B makes GRUB start slot B, which no seed value can, so
`load_env` demonstrably read it. Two boots that never reach a kernel then land on slot A on the
third, which is the decrement ladder and the `save_env` charged before the kernel, persisting
across boots that had no userspace at all. And the environment block after the last of them
reads `boot_candidate=` with `attempts_b=0`, written by nothing but GRUB.

## Userspace A/B Implementation

GRUB selects a slot and charges its attempt. Something then has to decide whether that slot
earned the right to keep running, and until this slice nothing did:
`enable-ai-firstboot-health` wrote a timestamp. A candidate that booted perfectly was never
promoted, `boot_candidate` was never cleared, and the next boot spent another attempt on a slot
that had already proved itself -- until the attempts ran out and the bootloader rolled back a
healthy update.

[`scripts/hub_firstboot_health.py`](../scripts/hub_firstboot_health.py) is that decision. The
build script installs it verbatim as `/usr/local/sbin/enable-ai-firstboot-health`, which is why
it is a real file in `scripts/` rather than a string generated inside the builder: the test suite
runs the same bytes the image ships.

### Which state wins

There are two representations and both are legitimately written by something other than this
program, so "whichever wrote last" is not a rule. The split is decided once, in `merge_state()`:

| Field | Authority | Why |
|---|---|---|
| `active`, `boot_candidate`, `attempts_remaining` | the environment block | GRUB is what last changed them, this boot |
| `good`, `last_update` | the JSON record | GRUB never reads or writes them |

A hub whose `state` partition is empty -- a fresh flash -- has no record, so everything comes
from the block plus the template in the root slot. A hub whose ESP is unreadable falls back to
the record alone. A block whose `active_slot` names a slot the record has not marked good is
taken at its word and the slot marked good, because a slot only becomes active after a health
check passed on it; the record is behind, not the bootloader.

### Mirroring a decision userspace did not make

Boot flow step 7 is the bootloader rolling back on its own: it spends the last attempt, clears
`boot_candidate`, and boots the active slot. Nothing has told the JSON record, which still says
an update is `installed` and waiting for a reboot that will now never select it. `reconcile()`
notices -- the record names a candidate the block no longer does -- and records the rollback
before any health decision is taken.

The mirror image is a promotion this program wrote to the block and then failed to write to the
record. It has the same shape, and the two are told apart by which slot the block calls active:
if it is the candidate, the promotion happened and the record catches up.

### What the checks are

The check runs before `multi-user.target` and reads, in order: the slot on the kernel command
line matches the slot the state expects, `/etc/enable-ai/os-version` is readable, `/` is mounted
read-only, and `/boot/efi`, `/state` and `/library` are in the mount table. The mount table
matters rather than the directory, for the reason in
[Failed data mounts](#failed-data-mounts-must-reach-the-health-check).

Step 4 of the boot flow also lists model and content metadata being readable and the required
local services starting. Those are not checked yet, because the services they cover -- the model
supervisor, the content index, the local API -- are not in this image. They are checks waiting on
their subjects, not oversights, and a hub that passes today's set has proved less than the design
asks for.

Then one of three things happens:

| Outcome | State written | Exit |
|---|---|---|
| Healthy, and the booted slot is the candidate | candidate promoted to active, `boot_candidate` cleared | 0 |
| Unhealthy, and the booted slot is the candidate | candidate marked bad, previous good slot kept active, then reboot | 1 |
| Unhealthy, and the booted slot is active with no candidate | nothing | 1 |

The third row is the disk-fault case decided in
[Failed data mounts](#failed-data-mounts-must-reach-the-health-check): there is nothing to roll
back to, rebooting would not help, so the unit fails and leaves the hub running for an operator
to diagnose.

### The two writes

The record goes first, then the environment block. Only one of those can realistically fail: the
`state` partition is mounted read-write, and the ESP is mounted read-only, so the block write is
bracketed by `mount -o remount,rw /boot/efi` and a remount back to `ro`. Writing the record first
means a failed block write leaves a hub whose bootloader state is one boot behind its audit trail
-- and the audit trail says what was attempted. The other order would leave no trace at all.

That failure is survivable rather than fatal because the whole path is idempotent. A promotion
whose block write failed is re-run on the next boot: GRUB still sees the candidate, still has an
attempt, boots it again, and the check promotes it again. If the ESP is genuinely unwritable the
attempt counter runs out and the hub returns to the previous good slot, which is the same safe
direction the bootloader's garbled-counter case takes.

The block is overwritten in place and never grown, exactly as GRUB does it. A block that is
missing or not 1024 bytes is reported rather than repaired: GRUB reads it before any of this runs,
so minting a fresh one here would hide a damaged ESP behind an apparently working boot.

The check runs on every boot, not only the first, because there is no way to know in advance which
boot is a candidate's. Most boots have nothing new to tell the bootloader, so the block is compared
before it is written and an identical one is left alone. That is the difference between opening a
read-write window on the ESP once per update and once per boot, and the transcript records which
happened: the `fresh-flash` row writes only the record.

### The interpreter

This is Python, so the image needs one. `python3-minimal` is not enough -- it ships no `json`,
and the slot state record is JSON:

```text
docker run --rm debian:bookworm sh -c 'apt-get update && \
  apt-get install -y --no-install-recommends python3-minimal && python3 -c "import json"'
ModuleNotFoundError: No module named 'json'
```

The build installs `python3`, which pulls `libpython3.11-stdlib`. The check imports nothing
beyond the standard library, so a hub needs no wheels and no network.

### What is proved

`make firstboot-health-proof` runs the installed program as a subprocess against a staged hub
tree -- a slot state record, a real 1024-byte environment block, a kernel command line, and a
`/proc/self/mountinfo` -- and records the state it leaves behind, including the tools it called.
The transcripts are
[`measurements/wp1-firstboot-health/firstboot-health.json`](../measurements/wp1-firstboot-health/firstboot-health.json)
and [`measurements/wp1-firstboot-health/firstboot-health.md`](../measurements/wp1-firstboot-health/firstboot-health.md):

| Scenario | Result |
|---|---|
| `fresh-flash` | empty `state` partition: the record is seeded from the template, the block is left alone, exit 0 |
| `healthy-update` | slot B promoted in both representations, exit 0 |
| `health-failure` | slot B marked bad, slot A kept active, ESP remounted, `reboot` called, exit 1 |
| `boot-failure` | the bootloader's own rollback mirrored into the record, slot A healthy, exit 0 |
| `data-mount-failure` | no candidate to roll back to: nothing written, nothing rebooted, exit 1 |

The state each scenario writes to disk is asserted in the test suite to equal the state
[`scripts/simulate_slot_rollback.py`](../scripts/simulate_slot_rollback.py) predicts for the same
scenario, and the environment block it writes is asserted to be the bytes
[`scripts/build_os_image_artifact.py`](../scripts/build_os_image_artifact.py) writes at build
time. The health check cannot import either of them on a hub, so those two pins are the only
thing standing between three copies of one state machine and silent drift.

What this does not prove: nothing here booted. The kernel command line and the mount table are
staged files rather than a running kernel's, and the remount and the reboot are recorded rather
than performed. It proves the promotion, the rollback, the mirror and both writes; it does not
prove that a bootloader ever reaches them.

One scenario no longer needs that caveat. `fresh-flash` has now run for real: on the 10 August
image the unit started on a booted hub, read the actual `/proc/cmdline` and
`/proc/self/mountinfo`, seeded the record from the template onto an empty `state` partition, and
left the environment block alone. See [Boot test results](#boot-test-results). The four
scenarios that need a candidate slot are still staged files.

## Boot Test Results

[`scripts/boot_test_os_image.py`](../scripts/boot_test_os_image.py) (`make os-image-boot-test`)
boots the image artifact under `qemu-system-aarch64 -machine virt` with edk2 UEFI firmware and
records the serial console. qemu runs against a qcow2 overlay, so the artifact keeps the
sha256 in its build record; the script refuses to run if it does not.

Given the console password, it also logs in at the prompt and asks the running hub fifteen
read-only questions. That step exists because a login prompt only proves something is asking:
the credential, the mounts and the health check's verdict are proved by answering it. The
password is passed as a file and never reaches the record; `login` does not echo it, so it is
not in the transcript either.

Thirteen of those questions were asked by the 11 August run recorded below. The last two ask
each getty for the ordering systemd resolved, and were added with the fix in
[The login prompt can beat the health check](#the-login-prompt-can-beat-the-health-check);
they have not been through a builder yet.

The recorded run was:

```text
make os-image-boot-test ROOT_PASSWORD_FILE=/run/enable-ai-root-password
```

With no `IMAGE=`, the image is the one the build record names, so a rebuild cannot be
boot-tested against the previous artifact by accident. The password is the plaintext behind the
hash the build was given; there is no default, and without it the run stops at the login prompt
and records that it did.

Evidence: [`measurements/wp1-os-image-boot-test/`](../measurements/wp1-os-image-boot-test/).

### The 11 August run: it boots

`enable-ai-hub-os-2026.08.11-arm64.img`, rebuilt from current source, reaches a login prompt in
under 40 seconds with no failed unit, in both modes:

| Stage | `as-built` | `grub-modules` |
|---|---|---|
| UEFI firmware, GRUB menu, kernel | reached | reached |
| Userspace, health unit, login prompt | reached | reached |
| Faults | none | none |
| Console login and checks | logged in, 13 of 13 | logged in, 13 of 13 |

`as-built` is the result that matters: the shipped `grub.cfg` now loads `part_gpt`/`ext2`
itself, so GRUB resolves `root_a`, computes its default entry as `slot_$selected`, and boots it.
The `grub-modules` mode has nothing left to isolate -- it is kept as the control that says so.

The 10 August artifact reached the same result. What is new in this one is that no part of the
image names the slot it is installed in; the `errors=remount-ro` on the `/` line below now
arrives through `rootflags=` on the kernel command line rather than through `/etc/fstab`, which
is [one root artifact, either slot](#one-root-artifact-either-slot).

What the console answered, from
[`serial-as-built.log`](../measurements/wp1-os-image-boot-test/serial-as-built.log):

```text
BOOT_IMAGE=/vmlinuz root=LABEL=root_a ro rootflags=errors=remount-ro quiet console=tty1 console=ttyAMA0,115200
/dev/vda2 /      ro,relatime,errors=remount-ro
/dev/vda1 /boot/efi ro,relatime,fmask=0022,...
/dev/vda4 /state rw,relatime
/dev/vda5 /library rw,relatime
running
enable-ai-firstboot-health[257]: run-health-checks: passed: every health check passed
enable-ai-firstboot-health[257]: health-check: passed: health check passed on the previous good slot a
enable-ai-firstboot-health[257]: write-slot-state: written: written to /state/enable-ai/slot-state.json
enable-ai-firstboot-health[257]: write-environment-block: unchanged: /boot/efi/grubenv already says this
```

The `systemctl --failed` line printed nothing, which is the point of including it. The full
console exchange, thirteen commands and their exit statuses, is in the transcript and in
[`boot-test.json`](../measurements/wp1-os-image-boot-test/boot-test.json).

Every claim in this document that needed a boot now has one, for the fresh-flash path:

- The bootloader selected a slot and booted it. `/proc/cmdline` says `root=LABEL=root_a`, and
  the menu's default was computed as `slot_$selected` rather than hardcoded. What this run does
  **not** prove is that `load_env` did anything: the config sets `active_slot=a`,
  `boot_candidate=` and both counters to zero before it reads the block, and a freshly built
  block says exactly that, so the boot is identical whether GRUB read it or silently did not.
  Discriminating the two needs a staged candidate, which is what the deferred boot-test rows in
  [`TASKS.md`](../TASKS.md) are for.
- All four filesystems mounted, root read-only, `state` and `library` read-write. This is what
  defects 2 and 3 broke.
- `systemctl is-system-running` says `running`, and `systemctl --failed` is empty. The `nofail`
  data mounts cost nothing on a hub where they succeed.
- The health check ran on the real kernel command line and the real mount table, passed, and
  wrote `/state/enable-ai/slot-state.json` -- `active: a`, `good.a: true`, no candidate. It left
  `/boot/efi/grubenv` alone because the block already said that, which is the read-only-ESP
  common case the check was written for.
- Root logged in at the serial console with the hash the build was given. The `$6$` field
  replaced debootstrap's `*`, and `login` accepted it.

What the emulated run still does not establish: qemu `virt` with edk2 is not a Raspberry Pi 5 or
an RK3588 board, neither of which boots through this firmware path. And a fresh flash is one row
of the [verification plan](#verification-plan). The three rows a fresh flash cannot reach -- an
update staged into slot B, a candidate that fails its health check, and a candidate that
exhausts its attempts -- are [staged candidate boot
tests](#staged-candidate-boot-tests) below, which is where the environment block this run could
not speak for is finally read.

### The 9 August run: four stacked defects

The first run, of `enable-ai-hub-os-2026.08.09-arm64.img`, found four defects stacked behind one
another. Each was only visible once the one before it was worked around. They are kept here
because they are what the fixes above are for.

| # | Defect | Where it stops |
|---|---|---|
| 1 | GRUB never loads `part_gpt`/`ext2`, so `search --label root_a` finds nothing | Bootloader. No kernel is ever loaded. |
| 2 | `/boot/efi` does not exist in the root slot | `boot-efi.mount` fails, taking `local-fs.target` with it |
| 3 | `/state` and `/library` do not exist in the shipped root slot | `state.mount` and `library.mount` fail |
| 4 | A failed mount drops to emergency mode, and the root account is locked | Unrecoverable: no rollback, and `sulogin` refuses the operator |

Defect 1 was what the `as-built` run hit, and it was fatal on its own: GRUB drew its menu, then
reported `no such device: root_a` and exhausted every entry. `grub-mkstandalone` embeds the
modules in `BOOTAA64.EFI` but does not activate them, and a GRUB command line confirmed it --
`ls` showed only `(hd0)` with no partitions, and after `insmod part_gpt` and `insmod ext2` the
identical `search --no-floppy --label root_a` resolved to `hd0,gpt2`. The build script now
writes those `insmod` lines into `grub.cfg`.

The `grub-modules` run loaded the two modules by hand and booted the same artifact past GRUB, so
defects 2-4 were what the image did once a kernel was running. The kernel started, the initramfs
mounted `root_a` read-only, systemd started -- and then all three data mounts failed because
their mount points were missing from the read-only root. The partitions themselves were correct:
`blkid` inside the guest listed all five with the expected labels, types and UUIDs.

Defect 3 was a discrepancy between the artifact and the source that built it. The committed
build script does create `/state` and `/library`, and `mkfs.ext4 -d` was measured inside the
guest to copy empty directories, so a rebuild from current source had to contain them; the
shipped image did not, which means it was not built from the committed script. `/boot/efi` was
genuinely missing from the script and has been added. The 10 August rebuild is what settled it:
the same three mounts now come up.

Defect 4 was the design finding rather than a build bug. A hub whose data partition fails to
mount does not roll back to the previous good slot -- it parks at an emergency prompt that
nobody can log into, which is the exact outcome the A/B design in this document exists to
prevent. The `Boot failure` and `Health failure` rollback triggers above assume a failure the
bootloader or the health check can observe; a failed `local-fs.target` is neither. The
decision that resolves it is [Failed data mounts](#failed-data-mounts-must-reach-the-health-check)
below. That decision keeps a data-mount failure out of emergency mode; it does not make an
emergency prompt reached some other way any more answerable, and the locked root account is the
half that does. [Local maintenance console](#local-maintenance-console) is that half. Both
halves are in the 10 August image; neither has been exercised by a boot that actually failed,
because no boot has failed since.

## Staged Candidate Boot Tests

The fresh flash proves the boot every hub does most often. It proves none of the others, and it
cannot even prove that GRUB reads its environment block: the config seeds `active_slot=a`,
`boot_candidate=` and both counters to zero before `load_env`, and a freshly built block holds
those same four values. A boot where `load_env` worked and a boot where it silently did not are
the same boot. Only a block that disagrees with the seed tells them apart, and only a staged
candidate produces one.

[`scripts/candidate_boot_test.py`](../scripts/candidate_boot_test.py)
(`make os-image-candidate-boot-test`) stages one and boots it. A scenario is a sequence of boots
over a single qcow2 overlay, because that is the point: what one boot writes to the ESP is what
the next boot reads. The image artifact itself is never written to, so its recorded sha256 stays
valid, and each boot ends with `poweroff` rather than a kill so the writes it made are on the
disk the next boot starts from.

The recorded run was:

```text
make os-image-candidate-boot-test ROOT_PASSWORD_FILE=/run/enable-ai-root-password \
  USB_IMAGE=.build/usb-update.img
```

Evidence:
[`measurements/wp1-os-image-candidate-boot-test/`](../measurements/wp1-os-image-candidate-boot-test/).

### How a candidate gets there

One scenario installs a real signed bundle with the hub's own update service; see
[the update service](#the-update-service) for what that is, and `usb-update` below for what it
showed. The other three stage the state an install leaves behind, without installing anything.

That is not laziness about the ones that stage. What those three test is what the bootloader and
the health check do once a candidate exists, and reaching that state through a 1.5 GiB verify
and write every time would make them slower without making them truer. One of them could not use
a real install at all: `candidate-exhausted` needs a slot with no kernel in it, which is the one
thing a working installer will never produce.

The state is staged by
[`scripts/stage_boot_candidate.py`](../scripts/stage_boot_candidate.py), typed into the guest
over the serial console and run there.

It is a fixture, and it is worth being plain about which half of the update flow it stands in
for. It verifies no signature and validates no bundle;
[`validate_update_bundle.py`](../scripts/validate_update_bundle.py) is what does that, and the
`Corrupt root image` row is proved there. What the fixture owns is the state write, and it does
that by importing `/usr/local/sbin/enable-ai-firstboot-health` off the running hub and calling
that file's own projection, so a staged candidate cannot drift from what the hub would write
itself. The test suite pins the block it produces byte-for-byte against the one
[`apply_update_bundle_to_image.py`](../scripts/apply_update_bundle_to_image.py) staged from a
real signed bundle.

The candidate root is a copy of the running slot, made from the console with `dd`, then
relabelled `root_b` and given a fresh filesystem UUID. Every staging command and its exit status
is in the transcript, and the guest is asked for the fixture's sha256 before it is run.

### What the runs showed

| Scenario | Boots | Claims | Elapsed |
|---|---|---|---|
| `usb-update` | install, installed | 9 of 9 | 131s |
| `candidate-promoted` | stage, candidate, promoted | 18 of 18 | 122s |
| `candidate-health-failure` | stage, candidate, rolled-back | 14 of 14 | 134s |
| `candidate-exhausted` | stage, attempt-1, attempt-2, fell-through | 14 of 14 | 84s |

`usb-update`. A second disk carrying a FAT32 filesystem is attached -- `vdb`, labelled
`EAIUPDATE` -- and the operator's command is the only thing that touches the hub:

```text
enable-ai-update --from-usb --architecture arm64
```

It took 94 seconds to hash 1.5 GiB, verify two signatures against the key in the image, write
the artifact into `/dev/vda3`, relabel it and stage the candidate. Its own report names every
step: `found`, `passed`, `passed`, `written`, `written`, `written`, `written`, `installed`, and
finally `installed-waiting-for-reboot`. Nothing rebooted the hub; the test did, which is the
division of labour the service is written for.

The boot after that has the stick detached, and comes up on `root=LABEL=root_b` running from
`/dev/vda3` with no failed unit. The health check promotes it -- `active: b`, both slots good,
`last_update.status: promoted` against the bundle id the stick carried. And
`/library/enable-ai/boot-test-marker`, written before the update was installed, still reads
`installed-before-the-update`: that is the `Library preservation` row, checked across a real
promotion rather than argued from the partition layout.

`candidate-promoted`. The staging boot copies slot A into slot B and writes
`boot_candidate=b`, `attempts_b=2`. The next boot comes up on `root=LABEL=root_b`, running from
`/dev/vda3`, with no failed unit; the health check promotes it -- `active: b`, candidate cleared,
both slots good, `last_update.status: promoted` -- and writes the promotion back to the
environment block. The boot after that comes up on slot B as the *active* slot with no candidate
staged, and the health check finds the block already correct.

`candidate-health-failure`. The same staging, with `/etc/enable-ai/os-version` removed from the
candidate root so `run_checks` has one thing it cannot answer. GRUB selects slot B. The health
unit fails, the console says so, and the kernel logs `reboot: Restarting system` -- the hub
rebooted itself, unasked. The boot after that is back on slot A, with the candidate marked bad,
the update recorded as `rolled-back`, and no candidate left in the environment block.

`candidate-exhausted`. The candidate is staged into slot B without copying anything into it, so
the slot GRUB is about to select is the empty filesystem the build made. Two boots reach
`Booting 'Enable AI Hub OS root B'` and then `error: file '/boot/vmlinuz-6.1.0-50-arm64' not
found`; no kernel ever starts. The third boot goes to slot A.

### What this proves that the fresh flash could not

**GRUB reads the environment block.** Every boot with a candidate staged selected the slot B
entry, and said so on the console: `Booting 'Enable AI Hub OS root B'`. Slot B is not reachable
from the config's seeds -- they say `active_slot=a` and no candidate -- so the only way
`set default="slot_$selected"` can name `slot_b` is `load_env` having read a block that said so.
This is the claim the 10 August run explicitly could not make.

**The attempt is charged before the kernel starts, and it survives the boot.** The exhausted
scenario spends two boots that never reach a kernel, and lands on slot A on the third. If
`save_env` had not persisted the decrement, the counter would have read `2` on every boot and the
candidate would have been selected forever. The counter is read back as `attempts_b=0` from the
booted hub afterwards.

**The bootloader can roll back on its own.** After the attempts ran out, the environment block
read `boot_candidate=` and `attempts_b=0`, and the health check on that boot reported
`write-environment-block: unchanged` -- it found the block already saying what it would have
written. Userspace did not clear the candidate; it arrived to find it already cleared. That is
boot-flow step 7, executed.

**Userspace mirrors a decision it did not make.** The same boot's report carries an
`exhaust-boot-attempts` event and marks slot B bad, which is `reconcile()` doing what it was
written for against a hub rather than a temporary directory.

**A candidate is promoted, and a bad one is not.** Both halves of `record_health` now have a
boot behind them: a promotion that moved `active` to the slot the bootloader selected, and a
failure that marked it bad and rebooted.

**The whole update path runs on the hub.** Build a bundle, sign it, put it on a stick, plug it
in, run one command, reboot: the slot the hub is now running is one it verified and installed
itself. Nothing in `usb-update` was staged by hand.

### The login prompt can beat the health check

Staging a candidate found this, by failing to stage one.

`enable-ai-firstboot-health.service` is ordered `Before=multi-user.target`. That orders it
before the target is *reached*; it does not order it before the other units that target wants,
and the getty is one of them. So the login prompt can appear -- and an operator can log in and
start work -- while the health check is still deciding whether the slot they are logged into is
any good.

The boot test walked straight into it. The two scenarios that copy a slot spend half a minute
doing so, which is long enough that the health check has always finished before they write
anything. The scenario that copies nothing types its first command immediately, and hit this:

```text
File "/usr/local/sbin/enable-ai-firstboot-health", line 422, in write_json
    os.rename(temporary, path)
FileNotFoundError: [Errno 2] No such file or directory:
  '/state/enable-ai/slot-state.json.new' -> '/state/enable-ai/slot-state.json'
```

Both writers build their temporary file from the same name, `slot-state.json.new`, so with two
of them in flight one rename moves the file and the other finds its own source already gone.
The record still ended up correct here, which is the part that should not be reassuring: the
same race with the writes the other way round loses the staged candidate instead, and nothing
would have said so.

The boot test now waits for `systemctl is-system-running --wait` before it stages, which is the
right fix for a test -- it is not the hub's problem that a test was fast. The hub's half is two
changes, and both are in the image now.

**The login prompt waits for the verdict.** The ordering goes on the getty, not on the health
check, because the health check side has the same trap waiting: `Before=getty.target` would
order it before the target and not before the gettys wanted by it, which is the bug one step
sideways. The build writes a drop-in on each getty template instead:

```text
/etc/systemd/system/getty@.service.d/10-after-enable-ai-firstboot-health.conf
/etc/systemd/system/serial-getty@.service.d/10-after-enable-ai-firstboot-health.conf

[Unit]
After=enable-ai-firstboot-health.service
```

Templates, so neither file names a device -- `serial-getty@` covers whatever instance
`systemd-getty-generator` invents from `console=`, on a board this image has never seen, and
`getty@` covers the screen and `autovt@` with it. `After=` and not `Requires=`: a health check
that *fails* must still leave a console to find out why, and one that hangs holds the prompt
for the oneshot's start timeout and then lets the getty through anyway. A console that arrives
late beats a console that lies about which slot it is on.

The booted hub is asked to confirm it, once per getty, rather than being taken at its word:

```text
systemctl show -p After serial-getty@ttyAMA0 | grep -q enable-ai
systemctl show -p After getty@tty1 | grep -q enable-ai
```

`show -p After` is the ordering systemd resolved -- drop-in and generator included -- not the
text of a unit file. Those are the fourteenth and fifteenth console checks; the recorded run
above predates them.

**Two writers cannot pick the same temporary name.** `write_json` builds its temporary from the
pid of the process holding it, `slot-state.json.new.257` rather than `slot-state.json.new`, and
unlinks it if the write or the rename fails. A pid is unique among the processes alive at once,
which is exactly the set that can collide; one process writes these sequentially, so it needs
nothing finer. `stage_boot_candidate.py` and the update service import this function rather than
reimplementing it, so all three writers moved together.

The ordering makes the collision unreachable through the console, and the naming makes it
harmless if some later service finds another way to it. Neither is sufficient on its own: an
operator is not the only thing that can hold a second writer, and a getty that starts too early
is a problem even on a hub where nothing writes.

### One root artifact, either slot

The first candidate boot test found a defect in the shipped root artifact, and this is the fix.

The image used to name its own root slot in `/etc/fstab`:

```text
LABEL=root_a / ext4 ro,errors=remount-ro 0 1
```

An update writes the same `root.img` into whichever slot is inactive, so that line makes one
built artifact correct in slot A and wrong in slot B: a hub that booted `root_b` would be told
to mount `root_a` as `/`. The first candidate boot test worked around it by editing the copy
before staging it, which is what a per-slot build would have had to do.

There is no entry for `/` now. An fstab line has to name a device, and every name this image
could give the root slot is a slot name; the kernel command line already carries the one the
bootloader chose, so `/` comes from the mount table systemd inherits from the initramfs. What
the fstab entry did carry, and would otherwise have been dropped in silence, moves to the same
place:

```text
linux /vmlinuz root=LABEL=root_b ro rootflags=errors=remount-ro quiet console=tty1 console=ttyAMA0,115200
```

`rootflags=` is on all four kernel lines -- two slots, each with a symlink entry and a filename
fallback -- and the booted hub is asked for `findmnt -o OPTIONS /` so the option is read back
from the mount table rather than assumed from the config.

One thing about a root artifact is still per-slot, and has to be: the filesystem label. That is
not in the image's contents but in its superblock, so it is set on the slot rather than built
into the bytes. In the candidate boot test the clone step sets it with `e2label`; a real
installer writing `root.img` into the inactive slot owns the same step.

What proves the fix is the absence of a command. The candidate boot test's clone step no longer
edits the copy at all -- it relabels the filesystem and stages it -- and the copy boots, mounts
and is promoted. The transcript records `grep -c root_ /run/candidate/etc/fstab` answering `0`
before the boot that used it.

### What it still does not prove

Every one of these boots is qemu `virt` with edk2 firmware, which is neither a Raspberry Pi 5 nor
an RK3588 board, and neither of those boots through this firmware path. The A/B logic is now
exercised end to end at the boot layer; the boards are not.

Nor is any of it an update the hub installed. The state was staged by a fixture over the console,
because `enable-ai-update --from-usb` does not exist yet. What is proved is everything after the
install: the bootloader's selection, its attempt accounting, its own rollback, and the health
check's verdict on the slot it selected.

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
check reads `/proc/self/mountinfo` instead, and asks whether `/boot/efi`, `/state` and `/library`
appear in it as mount points. The same table says whether `/` is mounted read-only, which is the
other thing step 4 has to know and which no directory test can answer either.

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

That console is built in [Local maintenance console](#local-maintenance-console) below. Until
that slice the image shipped with no root password and no getty on the console it boots on, so
the login this row promises did not exist, and any boot that did still divert to
`emergency.target` -- for a reason other than a data mount -- was as unrecoverable as the boot
test found it.

Both halves of this are in the build script but not in any artifact yet. The `nofail` mounts are
proved by reading `/etc/fstab`, and the mount-table check is proved by the transcripts in
[Userspace A/B implementation](#userspace-ab-implementation) -- its `data-mount-failure` row is
the second row of the table above and its `health-failure` row is the first. Neither is proved by
a boot; the rebuilt image still has to start before the `Health failure` row of the verification
plan can move.

## Local Maintenance Console

Every degraded outcome this document describes ends by handing the hub to a person. The
disk-fault row above leaves a failed health unit for an operator to diagnose; defect 4 of the
boot test parks at an emergency prompt. Both assume a login, and the image had none: `getty.target`
started nothing on the console the hub boots on, and debootstrap leaves `root:*:` in
`/etc/shadow`, which is not a hash, so `sulogin` answered the emergency prompt with *"the root
account is locked"* and `login` would have refused a getty the same way.

The console is three things, and all three have to be present or the other two are decoration.

### A console the kernel and systemd agree on

Every menu entry now ends with the same argument pair:

```text
linux /vmlinuz root=LABEL=root_a ro quiet console=tty1 console=ttyAMA0,115200
```

`tty1` comes first so a hub with a keyboard and a screen still sees kernel messages there. The
serial device comes last because the last `console=` owns `/dev/console`, and that is what
`systemd-getty-generator` reads to decide where to put a `serial-getty`. A headless hub, a hub
whose screen is dead, and the qemu boot test all reach the same login through it.

The device name is architecture-dependent -- `ttyAMA0` on arm64, `ttyS0` on x86-64 -- so
`grub_config()` now takes the architecture rather than assuming one. An architecture with no
entry in the table is refused rather than defaulted, because a wrong device name produces a
kernel that boots and a console that never speaks.

These are the qemu `virt` and PC serial names. A Raspberry Pi 5 or an RK3588 board does not boot
through this firmware path at all, so its console argument is part of that board's bring-up, not
proved here.

### A getty on the screen

Debian ships `getty.target.wants/getty-static.service`, which starts `tty2`-`tty6` and skips
`tty1`; the preset that would enable `getty@tty1` never runs inside a debootstrap chroot. The
build writes the symlink `systemctl enable getty@tty1.service` writes:

```text
/etc/systemd/system/getty.target.wants/getty@tty1.service -> /lib/systemd/system/getty@.service
```

The serial half deliberately gets no symlink. `console=` already causes the generator to
instantiate the right unit, and hardcoding a device here would add a permanently failing unit on
every board whose serial port is named something else.

### A credential

`--root-password-hash-file` (or `--root-password-hash`) is required for a real build. There is no
default and no fallback: an image nobody can log into is the defect this section exists to
remove, so a build that was not given a credential fails before `debootstrap` starts rather than
producing one.

```text
sudo python3 scripts/build_os_image_artifact.py \
  --version 2026.08.09 \
  --architecture arm64 \
  --root-password-hash-file /run/enable-ai-root-hash \
  --output-dir dist \
  --work-dir .build/os-image-arm64
```

The hash is generated offline, on the builder, by whoever flashes the hub:

```text
openssl passwd -6                                  # sha512crypt, $6$
mkpasswd -m yescrypt                               # yescrypt, $y$, from the whois package
```

macOS ships LibreSSL as `/usr/bin/openssl`, whose `passwd` has no `-6`. On a Mac either use a
real OpenSSL or generate the hash where the image is built:

```text
docker run --rm -it debian:bookworm sh -c 'apt-get update -qq && apt-get install -y -qq whois && mkpasswd -m yescrypt'
```

Only those two schemes are accepted. The value is checked before it is written, and a plaintext
password is refused by name: `/etc/shadow` would accept the string, the build would succeed, the
image would look configured, and the console would reject every password the operator typed --
the same unreachable console, only harder to diagnose. A value containing `:` or whitespace is
refused for the blunter reason that it would corrupt the record.

The file form is the one to use. It keeps the hash out of shell history and out of `ps` on a
shared builder. The hash never reaches the build record either; what is recorded is that a
credential was set and which scheme hashed it:

```json
"console": {
  "kernel_arguments": "console=tty1 console=ttyAMA0,115200",
  "root_login": "root-password-set",
  "root_password_hash_scheme": "$6$",
  "serial_baud": 115200,
  "serial_device": "ttyAMA0",
  "virtual_terminal_getty": "getty@tty1.service"
}
```

The credential is written by editing root's field in `/etc/shadow` directly rather than by
running `usermod` in the chroot. That is the same choice the environment block made against
`grub-editenv`: the substitution is the part that has to be right, and doing it as a field
replacement means the test suite checks the exact bytes on a machine with no Debian on it.

### What this deliberately does not do

**No operator account.** Root is the only account with a password. A `sudo`-capable operator
account would need `useradd` and `sudo` in the chroot, neither of which is in the `minbase`
variant, and root is what both failure paths actually need: `sulogin` accepts nothing else at an
emergency prompt.

**No passwordless escape hatch.** systemd's `SYSTEMD_SULOGIN_FORCE=1` would drop anyone at the
console into a root shell with no password. It would make the emergency prompt reachable and make
the credential above pointless, so it is not set.

**The password cannot be changed on the hub.** `/etc/shadow` is in the read-only root slot, so
`passwd` will fail on a running hub. Rotating the credential means a new image or an update
bundle -- a consequence of the immutable root, not of this section. A hub whose credential must
be rotated in place is a change to the image layout, not a change to the console.

### What the console proves

The bytes, not a boot. The shadow substitution, the refusals, the getty symlink and the console
arguments are all asserted in
[`tests/test_os_image_artifact.py`](../tests/test_os_image_artifact.py). Adding the console
arguments changed the generated `grub.cfg`, which retires the GRUB check recorded under
[Bootloader A/B implementation](#bootloader-ab-implementation), so that check was re-run against
GRUB 2.06 on the new config and `grub-script-check` exited 0 again.

The shadow line is checked against the library that will read it, not only against the test
suite. The field the build writes was handed to Debian bookworm's own `libcrypt`, which is what
`login` and `sulogin` verify a password through:

```text
field                    = $6$enableai$9ugOGIfppVMA0F0xfkSrrHe8...
accepts correct password : True
rejects wrong password   : False
debootstrap * would match: False
```

The same check passes for a `$y$` yescrypt hash from `mkpasswd`. The last line is the defect
this replaces: the `*` debootstrap leaves behind matches no password at all, which is why the
boot test's emergency prompt had nothing to accept.

It has now been logged into. On the 10 August image the boot test answered the prompt as `root`,
`login` accepted the password behind the `$6$` field, and the shell that came back ran the
thirteen console checks recorded in [Boot test results](#boot-test-results). That is the getty
half. `sulogin` at an emergency prompt reads the same `/etc/shadow` field through the same
`libcrypt`, and no boot has reached an emergency prompt since the credential existed, so that
half is inference from a shared mechanism rather than a second measurement.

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
- `USB update` and `Healthy update` are proved at the boot layer, under emulation, by the
  `usb-update` scenario in [Staged candidate boot tests](#staged-candidate-boot-tests). A signed
  bundle on removable media is verified and installed by the hub's own
  [update service](#the-update-service), and the boot after it -- with the media detached --
  runs and promotes what was installed.
- `Boot failure` and `Health failure` are proved at the boot layer too, by the three
  `candidate-*` scenarios: a candidate that fails its health check is marked bad and reboots the
  hub onto the previous good slot, and a candidate that never reaches a kernel spends both
  attempts until the bootloader returns to slot A on its own. Those three stage the state an
  install leaves behind rather than installing one, for the reasons in
  [how a candidate gets there](#how-a-candidate-gets-there).
- `Library preservation` is checked across the real promotion: a file written to `/library`
  before the update is read back after it, on the slot the update installed.
- Those three rows are also simulated at the slot state-machine layer by
  [`scripts/simulate_slot_rollback.py`](../scripts/simulate_slot_rollback.py), and exercised at
  the userspace layer by
  [`scripts/hub_firstboot_health.py`](../scripts/hub_firstboot_health.py), which is the code the
  hub runs rather than a model of it; see
  [Userspace A/B implementation](#userspace-ab-implementation). The bootloader layer is
  [Bootloader A/B implementation](#bootloader-ab-implementation): checked against real GRUB, and
  now executed down both candidate branches.
- `Fresh flash` passed end to end under emulation first. The 10 August image boots to slot A,
  the root is read-only, the data partitions mount, no unit fails, and the health check marks
  slot A good from a booted hub rather than from a staged tree. It has not passed on hub
  hardware, which is what the row finally asks for.
- Every row that ends with a person at the hub -- a failed candidate to diagnose, a disk fault
  with nothing to roll back to -- now has a console to end at, and the boot test has logged into
  it. What that console is, and what about it is checked, is
  [Local maintenance console](#local-maintenance-console).
- Every row is now proved at the boot layer under emulation, except `Corrupt root image`, which
  is proved at the install layer where it belongs -- a bundle that fails verification never
  reaches a boot. What no row has is a run on hub hardware, which is what the plan actually
  asks for and what [`TASKS.md`](../TASKS.md) still carries. The runs are recorded in
  [Boot test results](#boot-test-results) and
  [Staged candidate boot tests](#staged-candidate-boot-tests).
