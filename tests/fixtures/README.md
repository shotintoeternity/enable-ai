# Probe fixtures

**All but one of these are constructed, not captured.** The project owns none of the target
hardware yet. Each constructed file is a hand-written probe result describing a machine we
intend to support, built from published specifications, and each says so in its own `_fixture`
block.

The exception is `dev_mac_metal.json`, captured from the development machine on 6 August 2026.
It is a control, not a deployment tier, and the capture is worth as much for what it caught as
for what it recorded — see below.

They are here because the decision logic can be tested without the hardware and the
measurements cannot. What these prove is that `select.py` reaches a defensible conclusion from
a given description of a machine. What they do not prove is that a real Tesla P40 reports what
this file says it reports, or that the chosen backend is the fastest one on that box.

That second half is WP2's benchmark work and it needs hardware on a desk.

## Replacing a constructed fixture with a real one

When a machine arrives:

```
villagewell-detect --probe-only > tests/fixtures/hub_b_p40.json
```

Then edit the `_fixture` block to `"constructed": false`, record the date and the machine, and
fix whatever the real probe disagrees with. **Expect disagreements.** A constructed fixture
that survives contact with the hardware unchanged is the surprising outcome, not the
expected one, and the diff is worth a line in the commit message either way.

The `_fixture` key is ignored by the loader and the selector. It exists so that nobody — us in
October, or a reviewer — mistakes an assumption for a measurement.

## What the first real capture disagreed about

Capturing the development Mac on 6 August was the cheapest possible rehearsal of the procedure
above, on the one machine available, and it found three things:

- **The machine had 24 GB, not the 32 GB the constructed fixture assumed.** The selection did
  not change — 8B still fits — but a fixture describing a machine sitting three feet away had
  the wrong number in it, which is a fair warning about the seven describing machines nobody
  here has seen.
- **`host.model` was the hostname**, not the machine model: `platform.node()`, labelled
  `model`. The selector printed it as `device:`, so the Mac reported `paperweight.local` where
  the P40 box reports `Tesla P40` — and a command whose output is meant to be pasted into a
  public issue was volunteering the name of somebody's laptop. The probe now reads
  `hw.model` on macOS, the device tree on single-board computers, and DMI on x86, and returns
  nothing at all when the machine reports nothing. The constructed fixtures were updated to
  match what a real probe would now produce.
- **Metal was reporting `n/a — CPU inference`** for its offload plan, because the arithmetic
  branch is shared with the CPU path. Metal offloads every layer. The line said the GPU was
  idle while it was doing all the work.

None of the three was visible from the fixtures alone, which is the argument for capturing
early and on whatever hardware is to hand.

| Fixture | Machine | Selects | The point of it |
|---|---|---|---|
| `hub_b_p40.json` | Xeon micro-tower + Tesla P40 24 GB | `cuda` | The straightforward case, plus the pre-Volta FP16 caveat |
| `hub_b_mi50_stock_rocm.json` | Same box + Instinct MI50, AMD's ROCm | `vulkan` | ROCm is installed and still wrong — gfx906 was dropped |
| `hub_b_mi50_custom_rocm.json` | Same box, ROCm built for gfx906 | `rocm` | The same card, the other way, so the rule is conditional not blanket |
| `hub_a_rk3588.json` | RK3588 board, 16 GB | `cpu` | NPU present and unusable; Mali Vulkan present and unvalidated |
| `hub_a_pi5.json` | Raspberry Pi 5, 8 GB | `cpu` | Arm with dotprod, smallest model tier |
| `client_laptop_cpu.json` | 2018 x86 laptop, 8 GB | `cpu` | AVX2, no accelerator |
| `legacy_laptop_no_avx2.json` | Pre-2013 laptop, 4 GB | `cpu` | Runs, and the output says not to bother |
| `dev_mac_metal.json` | Apple M4, 24 GB — **captured** | `metal` | The development control. Not a deployment tier |
