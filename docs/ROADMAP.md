# Roadmap

Six work packages, in rough delivery order. The repository now contains local proof slices
across the packages, while the deployment, target-hardware and independent-build milestones
remain open. See [`TASKS.md`](../TASKS.md) for the active task list.

Effort estimates are in person-days and assume a small team. They exist to make the plan
falsifiable, not because the numbers are precise.

## WP1 — Hub OS image (15 days)

A minimal Debian-based immutable image with A/B partitions, so an update that fails to boot
rolls back on the next boot without a technician present. Delta update packaging, and a
USB-stick update path treated as a first-class channel rather than a fallback. Signed images
with published signatures.

**Partly done.** [`OS_IMAGE.md`](OS_IMAGE.md) records the first implementation-level plan:
partition layout, immutable root slots, slot state, boot health checks, rollback triggers, and
the USB update handoff. `scripts/build_os_image_artifact.py` has produced the first local
ARM64 Debian UEFI disk image artifact, checksum and GPT layout verified.
`scripts/apply_update_bundle_to_image.py` has applied a signed USB update bundle to a local
image fixture and recorded the install command log. `scripts/simulate_slot_rollback.py` turns
the A/B boot flow into executable logic and records transcripts for promotion, health failure
and exhausted boot attempts, which is the decision layer rather than the boot layer.

`scripts/boot_test_os_image.py` has now boot-tested the image under qemu, and **the image does
not boot**. GRUB never activates the modules it needs, so `search --label root_a` fails before
any kernel loads. Loading those modules by hand gets the same artifact to a running kernel and
to systemd, where all three data mounts fail because their mount points are missing from the
read-only root, and the system parks in an emergency shell with the root account locked rather
than rolling back. Three of the four defects are now fixed in the build script; the artifact
needs a rebuild on a Linux host to carry the fixes. The fourth was a design gap rather than a
build bug, and is now decided: the data mounts are `nofail`, so a mount failure no longer stops
the boot and instead fails the health check, which is a rollback trigger the design already
had. Findings and serial transcripts are in [`OS_IMAGE.md`](OS_IMAGE.md) and
`measurements/wp1-os-image-boot-test/`.

The build script also now generates the bootloader half of the A/B design rather than one
static `root_a` entry: a menu entry per slot, candidate selection from a GRUB environment block
on the ESP, and the attempt-counter decrement charged before the kernel starts, so an update
that never reaches its health check rolls back with no userspace involved.

The userspace half is now written too. `scripts/hub_firstboot_health.py` is installed verbatim
into the image and is what decides whether the slot GRUB selected earned the right to keep
running: it promotes a healthy candidate, marks a failed one bad and reboots, records a rollback
the bootloader made on its own, and writes both the slot state record and the matching GRUB
environment block. `scripts/apply_update_bundle_to_image.py` now stages both representations
too, because a candidate the bootloader does not know about is not staged at all. Transcripts
from running the real program against a staged hub are in
`measurements/wp1-firstboot-health/`.

The image also has a reachable local maintenance console, which every degraded outcome in the
design assumed and none of them had: `console=` arguments on each kernel line, a `getty@tty1`
for a hub with a screen, and a root credential the build must be given before it will run. The
boot test's fourth defect was an emergency prompt with a locked root account; that half is now
answered. None of it has been booted.

**Done when:** a flashable image exists, an update can be applied from a USB stick, and a
deliberately corrupted update rolls back cleanly.

## WP2 — Inference runtime and backend matrix (25 days)

First-boot hardware detection and automatic backend selection across Vulkan, ROCm, CUDA and
pure CPU. Throughput validation across the supported accelerators.

**Partly done.** `tools/villagewell_detect` implements the detection and selection half, with a
test suite covering every machine in [`HARDWARE.md`](HARDWARE.md). It found two errors in this
specification on its first pass — the RK3588 NPU is not reachable from a GGUF, and the MI50
does not run on a stock ROCm — which is roughly the return one hopes for from writing the code
before the hardware arrives.

What remains is the half that needs hardware: running the benchmark harness on the supported
matrix, and publishing the measurements. The selector currently decides which backend to use
without any measured evidence that its choice is the fastest one on that machine. Until the
harness runs on that hardware, "selected automatically" is demonstrated and "selected
correctly" is not.

This is the largest package because it is the part of the project that is currently unverified.
The deliverable is not only working code but an honest benchmark table — tokens/sec per model
per backend, on hardware actually owned, with the purchase price of each machine beside it,
**including the results that undermine the design targets.**

**Done when:** one GGUF file runs unchanged across the matrix in [`HARDWARE.md`](HARDWARE.md),
selected automatically, with published measurements.

## WP3 — Library, retrieval and content packs (20 days)

Local indexing of ZIM archives, ebooks and course material. Retrieval served to the model as
context, with the cited source surfaced in the interface so a reader can open it. Content-pack
build tooling with per-pack upstream licence records.

