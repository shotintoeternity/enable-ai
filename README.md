# Enable AI

Offline AI, books, and communications for the people the cloud does not reach.

One inexpensive hub per site — assembled from retired office hardware — runs a capable
open-weights language model locally, carries an offline library of books, courses, and
reference material, and serves both over a local mesh to devices people already own.

No connectivity. No accounts. No subscription. No data leaving the site.

## Status

**Pre-implementation.** There is no working code in this repository yet.

What exists today is the specification: the architecture, the hardware tiers, the runtime
strategy, and the delivery plan, all documented in [`docs/`](docs/). Nothing has been
assembled, nothing has been benchmarked, and nothing has been deployed. Every performance
figure in these documents is a design target drawn from published third-party work, not a
measurement we have reproduced.

This is stated up front because the alternative is worse. A reader can evaluate a
specification honestly labelled as one; a reader who discovers halfway through that the
benchmarks were aspirational stops reading.

Implementation is planned across six work packages — see [`docs/ROADMAP.md`](docs/ROADMAP.md).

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
| [`docs/HARDWARE.md`](docs/HARDWARE.md) | Hub tiers, supported accelerators, client devices, what to buy |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | The six work packages, in delivery order |
| [`docs/LICENSING.md`](docs/LICENSING.md) | Licence per component, and the test one must pass to ship by default |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to help, and what would help most right now |

## Licence

All first-party code, documentation, and hardware parts lists are released under the
[Apache License 2.0](LICENSE). Model weights and library content carry their own upstream
licences, recorded per content pack.

"Open source end to end" is a claim, so [`docs/LICENSING.md`](docs/LICENSING.md) checks it
per component: the test a component must pass to enter the default image, what each one is
licensed under, and what that test excluded. It excluded two models we had listed, and it
found that our text-to-speech engine had relicensed underneath us.

## Built on

This project adds a layer to an existing commons rather than replacing any of it:
[llama.cpp](https://github.com/ggml-org/llama.cpp) for inference,
[Kiwix](https://kiwix.org) for offline archives,
[Meshtastic](https://meshtastic.org) and
[batman-adv](https://www.open-mesh.org/projects/batman-adv) for the mesh,
[Debian](https://www.debian.org) underneath,
plus Project Gutenberg, Standard Ebooks, Kolibri, and PhET for content.

Where a fix belongs upstream, it goes upstream.
