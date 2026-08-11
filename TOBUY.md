# To Buy

Status as of 9 August 2026: procurement list for the hardware-blocked work in
[`TASKS.md`](TASKS.md). Nothing here has been purchased. **Every price is an unverified
estimate**, not a quote and not a measurement — second-hand accelerator prices move quickly,
so check the marketplace before committing. Tier costs and the accelerator table live in
[`docs/HARDWARE.md`](docs/HARDWARE.md).

Five WP2 target captures, two WP4 field runs and two WP5 rows — a device class and the first
real phone join — cannot progress without physical hardware. No amount of cloud capacity
substitutes: renting a datacentre GPU says nothing about a second-hand Tesla P40, and the point
of the benchmark table is what the cheap card actually does.

## Buy order

| Item | Unblocks | Estimate |
|---|---|---|
| Raspberry Pi 5 (8/16 GB), active cooler, 27 W PSU, NVMe HAT, 1 TB NVMe | WP2 `pi5` capture, WP1 boot test on real ARM hardware, one end of the WP4 link, the WP5 phone join | USD 150–200 |
| 2 × Meshtastic nodes (Heltec V3, LILYGO T-Beam or RAK WisBlock) with antennas | WP4 LoRa text-tier proof across real radios | USD 50–90 |
| Orange Pi 5 Plus / RK3588 board (16–32 GB) with NVMe | WP2 `rk3588` capture, second end of the WP4 interrupted-link run | USD 150–250 |
| Retired x86-64 workstation: AVX2, free PCIe x16, 32 GB+ RAM, ~600 W PSU | Host for both Hub B accelerators | USD 80–200, often free |
| NVIDIA Tesla P40 (24 GB) with blower shroud | WP2 `p40` capture | USD 150–300 |
| AMD Instinct MI50 (16/32 GB) with blower shroud | WP2 `mi50` capture | USD 100–250 |
| Used Kobo or Kindle | WP5 third device class, the jailbroken e-ink tier | USD 40–80 |

**The P40 and the MI50 share one host.** Buy a single workstation and swap cards between runs:
two of the four open WP2 rows for the price of one machine plus two cards.

## What bites

These matter more than the list itself, and none of them are obvious from a product page.

- **The P40 takes an EPS-12V (CPU) 8-pin connector, not a PCIe 8-pin.** The two look alike and
  the wrong adapter destroys the card. This is the most common way a P40 dies on arrival.
- **Both server cards are passively cooled.** They assume chassis airflow that a desktop tower
  does not provide. Without a blower shroud they throttle within minutes, which would quietly
  corrupt the throughput numbers WP2 exists to produce.
- **Neither card has video output.** The host needs onboard graphics or a second GPU to POST.
- **`Above 4G Decoding` / Resizable BAR** must be enabled in firmware or a 24 GB card may not
  enumerate at all.
- **LoRa band is a legal constraint**, not a preference: 915 MHz in the US, 868 MHz in the EU.
  Buy for the region the node will operate in.
- **Attach the LoRa antenna before powering a node on.** Transmitting into an open port can
  damage the radio.

## Not needed

- **Cloud GPUs.** They prove nothing about the second-hand cards this project targets.
- **Anything for WP6.** The second-machine reproducibility proof runs on any second Linux
  machine, including one of the hubs above or a disposable VM.
- **Anything for the WP1 VM boot test.** That is qemu on a Linux host.

## If only one thing is bought

The Raspberry Pi 5 bundle. It is the cheapest item that converts a design target into a
measurement, and it clears four separate open tasks at once.

It also produces the first honest number against the claim
[`docs/HARDWARE.md`](docs/HARDWARE.md) still labels a design expectation — *~8–20 tokens/sec
for a 4B model at Q4* — drawn from published third-party work rather than from this project.
The roadmap commits to publishing that figure whether or not it flatters the design.

## When hardware arrives

Print the exact capture sequence for the target rather than improvising one:

```sh
make target-benchmark-capture-plan TARGET=pi5 MODEL_FILE=/path/to/model.gguf
make target-benchmark-capture-status
```

The capture is not finished until it validates. `make benchmark-capture-validate` refuses a run
whose probe is still a constructed fixture, and
[`docs/TARGET_BENCHMARKS.md`](docs/TARGET_BENCHMARKS.md) keeps measured rows visibly distinct
from constructed ones.

For the WP4 radio and interrupted-link runs:

```sh
make mesh-hardware-capture-plan SCENARIO=lora-text
make mesh-hardware-capture-plan SCENARIO=data-sync
```
