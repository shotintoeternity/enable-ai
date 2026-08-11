# Tasks

Living task list for the implementation work behind [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Now

Everything here can be picked up today, on a development machine, with no hardware this project
does not already have.

### The product UI

The thing a reader actually touches, and the row furthest from being true today. It is first
here because it is what the rest is for, not because it can be finished first: a browser
interface has nothing to answer with until the API under it is on the hub.

- [ ] WP5: The product UI — a browser interface the hub serves to devices on its own network.
      [`docs/CLIENT.md`](docs/CLIENT.md) says there is no browser application yet, and
      `enable-ai-client` is a terminal shell rather than something to hand a reader. Done when a
      phone with no internet connection, joined to the hub's network, can open a page and ask a
      question, receive an answer with citations it can open and read, browse the library, and
      play a Piper voice answer — with the whole interface served from the hub, no CDN and no
      web font fetched from anywhere. The parts that do not wait on the hub can start now,
      against the retrieval and grounded-answer paths `tools/` already has on a workstation.

### Making the hub serve something

Nothing in the image serves anything yet. A booted hub carries a kernel, systemd, Python, the
first-boot health check and the update service; the five other entries in the
[Service Set](docs/OS_IMAGE.md#service-set) do not exist. These are in dependency order — the
API has nothing to retrieve until the library is on the hub, and the UI above has nothing to
talk to until the API is.

- [ ] WP1/WP2: Put a model service and the OpenAI-compatible API into the image. `tools/` has a
      working selector and admission path, and `docs/REQUEST_MODES.md` has the request contract,
      but the build installs none of it and the image has no llama.cpp. Until something serves,
      the rollback trigger "required services fail before the first health mark" has no services
      to observe, and the health check's step 4 list stays prose. Done when a booted hub answers
      a `/v1/chat/completions` request over the local network, the boot test proves it from the
      console, and the health check fails a slot whose model service does not start.
- [ ] WP3: Build one real Project Gutenberg content pack, replacing the two-file demo pack in
      `examples/content-packs/demo-public-domain`. Done when a script selects and fetches a
      titled set, records per-title provenance and licence in the manifest that
      [`docs/CONTENT_PACKS.md`](docs/CONTENT_PACKS.md) requires, builds the index, and the pack's
      byte size, build time and index size are recorded as measurements. One question has to be
      answered on the way: [`docs/RETRIEVAL.md`](docs/RETRIEVAL.md) cites line spans in plain
      text, and Gutenberg ships EPUB and HTML, so either the pack normalises to text at build
      time or the citation format grows a second kind. Decide it and record why.
- [ ] WP3: Decide what the hub does for encyclopaedia content: a Kiwix ZIM snapshot or a
      writable MediaWiki. [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) names ZIM archives, and
      the two are not the same product. A ZIM is a read-only snapshot that costs nothing to run
      and needs article-URL citations that the retrieval path does not have. MediaWiki is a PHP
      and database service a site can write to, which is a real feature — local knowledge
      authored on site, surviving without a network — and a much heavier runtime to justify on a
      Pi 5, with a backup story on `/library` that nothing else needs. Done when the decision is
      recorded with its reasoning and the retrieval path for the chosen one is implemented
      against a real archive rather than a fixture.
- [ ] WP1/WP3: Get a real content pack onto a hub. Building a pack on a workstation and having a
      hub carry one are different problems, and the current partition layout cannot hold the
      answer: `/library` is 512 MiB, against roughly 75,000 Gutenberg books and a Wikipedia ZIM
      measured in tens of gigabytes. Done when the layout is revisited against real content
      sizes — including whether `/library` belongs on the same disk at all — and there is a
      command that installs a pack onto `/library` from removable media with the signature and
      hash verification the update path already has.

## Blocked on hardware

The hardware these captures are waiting on, and what each purchase unblocks, is listed in
[`TOBUY.md`](TOBUY.md).

- [ ] WP2: Capture a real Tesla P40 Hub B probe, replace the constructed fixture, and record
      JSONL benchmark rows.
- [ ] WP2: Capture a real Instinct MI50 Hub B probe on the chosen runtime path, replace the
      constructed fixture, and record JSONL benchmark rows.
- [ ] WP2: Capture a real RK3588 Hub A probe, replace the constructed fixture, and record
      JSONL benchmark rows.
- [ ] WP2: Capture a real Raspberry Pi 5 Hub A probe, replace the constructed fixture, and
      record JSONL benchmark rows.
- [ ] WP2: Regenerate [`docs/TARGET_BENCHMARKS.md`](docs/TARGET_BENCHMARKS.md) after each real
      target run with `make target-benchmark-doc` so the table distinguishes measured rows from
      constructed rows.
- [ ] WP4: Run the LoRa text-tier proof across two real radios instead of the local spool
      fixture.
- [ ] WP4: Run the data-tier sync proof across an intentionally interrupted real network link.
- [ ] WP1: Boot the image on real hub hardware. The emulated run proves the image is internally
      consistent; qemu `virt` with edk2 is neither a Raspberry Pi 5 nor an RK3588 board, and
      neither boots through that firmware path. Each board's console argument and boot chain is
      part of its own bring-up.

## Blocked on a second machine

- [ ] WP6: Produce one full reproducibility proof packet from a clean checkout on a second
      machine.

## Completed: runtime, library and client notes

- [x] WP2: Hardware probe and backend selector.
- [x] WP2: First local end-to-end llama.cpp/Metal measurement on the development machine.
- [x] WP2: Repeatable benchmark harness that records selection, machine state and timings.
- [x] WP2: Clean AWS x86_64 CPU-only control run.
- [x] WP2: Target-hardware benchmark table for P40, MI50, RK3588, Pi 5 and CPU-only x86.
- [x] WP2: Decide how runtime admission should handle low available memory.
- [x] WP2: Target benchmark capture validator so real hardware rows cannot be counted from
      constructed probes
      ([`scripts/validate_benchmark_capture.py`](scripts/validate_benchmark_capture.py),
      `make benchmark-capture-validate`).
- [x] WP2: Per-target benchmark capture command plan for replacing constructed fixtures with
      real probes and measured JSONL rows
      ([`scripts/target_benchmark_capture_plan.py`](scripts/target_benchmark_capture_plan.py),
      `make target-benchmark-capture-plan`).
- [x] WP2: Target benchmark capture status command that reports which real hardware captures
      remain open and validates measured rows before they count
      ([`scripts/target_benchmark_capture_status.py`](scripts/target_benchmark_capture_status.py),
      `make target-benchmark-capture-status`).

- [x] WP3: Content-pack manifest format with upstream licence records.
- [x] WP3: Minimal local index over one ZIM or ebook fixture.
- [x] WP3: Retrieval response path that returns citations a reader can open.
- [x] WP3: Grounded answer request path over retrieved local citations.
- [x] WP3: Harden retrieval with stopword filtering, overlapping chunks and a second fixture.
- [x] WP3: Add no-source-found response path that refuses model generation.
- [x] WP3: Default text-to-speech decision: select a reviewed Piper voice and record a
      repeatable local benchmark.

- [x] WP5: First concrete client device class install notes for Android/Termux
      ([`docs/CLIENT_ANDROID_TERMUX.md`](docs/CLIENT_ANDROID_TERMUX.md)).
- [x] WP5: Second concrete client device class install notes for Linux laptops
      ([`docs/CLIENT_LINUX_LAPTOP.md`](docs/CLIENT_LINUX_LAPTOP.md)).

## Completed: OS image, mesh, client and reproducibility

- [x] WP1: Minimal Debian image plan with A/B rollback design
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md)).
- [x] WP1: First ARM64 Debian image artifact from [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md),
      built with [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)
      and recorded in [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json)
      with command log [`measurements/wp1-os-image-arm64/build.log`](measurements/wp1-os-image-arm64/build.log).
