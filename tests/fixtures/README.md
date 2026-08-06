# Probe fixtures

**These are constructed, not captured.** The project owns none of this hardware yet. Each
file is a hand-written probe result describing a machine we intend to support, built from
published specifications, and each says so in its own `_fixture` block.

They are here because the decision logic can be tested without the hardware and the
measurements cannot. What these prove is that `select.py` reaches a defensible conclusion from
a given description of a machine. What they do not prove is that a real Tesla P40 reports what
this file says it reports, or that the chosen backend is the fastest one on that box.

That second half is WP2's benchmark work and it needs hardware on a desk.

## Replacing a constructed fixture with a real one

When a machine arrives:

```
enable-ai-detect --probe-only > tests/fixtures/hub_b_p40.json
```

Then edit the `_fixture` block to `"constructed": false`, record the date and the machine, and
fix whatever the real probe disagrees with. **Expect disagreements.** A constructed fixture
that survives contact with the hardware unchanged is the surprising outcome, not the
expected one, and the diff is worth a line in the commit message either way.

The `_fixture` key is ignored by the loader and the selector. It exists so that nobody — us in
October, or a reviewer — mistakes an assumption for a measurement.

| Fixture | Machine | Selects | The point of it |
|---|---|---|---|
| `hub_b_p40.json` | Xeon micro-tower + Tesla P40 24 GB | `cuda` | The straightforward case, plus the pre-Volta FP16 caveat |
| `hub_b_mi50_stock_rocm.json` | Same box + Instinct MI50, AMD's ROCm | `vulkan` | ROCm is installed and still wrong — gfx906 was dropped |
| `hub_b_mi50_custom_rocm.json` | Same box, ROCm built for gfx906 | `rocm` | The same card, the other way, so the rule is conditional not blanket |
| `hub_a_rk3588.json` | RK3588 board, 16 GB | `cpu` | NPU present and unusable; Mali Vulkan present and unvalidated |
| `hub_a_pi5.json` | Raspberry Pi 5, 8 GB | `cpu` | Arm with dotprod, smallest model tier |
| `client_laptop_cpu.json` | 2018 x86 laptop, 8 GB | `cpu` | AVX2, no accelerator |
| `legacy_laptop_no_avx2.json` | Pre-2013 laptop, 4 GB | `cpu` | Runs, and the output says not to bother |
| `dev_mac_metal.json` | Apple silicon laptop | `metal` | The development control. Not a deployment tier |