Also carried the open text-to-speech question. The licence review on 6 August 2026 found Piper
relicensed to GPL-3.0 and pushed licensing down to per-voice `MODEL_CARD` files, so WP3
settled on Piper only with a reviewed default voice: `en_US-ljspeech-medium`. The voice
licence check and first CPU/ONNX benchmark are recorded in [`TTS.md`](TTS.md).

**Done when:** the toolchain produces a content pack, a model answer on the hub cites a
document the reader can open from that answer, and a default TTS voice exists that passes the
four conditions in `LICENSING.md`.

## WP4 — Mesh and sync (20 days)

Meshtastic/LoRa text tier, 802.11s/batman-adv data tier, store-and-forward delay-tolerant
routing, and opportunistic hub-to-hub sync of content and model updates.

**Partly done.** [`SYNC.md`](SYNC.md) records the store-and-forward design: bundle manifests,
content-addressed blocks, a filesystem spool, resumable peer exchange, LoRa text queues, and
the verification cases the first prototype must pass. [`LORA_TEXT.md`](LORA_TEXT.md) and
`villagewell-mesh` implement the first local LoRa text-tier proof: queue short text while
offline, mark it sent only after radio handoff, receive into an inbox, deduplicate by
`message_id`, and reject bulk payloads. `villagewell-mesh data-pull` adds the first local
data-tier proof: create bundle metadata, split payloads into hashed blocks, resume interrupted
pulls, carry partial bundles through a third hub, reject corrupt blocks, restart changed
manifests, and enforce kind policy before transfer. `scripts/mesh_hardware_capture_plan.py`
prints the field command plans and evidence paths for the real LoRa radio and interrupted
data-link captures. Neither path has crossed real mesh hardware yet.

**Done when:** two hubs sync a library over a deliberately intermittent link, resuming rather
than restarting, and a message crosses the LoRa tier to a client with no Wi-Fi.

## WP5 — Client application and device support (12 days)

An offline-first client against the hub's OpenAI-compatible endpoint, tuned for e-ink refresh
behaviour and links that drop mid-response. Documented install procedures per device class.

**Partly done.** [`REQUEST_MODES.md`](REQUEST_MODES.md) records the first client/runtime
contract: Quick, Think and Deep Think modes, stable model aliases, request settings, and
admission feedback. `villagewell-runtime admit` can be run against a saved hardware selection
and live memory/queue state to return an admitted, downgraded or rejected decision before a
generation starts.

[`CLIENT.md`](CLIENT.md) and `villagewell-client` add the first offline-first shell: prompts are
queued to local disk before hub contact, synced to an OpenAI-compatible chat-completions
endpoint, retried after failed sends, and partial streamed answers are kept when a link drops
mid-response.

[`CLIENT_ANDROID_TERMUX.md`](CLIENT_ANDROID_TERMUX.md) records the first concrete device
install path: a standard Android phone or Android e-ink reader running Termux from a source
checkout, with local queue verification and hub sync commands.

[`WEB_INTERFACE.md`](WEB_INTERFACE.md) and `tools/villagewell_web` add the half a reader
actually touches without installing anything: whole pages rendered on the hub, no framework
and nothing that needs JavaScript, serving a front page, the library and a reading view that
keeps the line numbers citations are written against. It also decides what the hub answers a
phone that joins a network with no internet, so joining opens the library rather than a
warning. It has been read in a desktop browser and never on a phone, and the access point it
is meant to be reached through is not in the image yet.

No hardware is designed at this tier.

**Done when:** the client works on at least three device classes — one Android e-ink reader,
one jailbroken device, one phone or laptop — each with install documentation someone else can
follow.

## WP6 — Documentation, reproducible builds, upstreaming (8 days)

Build instructions, parts lists, and deployment documentation complete enough that a third
party can build a hub without contacting us. Upstream contributions submitted to the projects
this work depends on.

**Partly done.** [`REPRODUCIBLE_BUILDS.md`](REPRODUCIBLE_BUILDS.md) defines the third-party
builder checklist and the `enable-ai/reproducibility-proof/1` packet that records source
commit, environment, commands, artifact hashes, hub smoke tests and upstream status.
`scripts/validate_reproducibility_proof.py` validates that packet and, when given a proof
directory, verifies artifact SHA-256 values. `scripts/reproducibility_proof_capture_plan.py`
prints the second-machine runbook and fixed evidence paths for producing the packet. No
independent builder has produced a working hub from this material yet, and no upstream patches
are recorded as merged.

**Done when:** someone outside the project builds a working hub from the published material,
and upstream patches are merged rather than merely proposed.

---

## What "done" means for the project

Not devices distributed. The measures that matter are:

- Weekly active users per hub at 6, 12 and 24 months
- Hubs still operational at 24 months **without our involvement**
- Partner technicians able to build the next hub themselves

A donated laptop programme ends when the grant does. A paid-for hub with an offline library
keeps working. Removing the recurring cost is what makes the access durable, so that is what
gets measured.
