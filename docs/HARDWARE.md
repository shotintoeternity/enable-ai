# Hardware

**Status: specification.** No tier has been assembled or benchmarked. Prices are researched
targets and throughput figures are design expectations drawn from published third-party work —
not measurements taken on this hardware by this project.

Producing real, measured figures across this matrix — and publishing the unflattering ones —
is the largest work package on the roadmap. [`TOBUY.md`](../TOBUY.md) lists the hardware that
work is waiting on, in the order worth buying it.

## Principle

Buy retired hardware; design none. Select accelerators by **memory capacity per dollar**, not
by throughput, because the binding constraint is whether the model fits at all.

## Hub tiers

### Hub A — single-board

Entry-level site hub. Target 5–15 concurrent clients.

| | |
|---|---|
| Compute | Raspberry Pi 5 (8/16 GB), or Orange Pi 5 Plus / RK3588 (16–32 GB). Inference runs on the Cortex-A76 cores — **the RK3588 NPU is not used**, see below |
| Storage | 1–2 TB NVMe — the content library, not the model, sets this |
| Power | 12 V, 15–25 W under load; runs from a 100 W panel and a 12 V battery |
| Radios | Wi-Fi 6 AP, Ethernet, external Meshtastic node |
| Target parts cost | USD 180–320 |
| Design expectation | ~8–20 tokens/sec for a 4B model at Q4 — comfortable for turn-based tutoring, not for bulk generation |

### Hub B — refurbished accelerator

School or clinic hub. Target 30–60 concurrent clients, or one classroom at speed.

| | |
|---|---|
| Host | Any x86-64 small-form-factor office machine with AVX2 and a free PCIe x16 slot — the micro-tower fleet offices retire every three years |
| Accelerator | See the table below |
| RAM | 32 GB+ so larger models can be partially offloaded to CPU |
| Storage | 2–4 TB |
| Target parts cost | USD 250–600, largely second-hand |

This tier exists because it is the cheapest path to real capacity **and** because it consumes
e-waste rather than creating manufacturing demand.

### Bring your own

Any existing laptop or desktop with AVX2 or ARMv8 and 8 GB of RAM runs a 1–4B model on CPU at
reading speed, or acts as a client against a nearby hub. Many target sites already have donated
laptops sitting unused because they are too slow for a modern browser. They are not too slow
for this.

## Supported accelerators

Deliberately broad. The backend is selected automatically at first boot.

| Card | Memory | Backend | Notes |
|---|---|---|---|
| NVIDIA RTX 3060 | 12 GB | CUDA / Vulkan | Common, cheap, well supported |
| NVIDIA RTX 3090 | 24 GB | CUDA / Vulkan | Best capacity per dollar when available |
| NVIDIA Tesla P40 | 24 GB | CUDA / Vulkan | Needs a blower shroud and has no display output |
| NVIDIA Tesla P100 | 16 GB | CUDA / Vulkan | As above |
| AMD Radeon RX 6800 / 7900 | 16–24 GB | ROCm / Vulkan | |
| AMD Instinct MI50 | 16–32 GB | **Vulkan** by default | Highest memory per dollar; cooling is the constraint. ROCm dropped gfx906 — see below |
| Intel Arc A770 | 16 GB | Vulkan | |
| RK3588 | shared | **CPU** | The NPU is not usable from a GGUF — see below |
| Any AVX2 CPU | system RAM | CPU | The floor. Always works. |

Vulkan is the common denominator that keeps the affordable second-hand market in scope. Where
it underperforms a vendor stack, the project's job is to publish *by how much*.

Run `make matrix` for the full decision table, including the reason each backend was rejected
on each machine. Two of those rejections are worth stating here because they contradict what
the obvious assumption would be, and both were wrong in earlier versions of this document.

### The MI50 does not use ROCm

The Instinct MI50 is Vega 20, `gfx906`. ROCm 5.7 was its last fully supported release; 6.x
moved it to maintenance and 6.4 dropped it, so a current AMD-packaged ROCm will not run it
even when ROCm is installed and the card is enumerated. `villagewell-detect` checks the
installed runtime's target list rather than the vendor, and falls back to Vulkan for this card.

If a ROCm built for gfx906 is present — self-built or from a distro or community build — the
selector uses it. Whether that is actually faster than Vulkan here is unmeasured, and it is one
of the numbers WP2 owes.

This matters commercially rather than academically: the MI50 is one of the cheapest routes to
16 GB of accelerator memory on the second-hand market, which is exactly why this project
targets it.

### The RK3588 NPU is not used

The board advertises 6 TOPS and that is a large part of why people buy it. llama.cpp has no
upstream RKNPU backend. Rockchip's RKLLM stack does reach the NPU, but it needs weights
converted to `.rknn` and a separate runtime, which would cost the one-file-everywhere property
the whole distribution model depends on — a different model artifact, a different pipeline and
a different set of things to keep working, for one board.

So on RK3588 the model runs on the CPU cores, and the board earns its place on RAM, price and
power draw rather than on its accelerator. The detector reports the NPU as present and unused
with that reasoning attached, because a hub silently ignoring the accelerator on the board
looks like a bug until someone explains that it is a decision.

Revisit if an upstream backend lands.

## Client devices

Bought used or already owned. Nothing here is manufactured.

| Class | Examples | Notes |
|---|---|---|
| Android e-ink | Onyx Boox and similar | Runs a standard Android client; best reading experience |
| Jailbroken e-ink | Kobo, Kindle | KOReader-style software; cheapest per unit on the used market |
| Linux e-ink | PineNote | Where mainline Linux support suits |
| Phones | Any Android device a household owns | Zero marginal cost |
| Laptops | Anything too slow for a modern browser | Also viable as a bring-your-own hub |

Where LoRa is needed, pair an off-the-shelf Meshtastic node over Bluetooth or USB.

## Sourcing risk

The only meaningful single-source exposure is the Semtech SX1262 transceiver inside
off-the-shelf Meshtastic nodes. Because those nodes are bought rather than designed in,
substituting a different vendor's node is a procurement decision, not a redesign.

The real exposure is availability of second-hand accelerators with 12–32 GB of memory. This is
why hub specifications name a class of card rather than a model, and why the entry tier needs
no accelerator at all.