- [x] WP1: USB update package format and signature verification path
      ([`docs/UPDATE_BUNDLES.md`](docs/UPDATE_BUNDLES.md),
      [`scripts/validate_update_bundle.py`](scripts/validate_update_bundle.py)).
- [x] WP1: Apply a signed USB update bundle to a local image and record the command log
      ([`scripts/apply_update_bundle_to_image.py`](scripts/apply_update_bundle_to_image.py),
      `make usb-update-image-apply`,
      `measurements/wp1-usb-update-local-image/apply-log.json`).
- [x] WP1: Bootloader half of the A/B design: a `root_b` menu entry, `grubenv` candidate
      selection from the ESP, and the attempt-counter decrement charged before the kernel
      starts, with the environment block projected from the same slot state record the
      installer writes
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#bootloader-ab-implementation),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)).
- [x] WP1: Userspace half of the A/B design: the first-boot health check promotes the slot the
      bootloader selected, marks a failed candidate bad and reboots, mirrors a rollback the
      bootloader made on its own, and writes both the slot state record and the matching
      `grubenv` block; the USB installer stages both representations too
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#userspace-ab-implementation),
      [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py),
      [`scripts/firstboot_health_proof.py`](scripts/firstboot_health_proof.py),
      `make firstboot-health-proof`,
      [`measurements/wp1-firstboot-health/firstboot-health.md`](measurements/wp1-firstboot-health/firstboot-health.md)).
