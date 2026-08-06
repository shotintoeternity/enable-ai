# Hardware

**Status: specification.** No tier has been assembled or benchmarked. Prices are researched
targets and throughput figures are design expectations drawn from published third-party work —
not measurements taken on this hardware by this project.

Producing real, measured figures across this matrix — and publishing the unflattering ones —
is the largest work package on the roadmap.

## Principle

Buy retired hardware; design none. Select accelerators by **memory capacity per dollar**, not
by throughput, because the binding constraint is whether the model fits at all.

## Hub tiers

### Hub A — single-board

Entry-level site hub. Target 5–15 concurrent clients.

| | |
|---|---|
| Compute | Raspberry Pi 5 (8/16 GB), or Orange Pi 5 Plus / RK3588 (16–32 GB) whose NPU is used where the runtime supports it |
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
| AMD Instinct MI50 | 32 GB | ROCm / Vulkan | Highest memory per dollar; cooling is the constraint |
| Intel Arc A770 | 16 GB | Vulkan | |
| RK3588 NPU | shared | NPU / CPU | Where the runtime supports it |
| Any AVX2 CPU | system RAM | CPU | The floor. Always works. |

Vulkan is the common denominator that keeps the affordable second-hand market in scope. Where
it underperforms a vendor stack, the project's job is to publish *by how much*.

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
