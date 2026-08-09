# Tasks

Living task list for the implementation work behind [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Now

- [x] WP2: Hardware probe and backend selector.
- [x] WP2: First local end-to-end llama.cpp/Metal measurement on the development machine.
- [x] WP2: Repeatable benchmark harness that records selection, machine state and timings.
- [x] WP2: Clean AWS x86_64 CPU-only control run.
- [x] WP2: Target-hardware benchmark table for P40, MI50, RK3588, Pi 5 and CPU-only x86.
- [x] WP2: Decide how runtime admission should handle low available memory.

## Next

- [x] WP3: Content-pack manifest format with upstream licence records.
- [x] WP3: Minimal local index over one ZIM or ebook fixture.
- [x] WP3: Retrieval response path that returns citations a reader can open.
- [x] WP3: Grounded answer request path over retrieved local citations.
- [x] WP3: Harden retrieval with stopword filtering, overlapping chunks and a second fixture.
- [x] WP3: Add no-source-found response path that refuses model generation.
- [x] WP3: Default text-to-speech decision: select a reviewed Piper voice and record a
      repeatable local benchmark.

## Later

- [x] WP1: Minimal Debian image plan with A/B rollback design
      ([`docs/OS_IMAGE.md`](docs/OS_IMAGE.md)).
- [x] WP1: USB update package format and signature verification path
      ([`docs/UPDATE_BUNDLES.md`](docs/UPDATE_BUNDLES.md),
      [`scripts/validate_update_bundle.py`](scripts/validate_update_bundle.py)).
- [x] WP5: User-selectable Quick / Think / Deep Think request modes with admission feedback.
- [x] WP4: Store-and-forward sync design for intermittent links
      ([`docs/SYNC.md`](docs/SYNC.md)).
- [x] WP4: LoRa text-tier proof of concept
      ([`docs/LORA_TEXT.md`](docs/LORA_TEXT.md),
      `enable-ai-mesh lora-enqueue`, `make lora-text-demo`).
- [x] WP4: Local data-tier store-and-forward sync proof
      ([`docs/SYNC.md`](docs/SYNC.md),
      `enable-ai-mesh data-pull`, `make data-sync-demo`).
- [x] WP5: Offline-first client shell against the OpenAI-compatible hub endpoint
      ([`docs/CLIENT.md`](docs/CLIENT.md), `enable-ai-client`, `make client-shell-demo`).
- [x] WP6: Third-party build checklist and reproducibility proof
      ([`docs/REPRODUCIBLE_BUILDS.md`](docs/REPRODUCIBLE_BUILDS.md),
      [`scripts/validate_reproducibility_proof.py`](scripts/validate_reproducibility_proof.py)).

## Done Criteria

- A task is done only when the repo contains the artifact, command or measurement needed for
  someone else to verify it.
- Measurements must identify hardware, backend, model file, model hash, command line, machine
  state, and whether the number was taken on real hardware or a constructed fixture.
- Design targets stay labelled as targets until this project has reproduced them.