- [x] WP1: Make the local maintenance console reachable: `console=` arguments on every kernel
      line so the kernel and `systemd-getty-generator` agree where the console is, a
      `getty@tty1` on the screen the hub boots on, and a root credential the build must be given
      before it will run, so `sulogin` at an emergency prompt and `login` at a getty both have
      something to accept
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#local-maintenance-console),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      `make os-image-build ... ROOT_PASSWORD_HASH_FILE=/path`).
- [x] WP1: Decide what a failed `local-fs.target` should do: route it into the existing health
      check rather than add a rollback trigger. `/boot/efi`, `/state` and `/library` mount
      `nofail` so a mount failure no longer stops the boot, and the health check reads the
      mount table instead of testing for a directory
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#failed-data-mounts-must-reach-the-health-check),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py)).
- [x] WP1: Boot-test the ARM64 image artifact under qemu/UEFI and record the serial
      transcripts. The first run did not boot; four stacked defects are described in
      [`docs/OS_IMAGE.md`](docs/OS_IMAGE.md)
      ([`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py),
      `make os-image-boot-test`,
      [`measurements/wp1-os-image-boot-test/`](measurements/wp1-os-image-boot-test/)).
- [x] WP1: Rebuild the ARM64 image on a Linux builder from current source and boot it. The
      10 August artifact reaches a login prompt in under 40 seconds with no failed unit: GRUB
      loads its own partition modules and boots slot A from a computed default, all four
      filesystems mount, `enable-ai-firstboot-health.service` passes and writes
      `/state/enable-ai/slot-state.json`, and the boot test logs in as `root` with the
      credential the build was given and asks the running hub thirteen read-only questions
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#boot-test-results),
      [`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py),
      `make os-image-boot-test ROOT_PASSWORD_FILE=/path`,
      [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json),
      [`measurements/wp1-os-image-boot-test/`](measurements/wp1-os-image-boot-test/)).
- [x] WP1: Install a candidate on the hub instead of staging one. `enable-ai-update --from-usb`
      exists and runs on the hub: it finds a bundle on media that is not the disk the hub boots
      from, verifies every hash and signature against a key installed at build time, writes the
      root artifact into the inactive slot, relabels it before anything can select it, and
      stages the candidate in both representations. The bundle it installs is made and signed by
      `build_update_bundle.py`. Proved end to end under emulation, with the stick unplugged
      before the candidate boots, and a file written to `/library` first to show a promotion
      does not take the library with it
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#the-update-service),
      [`scripts/hub_update_service.py`](scripts/hub_update_service.py),
      [`scripts/build_update_bundle.py`](scripts/build_update_bundle.py),
      `make update-bundle-build`,
      `make os-image-candidate-boot-test ... USB_IMAGE=/path SCENARIO=usb-update`,
      [`measurements/wp1-os-image-candidate-boot-test/`](measurements/wp1-os-image-candidate-boot-test/)).
- [x] WP1: One root artifact, either slot. The image no longer names its own root slot in
      `/etc/fstab`; the root filesystem's mount options travel on the kernel command line as
      `rootflags=`, on all four kernel lines, and `/` comes from the mount table the initramfs
      hands over. Proved by absence: the candidate boot test copies slot A into slot B, sets the
      filesystem label and edits nothing, and the copy boots, mounts with `errors=remount-ro`
      and is promoted
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#one-root-artifact-either-slot),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      [`measurements/wp1-os-image-arm64/build-record.json`](measurements/wp1-os-image-arm64/build-record.json)).
- [x] WP1: Boot-test the rows the fresh-flash boot did not reach. Three scenarios, ten boots,
      46 claims, all passing: an update staged into slot B boots and is promoted; a candidate
      that fails its health check is marked bad and reboots the hub onto the previous good slot;
      and a candidate that never reaches a kernel spends both attempts, one per boot, until the
      bootloader clears it and returns to slot A with no userspace involved. The last of those
      is what finally proves GRUB reads the `grubenv` block: slot B is unreachable from the
      config's own seeds, so a boot that starts it is a boot where `load_env` worked. The
      candidate state is staged by a fixture, not by an update service the image does not carry
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#staged-candidate-boot-tests),
      [`scripts/candidate_boot_test.py`](scripts/candidate_boot_test.py),
      [`scripts/stage_boot_candidate.py`](scripts/stage_boot_candidate.py),
      `make os-image-candidate-boot-test ROOT_PASSWORD_FILE=/path`,
      [`measurements/wp1-os-image-candidate-boot-test/`](measurements/wp1-os-image-candidate-boot-test/)).
