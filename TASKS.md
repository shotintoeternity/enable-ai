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
- [ ] WP3: Harden retrieval with stopword filtering, overlapping chunks and a second fixture.
- [ ] WP3: Add no-source-found response path that refuses model generation.
- [ ] WP3: Default text-to-speech decision: resolve Piper licence restriction or benchmark
      Kokoro-82M as the replacement.

## Later

- [ ] WP1: Minimal Debian image plan with A/B rollback design.
- [ ] WP1: USB update package format and signature verification path.
- [ ] WP5: User-selectable Quick / Think / Deep Think request modes with admission feedback.
- [ ] WP4: Store-and-forward sync design for intermittent links.
- [ ] WP4: LoRa text-tier proof of concept.
- [ ] WP5: Offline-first client shell against the OpenAI-compatible hub endpoint.
- [ ] WP6: Third-party build checklist and reproducibility proof.

## Done Criteria

- A task is done only when the repo contains the artifact, command or measurement needed for
  someone else to verify it.
- Measurements must identify hardware, backend, model file, model hash, command line, machine
  state, and whether the number was taken on real hardware or a constructed fixture.
- Design targets stay labelled as targets until this project has reproduced them.
