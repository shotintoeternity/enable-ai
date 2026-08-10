# Funding Brief

Status as of 9 August 2026: outward-facing summary for funders and grantmakers. Every claim
here traces to a document in this repository, and the status of each feature is stated rather
than implied. Performance figures remain design targets until this project has measured them.
See [`docs/MEASUREMENTS.md`](docs/MEASUREMENTS.md) for what has actually been recorded.

## Offline AI, books and communications for the people the cloud does not reach

One inexpensive hub per site, assembled from retired office hardware, runs a capable
open-weights language model locally. It carries an offline library of books, courses and
reference material, and serves both over a local mesh to devices people already own.

No connectivity. No accounts. No subscription. No data leaving the site.

| | |
|---|---|
| Parts cost per hub | USD 180 to 600 |
| Recurring cost per site | USD 0 |
| Person-days to first release | 100 |
| License | Apache 2.0 for all first-party work |

## The Problem

Access to capable AI now determines educational and economic opportunity, and it is
distributed exactly opposite to need. Every mainstream assistant requires continuous broadband,
a recent device, an account, and money.

That excludes rural and low-income communities, refugee and displacement settings, disaster
zones where infrastructure has failed, schools on metered satellite links, and anyone whose
threat model makes sending queries to a foreign company unacceptable.

A donated laptop program ends when the grant does. A paid-for hub with an offline library
keeps working. Removing the recurring cost is what makes the access durable, so that is what
this project is built around.

## How It Works

**One hub does the computing.** A single-board computer, or a retired x86 office machine with a
second-hand GPU. It runs the model, holds the library, and serves both over the local network
on 15 to 25 W, which a 100 W solar panel and a 12 V battery can supply.

**Clients are bought, not built.** Android e-ink readers, jailbroken Kobo and Kindle devices,
ordinary phones, and laptops too slow for a modern browser. There is no device supply chain to
fund.

**A mesh connects them.** Wi-Fi where it reaches, LoRa radio where it does not, and
store-and-forward routing so messages and content survive links that drop.

**Answers cite the library.** The hub indexes its own content and serves it to the model, so an
answer points at a book or article the reader can open and check.

## Feature Ledger

Status is stated per feature. `Running` means proven in this repository today. `In progress`
means partly built, with the gap named. `Target` means designed and not yet demonstrated.

| Feature | Status |
|---|---|
| Automatic hardware detection and backend selection across CUDA, ROCm, Vulkan and CPU | Running |
| Offline library with citations a reader can open, refusing to generate when no source is found | Running |
| Quick / Think / Deep Think request modes, with admission decided before generation starts | Running |
| Signed update bundles delivered by USB stick, verified before anything is written | Running |
| Offline text-to-speech with a license-reviewed default voice | Running |
| Immutable OS with automatic A/B rollback | In progress. Image builds, update installs, rollback proven in simulation, not boot-tested |
| Store-and-forward sync between hubs that resumes rather than restarts | In progress. Proven locally, not across a real intermittent link |
| LoRa text tier for clients with no Wi-Fi | In progress. Proven locally, not across two real radios |
| Offline-first client application per device class | In progress. Two of three device classes documented |
| Builds any third party can reproduce | In progress. Proof format and validator exist, no independent build yet |
| One model file across every supported machine | Target. Selection logic works, throughput unproven |
| Published throughput on real target hardware | Target. Nothing measured on target hardware |

## What A Site Costs

| Tier | Built from | Parts cost | Serves |
|---|---|---|---|
| Hub A, single-board | Raspberry Pi 5 or RK3588 board, 1 to 2 TB NVMe, Wi-Fi 6 access point, external LoRa node, 12 V at 15 to 25 W | USD 180 to 320 | 5 to 15 clients |
| Hub B, refurbished accelerator | Retired office micro-tower plus a second-hand 16 to 24 GB accelerator | USD 250 to 600 | 30 to 60 clients |
| Clients | Phones, laptops and e-readers a household already owns | Zero marginal | per reader |

Accelerators are selected by memory capacity per dollar, not throughput, because the binding
constraint is whether the model fits at all. The second-hand market is saturated with 12 to
32 GB cards at a fraction of new prices. That is why the hardware can be donated rather than
financed, and why this is an integration project rather than a research one.

Full tier detail is in [`docs/HARDWARE.md`](docs/HARDWARE.md). The hardware still to be
purchased is in [`TOBUY.md`](TOBUY.md).

## What The Funding Buys

Six work packages, 100 person-days. The estimates assume a small team and exist to make the
plan falsifiable, not because the numbers are precise. Full detail is in
[`docs/ROADMAP.md`](docs/ROADMAP.md).

| Package | Days | Done when |
|---|---|---|
| Hub OS image | 15 | A flashable image exists, an update applies from a USB stick, and a deliberately corrupted update rolls back cleanly |
| Inference runtime and backend matrix | 25 | One model file runs unchanged across every supported machine, selected automatically, with published measurements |
| Library, retrieval and content packs | 20 | The toolchain produces a content pack, and an answer cites a document the reader can open |
| Mesh and sync | 20 | Two hubs sync a library over a deliberately intermittent link, and a message crosses the LoRa tier to a client with no Wi-Fi |
| Client and device support | 12 | The client works on three device classes, each with install documentation someone else can follow |
| Documentation and reproducible builds | 8 | Someone outside the project builds a working hub, and upstream patches are merged rather than proposed |

The largest package is the one that is currently unverified. That is deliberate. It is where
the risk sits.

## What Writing The Code Already Changed

The working code has contradicted this project's own specification four times. Each correction
is published rather than quietly patched.

- The RK3588 NPU is not usable. Reaching it costs the one-model-file-everywhere property the
  whole distribution model rests on. Earlier documents claimed otherwise.
- The Instinct MI50 does not run on ROCm. AMD dropped support for it, so one of the cheapest
  16 GB cards on the second-hand market needs a different path.
- "Tokens per second" was the wrong measure. A model can spend minutes reasoning before
  answering at the same token rate. Thinking stays, but as an explicit user choice with a
  visible cost.
- Nothing could see that a machine was already full. Serving a model on a busy laptop ran at a
  third of the expected speed, which is exactly the failure a hub cannot diagnose from the
  field.

## How Success Is Measured

Units shipped is the wrong measure, because hardware sitting in a cupboard satisfies it.

| Measure | Checked at |
|---|---|
| Weekly active users per hub | 6, 12 and 24 months |
| Hubs still operational without our involvement | 24 months |
| Partner technicians able to build the next hub themselves | Per deployment |

## Where The Project Stands Today

Working code exists across detection, retrieval, request admission, mesh sync, the client,
update validation, speech and reproducibility, covered by an automated test suite that runs on
every change. The model has been served end to end on a development machine and on a disposable
cloud VM.

No hub has been assembled, nothing has been measured on target hardware, and nothing has been
deployed. That is what this funding is for, and the measurements it produces will be published
whether or not they flatter the design.