- [x] WP1: Close the window between the login prompt and the health check's verdict. The build
      writes an `After=enable-ai-firstboot-health.service` drop-in on both getty templates, so
      no login prompt — screen or serial, on any board — appears before the slot has a verdict;
      the ordering is on the getty side because `Before=getty.target` on the health check would
      have repeated the same defect one step sideways. `write_json` builds its temporary from
      the writing process's pid and unlinks it on failure, so two writers cannot pick the same
      name, and the update service and the candidate stager import that function rather than
      reimplementing it. The booted hub is asked for the ordering systemd resolved, once per
      getty, as the fourteenth and fifteenth console checks
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md#the-login-prompt-can-beat-the-health-check),
      [`scripts/build_os_image_artifact.py`](scripts/build_os_image_artifact.py),
      [`scripts/hub_firstboot_health.py`](scripts/hub_firstboot_health.py),
      [`scripts/boot_test_os_image.py`](scripts/boot_test_os_image.py)). The two new console
      checks have not been through a builder run yet.
- [x] WP1: Local A/B slot state machine and rollback simulation covering promotion, health
      failure and exhausted boot attempts, with the staged state pinned byte-identical to the
      state the USB installer writes
      ([`scripts/simulate_slot_rollback.py`](scripts/simulate_slot_rollback.py),
      `make slot-rollback-simulate`,
      `measurements/wp1-ab-rollback-simulation/rollback-simulation.json`).
- [x] WP5: User-selectable Quick / Think / Deep Think request modes with admission feedback.
- [x] WP4: Store-and-forward sync design for intermittent links
      ([`docs/SYNC.md`](docs/SYNC.md)).
- [x] WP4: LoRa text-tier proof of concept
      ([`docs/LORA_TEXT.md`](docs/LORA_TEXT.md),
      `enable-ai-mesh lora-enqueue`, `make lora-text-demo`).
- [x] WP4: Local data-tier store-and-forward sync proof
      ([`docs/SYNC.md`](docs/SYNC.md),
      `enable-ai-mesh data-pull`, `make data-sync-demo`).
- [x] WP4: Real-radio and interrupted-link field capture command plans
      ([`scripts/mesh_hardware_capture_plan.py`](scripts/mesh_hardware_capture_plan.py),
      `make mesh-hardware-capture-plan SCENARIO=lora-text`,
      `make mesh-hardware-capture-plan SCENARIO=data-sync`).
- [x] WP4: Field capture evidence validator for the real LoRa and interrupted data-link runs
      ([`scripts/validate_mesh_hardware_capture.py`](scripts/validate_mesh_hardware_capture.py),
      `make mesh-hardware-capture-validate`).
- [x] WP5: Offline-first client shell against the OpenAI-compatible hub endpoint
      ([`docs/CLIENT.md`](docs/CLIENT.md), `enable-ai-client`, `make client-shell-demo`).
- [x] WP6: Third-party build checklist and reproducibility proof
      ([`docs/REPRODUCIBLE_BUILDS.md`](docs/REPRODUCIBLE_BUILDS.md),
      [`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py)).
- [x] WP6: Reproducibility proof validator requires the full checklist and verifies cited
      evidence files when a proof root is supplied
      ([`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py)).
- [x] WP6: Second-machine reproducibility proof capture plan with fixed evidence paths and
      proof template
      ([`scripts/reproducibility_proof_capture_plan.py`](scripts/reproducibility_proof_capture_plan.py),
      `make reproducibility-proof-capture-plan`).

## Done Criteria

- A task is done only when the repo contains the artifact, command or measurement needed for
  someone else to verify it.
- Measurements must identify hardware, backend, model file, model hash, command line, machine
  state, and whether the number was taken on real hardware or a constructed fixture.
- Design targets stay labelled as targets until this project has reproduced them.
