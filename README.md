# The Village Well

*Renamed from Enable AI on 7 December 2026. Commands, packages and file names still say
`enable-ai`; only the name people see has changed.*

Offline AI, books, and communications for the people the cloud does not reach.

Website: [villagewellproject.org](https://villagewellproject.org)

One inexpensive hub per site — assembled from retired office hardware — runs a capable
open-weights language model locally, carries an offline library of books, courses, and
reference material, and serves both over a local mesh to devices people already own.

No connectivity. No accounts. No subscription. No data leaving the site.

## Scope

As of 7 December 2026 the project is five things: identify the reader's language, run a small
or large model depending on the hardware, carry books, films and music, let people upload
files, and do it through an interface simple enough for someone who has never used a phone.
A shared chat room for people on the same box was added on 24 December 2026.
The mesh, the terminal client, request admission modes, update bundles, reproducible-build
proofs and HTTPS are **parked**: the code and the notes below remain, and nobody is working on
them. The current list is at the top of [`TASKS.md`](TASKS.md).

## Status

**Early implementation.** Local proof slices now exist across detection, retrieval, request
admission, mesh sync, the client shell, update validation, TTS selection, and reproducibility
proofs. The inference path has been run end to end on a development machine and on a disposable
AWS CPU-only VM. **Nothing has been measured on target hardware and nothing has been
deployed.**

What runs today is `enable-ai-detect`: hardware probing and automatic llama.cpp backend
selection, the core of [WP2](docs/ROADMAP.md#wp2--inference-runtime-and-backend-matrix). It
reports what it chose *and why it rejected everything else*, which is the part that matters
when a hub makes the wrong choice somewhere nobody can reach it.
`scripts/validate_benchmark_capture.py` is the guardrail for the remaining WP2 hardware work:
before a target run enters the table, it checks that the probe is real rather than
constructed and that the JSONL rows carry the full benchmark case set, model hash, server
command, selector decision and machine state. `scripts/target_benchmark_capture_plan.py`
prints the target-specific command sequence for the P40, MI50, RK3588 and Pi 5 runs.

```
make test                    # 573 tests, no dependencies beyond pytest
make detect                  # what this machine would run
make matrix                  # what every machine in the supported matrix would run
make benchmark-plan          # print benchmark cases without contacting a model
make target-benchmark-capture-plan TARGET=p40 MODEL_FILE=/path/model.gguf
make benchmark-capture-validate PROBE=/path BENCHMARK=/path
make target-benchmark-table  # print the WP2 target benchmark table
make target-benchmark-doc    # rewrite docs/TARGET_BENCHMARKS.md from benchmark rows
make request-admission-demo  # Quick / Think / Deep Think admission feedback
make lora-text-demo          # local LoRa text queue and handoff proof
make data-sync-demo          # local interrupted data-tier bundle exchange proof
make mesh-hardware-capture-plan SCENARIO=lora-text
make mesh-hardware-capture-validate PLAN=/path/plan.json
make client-shell-demo       # local offline-first client queue proof
make gutenberg-pack          # build the twelve-title Project Gutenberg pack
make gutenberg-catalogue     # every work Gutenberg has, searchable, in 29 MB
make gutenberg-fetch MIRROR=/path LIMIT=1000   # texts from a mirror, in parallel, resumable
make web-ui-serve            # serve the reader interface on this machine's network
make web-external-origin-check  # fail if anything the hub serves reaches the internet
make reader-path-measure     # count what a reader must read, on every page, in twelve languages
make reader-path-check       # fail a page that has grown past what a reader was measured to get through
make os-image-plan VERSION=2026.08.09 ARCH=arm64
make usb-update-image-apply IMAGE=/path BUNDLE=/path ARCH=arm64 LOG=/path
make slot-rollback-simulate SCENARIO=health-failure
make firstboot-health-proof     # run the on-hub first-boot health check against a staged hub
make reproducibility-proof-capture-plan
make reproducibility-proof-validate PROOF=/path ROOT=/path
```

On 6 August the model it selects was served for the first time: `llama-server` on Metal, one
Apache-2.0 GGUF, loopback only, no network. On 7 August the harness was repeated on AWS for a
clean x86_64 CPU-only control run. The detector's choice and the runtime's own behaviour
agreed in both cases. Every number and every caveat is in
[`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md) — including that the machine was busy enough to
change the answer by 2×, which is a finding rather than an apology.

The first WP5 runtime/client contract now exists as `enable-ai-runtime admit`: it takes the
selected backend/model tier plus current memory and queue state, then returns whether a Quick,
Think or Deep Think request is admitted, downgraded, or rejected before generation starts.
The policy and demo command are in [`docs/REQUEST_MODES.md`](docs/REQUEST_MODES.md).

The first WP4 mesh/sync contract now exists as [`docs/SYNC.md`](docs/SYNC.md): content and
update bundles are split into hashed blocks, kept in a filesystem spool, resumed by requesting
only missing blocks, and kept separate from the LoRa text-message queue. `enable-ai-mesh`
now has two local WP4 proofs: the LoRa text-tier queue in [`docs/LORA_TEXT.md`](docs/LORA_TEXT.md)
and a filesystem data-tier bundle exchange in [`docs/SYNC.md`](docs/SYNC.md), runnable with
`make data-sync-demo`. `scripts/mesh_hardware_capture_plan.py` prints the field runbooks and
evidence paths for the real LoRa radio and interrupted data-link captures, and
`scripts/validate_mesh_hardware_capture.py` checks the saved field evidence before either run
can be counted. Neither path has crossed real mesh hardware yet.

The first WP5 client shell now exists as `enable-ai-client`, documented in
[`docs/CLIENT.md`](docs/CLIENT.md). It queues prompts to local disk before contacting the hub,
syncs them to an OpenAI-compatible `/v1/chat/completions` endpoint, retries failed sends, and
keeps partial streamed answers when a link drops mid-response. It is a portable shell, not
the final Android/e-ink/Kobo/Kindle app. The first concrete device install notes are for
Android phones and Android e-ink readers running Termux, in
[`docs/CLIENT_ANDROID_TERMUX.md`](docs/CLIENT_ANDROID_TERMUX.md). The second are for Linux
laptops and desktops, in [`docs/CLIENT_LINUX_LAPTOP.md`](docs/CLIENT_LINUX_LAPTOP.md).

The library is real now. `make gutenberg-pack` fetches twelve public-domain books from Project
Gutenberg, strips the boilerplate, records provenance and licence per title and builds the
index; the selection, the format decision and the licence reasoning are in
[`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md#project-gutenberg-packs). `make
gutenberg-catalogue` puts **every one of the 79,134 works Gutenberg has** on the hub as a 29 MB
searchable directory, and the reader view marks which of them the hub can actually open.

Real content found what a two-file fixture could not. Search was quadratic in chunk count — 67
seconds per query, now 1.5 ms. The index was 5.6× the size of the corpus and was loaded into
memory per query; it is now SQLite with FTS5, opened rather than loaded, at 0.70× and 34 MB
resident across 219,462 chunks. Bulk fetching moved to an rsync mirror, because Gutenberg's
robot policy forbids automated access to its website. All of it is in
[`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md#the-first-real-content-pack).

The first WP5 reader interface now exists too, in `tools/enable_ai_web` and documented in
[`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md): whole pages rendered on the hub, no
framework, serving a front page built around asking, the library and a reading view that
keeps the line numbers citations are written against. The hub
also answers the connectivity probe every phone sends on joining a network, so a network with
no internet opens the library by itself instead of only warning that something is wrong.
`scripts/validate_no_external_origins.py` fails CI if anything the hub serves would be
fetched from somewhere else. `make web-ui-serve` serves the pages on this machine's network.
They have been read in a desktop browser and never on a phone, and the access point they are
meant to be reached through does not exist yet.

The first WP6 reproducibility path now exists as [`docs/REPRODUCIBLE_BUILDS.md`](docs/REPRODUCIBLE_BUILDS.md)
and `scripts/validate_reproducibility_proof.py`: a third-party builder checklist plus a
machine-checkable proof packet for source commits, command logs, artifact hashes, hub smoke
tests and upstream status. `scripts/reproducibility_proof_capture_plan.py` prints the
second-machine runbook and evidence paths for producing that packet. It is the evidence
format and capture plan, not a completed independent build.

WP1 now has a concrete image build command in
[`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py). The current ARM64
Debian/UEFI/A-B disk image artifact was built locally as
`dist/enable-ai-hub-os-2026.08.11-arm64.img` with SHA-256
`c8762986ef4422a0b34c09aee463ca090020a4c14606f5dd555cee307c13ba88`. The image is ignored
build output, but the build record and command log are committed in
[`measurements/wp1-os-image-arm64/`](measurements/wp1-os-image-arm64/). It boots: under
qemu/UEFI it starts slot A, mounts all four filesystems, passes its first-boot health check,
and accepts a root login at the serial console. The transcripts are in
[`measurements/wp1-os-image-boot-test/`](measurements/wp1-os-image-boot-test/); nothing has run
on hub hardware yet. The first signed USB update install-stage proof is recorded in
[`measurements/wp1-usb-update-local-image/apply-log.json`](measurements/wp1-usb-update-local-image/apply-log.json).
`scripts/simulate_slot_rollback.py` makes the A/B boot flow executable — staging a candidate,
charging a boot attempt before each boot, promoting a healthy candidate, and returning to the
previous good slot when the candidate fails its health check or never reaches it — with
transcripts in [`measurements/wp1-ab-rollback-simulation/`](measurements/wp1-ab-rollback-simulation/).
That is the rollback decision logic, not a booted image.

Both halves of that flow are now implemented rather than simulated. The generated `grub.cfg`
selects a candidate from a GRUB environment block and charges its attempt before the kernel
starts, and [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py) — installed
into the image as `/usr/local/sbin/enable-ai-firstboot-health` — promotes the slot that passes
its health check, rolls back the one that does not, and writes both the slot state record and
the bootloader's copy of it. Transcripts from running that program against a staged hub are in
[`measurements/wp1-firstboot-health/`](measurements/wp1-firstboot-health/).

Both halves have now been booted, too. With a candidate staged into slot B, the bootloader
selects it and the health check promotes it; a candidate that cannot answer a health check is
marked bad and the hub reboots itself onto the previous good slot; and a candidate that never
reaches a kernel spends both its attempts, one per boot, until the bootloader clears it and
returns to slot A with no userspace involved. That last one is also what finally proves GRUB
reads its environment block at all — on a fresh image the block agrees with the config's own
fallbacks, so the boot looks identical whether it was read or not. Ten boots across three
scenarios, with transcripts, are in
[`measurements/wp1-os-image-candidate-boot-test/`](measurements/wp1-os-image-candidate-boot-test/).

Booting the candidate rows found a defect in the artifact itself: the image named its own root
slot in `/etc/fstab`, so the same bytes installed into the other slot would have told systemd to
mount the slot the hub did not boot. Nothing in the image names a slot now — the root
filesystem's mount options travel on the kernel command line instead — so one built artifact is
correct in either slot, and the candidate boot test proves it by copying slot A into slot B,
relabelling the filesystem, and changing nothing else.

The hub now installs its own updates. `enable-ai-update --from-usb`
([`scripts/hub_update_service.py`](scripts/hub_update_service.py), installed into the image)
finds a signed bundle on media that is not the disk the hub boots from, verifies every hash and
signature against a key baked in at build time, streams the root artifact into the inactive
slot, relabels that slot before anything can select it, and stages the candidate for the
bootloader. It does not reboot: that decision belongs to the person standing at the hub.
[`scripts/build_update_bundle.py`](scripts/build_update_bundle.py) is what makes and signs a
bundle in the first place. The whole path — build, sign, install, reboot, promote — has now run
end to end under emulation, with a file written to `/library` first to show that a promotion
does not take the library with it.

The hub also has a local maintenance console now, which every degraded outcome in the design
had been quietly assuming: `console=` arguments on each kernel line so the kernel and systemd
agree where it is, a `getty@tty1` for a hub with a screen, and a root credential the build must
be given before it will run — without which `sulogin` at an emergency prompt refuses the
operator, as the first boot test recorded. The rebuilt image has now been logged into: the boot
test answers the prompt as `root` and asks the running hub what mounted, what failed and what
the health check decided.

Four things the code has already changed in this specification, all by contradicting it:

- **The RK3588 NPU is not usable.** llama.cpp has no upstream RKNPU backend, and reaching the
  NPU through Rockchip's own stack costs the one-GGUF-everywhere property the whole
  distribution model rests on. Earlier versions of these documents claimed otherwise.
- **The Instinct MI50 does not run on ROCm.** AMD dropped its `gfx906` target after ROCm 5.7
  and removed it in 6.4, so a stock ROCm will not drive one of the cheapest 16 GB cards on the
  second-hand market. It runs on Vulkan.
- **"Tokens per second" does not mean what these documents used it to mean.** Qwen3 can spend
  substantial hidden work reasoning before answering, and the AWS CPU control took 156 seconds
  for one thinking response at almost the same token rate as direct answers. Thinking stays,
  but it becomes an explicit user-selected mode with visible cost.
- **Nothing in the selector can see that a machine is already full.** It sizes the model from
  total RAM. Serving the 8B on a laptop with 11 GB already swapped out ran at a third of the
  expected speed — exactly the failure a hub cannot diagnose from the field.

None of the four is visible from a specification. That is the argument for writing the code
early, and for running it before the hardware arrives rather than after.

**What is still only a specification:** the architecture, the hardware tiers and the delivery
plan in [`docs/`](docs/). No hub has been assembled. **Every performance figure in these
documents remains a design target drawn from published third-party work, not a measurement we
have reproduced** — the one exception is `docs/MEASUREMENTS.md`, which covers a development Mac
and no target hardware — and all but one of the fixtures the detector is tested against are
constructed from published specifications rather than captured from machines we own. Both are
labelled as such where they appear.

This is stated up front because the alternative is worse. A reader can evaluate a
specification honestly labelled as one; a reader who discovers halfway through that the
benchmarks were aspirational stops reading.

The remaining project work is tracked in [`docs/ROADMAP.md`](docs/ROADMAP.md).

## The problem

Access to capable AI is now a determinant of educational and economic opportunity, and it is
distributed exactly opposite to need. Every mainstream assistant requires continuous
broadband, a recent device, an account, and money. That excludes rural and low-income
communities, refugee and displacement settings, disaster zones where infrastructure has
failed, schools on metered satellite links, and anyone whose threat model makes sending
queries to a foreign company unacceptable.

Three things recently converged to make the alternative buildable:

- Open-weights models in the 2–9B parameter range now handle tutoring, translation,
  summarisation, and coding assistance at a quality that was frontier-class in 2023.
- Inference runtimes matured to where one quantised model file runs on an NPU, a five-year-old
  GPU, or a CPU with no acceleration at all.
- The second-hand market is saturated with accelerators carrying 12–32 GB of memory at a
  fraction of the cost of new hardware.

The hardware became cheap enough to be donated rather than financed. That is a recent
condition, and it is why this is an integration project rather than a research one.

## How it works

**One hub per site does the computing.** A single-board computer, or a retired x86 office
machine with a second-hand GPU. It runs the model, holds the library, and serves both over the
local network.

**Clients are bought, not built.** Android e-ink readers, jailbroken Kobo and Kindle devices,
ordinary phones, laptops too slow for a modern browser. We design and manufacture no hardware.

**A mesh connects them.** Wi-Fi where it reaches, LoRa where it does not, and store-and-forward
routing so messages and content survive intermittent links.

**Answers cite the library.** The hub indexes its own content and serves it to the model as
retrieval context, so an answer points at a book or article on the hub that the reader can
open and check. This matters more than model size: a small model with a good library
outperforms a larger model guessing from memory, and it gives the user something to verify.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full design and
[`docs/HARDWARE.md`](docs/HARDWARE.md) for what to buy.

## Design principles

- **Offline is the default state, not a degraded mode.** Connectivity, when present, is a
  bonus used for content sync.
- **Old hardware is a first-class target.** If it has 8 GB of RAM it runs something useful.
- **No accounts, no telemetry, no per-seat cost.** A hub that is paid for is paid for.
- **Privacy is architecture, not policy.** Conversations stay on the hub. There is no server
  for a subpoena or a breach to reach.
- **Open source end to end** — so no deployment depends on us continuing to exist.
- **The community owns the hardware.** Deployments are led by a local partner organisation
  that owns the hub outright, chooses its content, and trains its own technicians.

## Repository layout

| Path | Contents |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design: hubs, runtime, library, retrieval, mesh, updates |
| [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md) | Minimal Debian image plan, A/B slot state, rollback, and USB update flow |
| [`docs/UPDATE_BUNDLES.md`](docs/UPDATE_BUNDLES.md) | OS update bundle manifest, USB layout, and signature validation path |
| [`docs/HARDWARE.md`](docs/HARDWARE.md) | Hub tiers, supported accelerators, client devices, what to buy |
| [`TOBUY.md`](TOBUY.md) | Procurement list for the hardware-blocked tasks, and what each purchase unblocks |
| [`FUNDING_BRIEF.md`](FUNDING_BRIEF.md) | One-page summary for funders: cost argument, feature status, work packages |
| [`PARTNER_BRIEF.md`](PARTNER_BRIEF.md) | One-page summary for organisations who would own and run a hub |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | The six work packages, in delivery order |
| [`docs/LICENSING.md`](docs/LICENSING.md) | Licence per component, and the test one must pass to ship by default |
| [`docs/TTS.md`](docs/TTS.md) | Default Piper voice decision, per-voice licence check and benchmark |
| [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md) | Content-pack manifest format and required upstream licence records |
| [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md) | Minimal local index and openable citation response path |
| [`content-packs/`](content-packs/) | Pack definitions: which titles a pack carries, and why each one |
| [`docs/SYNC.md`](docs/SYNC.md) | Store-and-forward sync design for intermittent hub links |
| [`docs/LORA_TEXT.md`](docs/LORA_TEXT.md) | Local LoRa text queue proof of concept |
| [`docs/WEB_INTERFACE.md`](docs/WEB_INTERFACE.md) | What the reader-facing interface is made of, and what the hub answers a phone that joins it |
| [`docs/CLIENT.md`](docs/CLIENT.md) | Offline-first client shell and OpenAI-compatible hub sync |
| [`docs/CLIENT_ANDROID_TERMUX.md`](docs/CLIENT_ANDROID_TERMUX.md) | Android/Termux client install notes |
| [`docs/CLIENT_LINUX_LAPTOP.md`](docs/CLIENT_LINUX_LAPTOP.md) | Linux laptop client install notes |
| [`docs/REQUEST_MODES.md`](docs/REQUEST_MODES.md) | Quick / Think / Deep Think aliases, settings, and admission feedback |
| [`docs/REPRODUCIBLE_BUILDS.md`](docs/REPRODUCIBLE_BUILDS.md) | Third-party build checklist and proof-packet validation path |
| [`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md) | Numbers we recorded ourselves, and the conditions they were recorded under |
| [`docs/AWS_BENCHMARK.md`](docs/AWS_BENCHMARK.md) | Disposable EC2 runbook for the clean CPU-only control benchmark |
| [`scripts/validate_benchmark_capture.py`](scripts/validate_benchmark_capture.py) | WP2 validator for real probe plus benchmark JSONL captures |
| [`scripts/target_benchmark_capture_plan.py`](scripts/target_benchmark_capture_plan.py) | WP2 per-target command plan for replacing constructed fixtures with measured rows |
| [`scripts/mesh_hardware_capture_plan.py`](scripts/mesh_hardware_capture_plan.py) | WP4 field capture plans for the real LoRa and interrupted data-link runs |
| [`scripts/validate_mesh_hardware_capture.py`](scripts/validate_mesh_hardware_capture.py) | WP4 validator for saved real-radio and interrupted-link evidence |
| [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py) | WP1 Debian hub OS image build command and build-record writer |
| [`scripts/apply_update_bundle_to_image.py`](scripts/apply_update_bundle_to_image.py) | WP1 signed USB update apply proof for local images |
| [`scripts/validate_update_bundle.py`](scripts/validate_update_bundle.py) | Local validator for signed WP1 OS update bundles |
| [`scripts/simulate_slot_rollback.py`](scripts/simulate_slot_rollback.py) | WP1 A/B slot state machine and rollback decision simulation |
| [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py) | WP1 on-hub first-boot health check: promotion, rollback and both state writes |
| [`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py) | WP1 fresh-flash boot test: boots the image under qemu and logs into it |
| [`scripts/candidate_boot_test.py`](scripts/candidate_boot_test.py) | WP1 staged-candidate boot tests: promotion, health rollback and exhausted attempts |
| [`scripts/firstboot_health_proof.py`](scripts/firstboot_health_proof.py) | WP1 proof driver that runs the on-hub health check against a staged hub tree |
| [`scripts/reproducibility_proof_capture_plan.py`](scripts/reproducibility_proof_capture_plan.py) | WP6 second-machine runbook for producing an independent proof packet |
| [`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py) | Local validator for WP6 reproducibility proof packets |
| [`tools/enable_ai_detect`](tools/enable_ai_detect) | Hardware probe and backend selection — the working part of WP2 |
| [`tools/enable_ai_content`](tools/enable_ai_content) | Content-pack indexing, local citation retrieval, and grounded answer requests |
| [`tools/enable_ai_runtime`](tools/enable_ai_runtime) | Runtime request-mode admission and user-facing downgrade/reject decisions |
| [`tools/enable_ai_mesh`](tools/enable_ai_mesh) | Local LoRa text queue and data-tier bundle exchange proofs |
| [`tools/enable_ai_client`](tools/enable_ai_client) | Offline-first client queue against the hub chat endpoint |
| [`tests/fixtures`](tests/fixtures) | One probe result per supported machine, and what each selects |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to help, and what would help most right now |

## Licence

All first-party code, documentation, and hardware parts lists are released under the
[Apache License 2.0](LICENSE). Model weights and library content carry their own upstream
licences, recorded per content pack.

"Open source end to end" is a claim, so [`docs/LICENSING.md`](docs/LICENSING.md) checks it
per component: the test a component must pass to enter the default image, what each one is
licensed under, and what that test excluded. It excluded two models we had listed, and it
found that our text-to-speech engine had relicensed underneath us. [`docs/TTS.md`](docs/TTS.md)
records the corrected decision: Piper is the runtime, but only the reviewed
`en_US-ljspeech-medium` voice enters the default image.

## Built on

This project adds a layer to an existing commons rather than replacing any of it:
[llama.cpp](https://github.com/ggml-org/llama.cpp) for inference,
[Kiwix](https://kiwix.org) for offline archives,
[Meshtastic](https://meshtastic.org) and
[batman-adv](https://www.open-mesh.org/projects/batman-adv) for the mesh,
[Debian](https://www.debian.org) underneath,
plus Project Gutenberg, Standard Ebooks, Kolibri, and PhET for content.

Where a fix belongs upstream, it goes upstream.
