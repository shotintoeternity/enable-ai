# Architecture

**Status: specification.** Nothing described here has been built or benchmarked. Performance
figures are design targets drawn from published third-party work.

## Shape of the system

Three roles, deliberately separated so that cost concentrates where it buys the most:

```
  clients (bought used)          hub (the only thing engineered)        other hubs
  ─────────────────────          ───────────────────────────────        ──────────
  e-ink readers                  model + runtime                        opportunistic
  phones            ── Wi-Fi ──> library + index          ── mesh ──>   content and
  old laptops       ── LoRa ──>  OpenAI-compatible API                  image sync
                                 content packs
```

Compute is concentrated in one hub per site. Clients do no inference, so they need no
accelerator and no thermal budget, which is what allows them to be whatever the household
already owns. A broken client is not a broken deployment.

## The hub

### Operating system

A minimal Debian-based **immutable image with A/B partitions**. An update that fails to boot
rolls back automatically on the next boot, with no technician present. Updates ship as delta
images and can be applied from a USB stick — sneakernet is a supported update channel, not a
workaround for one.

Images are signed, and signatures are published alongside them.

### Inference runtime

[llama.cpp](https://github.com/ggml-org/llama.cpp) is the primary runtime, with Vulkan, ROCm,
CUDA and pure-CPU backends **selected automatically at first boot** based on detected hardware.

This is the load-bearing decision of the whole project. One quantised GGUF file runs unchanged
across a second-hand RTX 3060, a Tesla P40, an Instinct MI50, an Arc A770, an Arm CPU with
dotprod, or an x86 CPU with nothing but AVX2. A CUDA-only stack would exclude most of the
affordable second-hand market — which is precisely the market that makes this affordable at all.

**The RK3588's NPU is not in that list, and an earlier version of this document wrongly said
it was.** llama.cpp has no upstream RKNPU backend. Rockchip's own RKLLM stack does reach the
NPU, but it requires weights converted to `.rknn` and a separate runtime — which costs exactly
the single-file property this section is about. On an RK3588 the model runs on the Cortex-A76
cores, and the board is worth buying for its RAM, its price and its power draw rather than for
its advertised 6 TOPS. `enable-ai-detect` reports the NPU as present and unused rather than
staying quiet about it, because a hub that ignores the accelerator on the box looks broken
until someone explains why.

Which backend a given machine gets is decided by [`tools/enable_ai_detect`](../tools/enable_ai_detect),
and the decision table for the whole supported matrix is `make matrix`.

Default models. Every one has to be redistributable to a partner without terms attached and
downloadable without an account — see [`LICENSING.md`](LICENSING.md) for the test and for what
it excluded.

| Model | Role | Licence |
|---|---|---|
| Qwen3 4B / 8B | Primary tutor and assistant, strong multilingual coverage | Apache-2.0 |
| Qwen3 1.7B | Lowest memory footprint tier | Apache-2.0 |
| Whisper small / base, via whisper.cpp | Speech to text — matters enormously for low-literacy users | MIT, code and weights |
| Text to speech | Runs on CPU. **No licence-clean default yet** — Piper's engine relicensed to GPL-3.0 and carries a research-only restriction; Kokoro-82M is the Apache-2.0 candidate. Resolved in WP3. | unsettled |

Gemma 3n was the low-memory tier until 6 August 2026 and is no longer a default: it is open
weights under Google's own terms, not an open source licence, and it cannot be handed to a
partner without handing them an agreement too. It remains a supported choice for an operator
who reads those terms and accepts them.

Quantisation defaults to Q4_K_M, with Q5/Q6 where memory allows and Q3 on the 8 GB tier.

The hub exposes an **OpenAI-compatible endpoint** on the local network. Existing client
software works against it unmodified, and no client is locked to this project.

### Library and retrieval

The hub carries content, not just a model:

- Kiwix ZIM archives — Wikipedia, Wiktionary, Wikibooks, Stack Exchange
- Project Gutenberg and Standard Ebooks — roughly 75,000 public-domain books
- Kolibri and Khan Academy offline channels, PhET simulations, openly licensed textbooks
- Vetted reference material: WHO guidelines, Hesperian, agricultural extension material

The library is indexed locally and served to the model as retrieval context. **Answers cite
the source on the hub**, and the interface surfaces it so the reader can open and check it.

This is a correctness strategy as much as a feature. A 4B model with a good library
outperforms a larger model guessing from memory, and — more importantly — it gives a user in a
setting with limited means of verification something concrete to verify against.

The library, not the model, sets storage: 1–2 TB at the entry tier.

### Content packs

Per-deployment bundles so a partner ships only what is relevant and legal in their
jurisdiction. Each pack records the upstream licence of everything inside it.

## The mesh

Two tiers, bridged behind one messaging model:

| Tier | Technology | Carries |
|---|---|---|
| Text | Meshtastic over LoRa | Chat and short queries at kilometre range, battery-powered relays |
| Data | 802.11s / batman-adv | Library sync between hubs, higher-bandwidth sessions |

Store-and-forward, delay-tolerant routing sits on top, so messages and content survive
intermittent links and hop between hubs as devices move. Content and model updates propagate
hub-to-hub opportunistically: a single connected hub eventually updates a whole valley.

## Privacy

There is no account, no telemetry, and no cloud. Conversations stay on the hub and are deleted
on a configurable schedule.

This is a property of the architecture rather than a promise about behaviour, which is the
entire point: there is no server for a subpoena or a breach to reach. Usage counters are
aggregate and stay on the hub; partners report them manually. The system deliberately *cannot*
collect individual usage data.

## What the project does not build

No custom hardware. No board design, no bill of materials for manufacture, no contract
assembler, no minimum order quantity. Hubs are assembled from published parts lists, mostly
from retired office machines. Clients are bought used or already owned. Where LoRa is needed,
an off-the-shelf Meshtastic node is paired over Bluetooth or USB rather than a radio being
designed in.

This is a deliberate narrowing. Building a bespoke reader would have meant becoming a hardware
company in order to replace devices that already exist in volume on the second-hand market.

## Known risks

| Risk | Mitigation |
|---|---|
| Model quality is insufficient in low-resource languages | Assessed per deployment before commitment; retrieval from a curated library compensates for weaker generation; decline deployments where quality is inadequate rather than ship a poor tutor |
| Hardware fails and there is no technician | Standard parts, published parts lists, two trained technicians per site as a funding condition, spares allowance in every deployment budget |
| Second-hand accelerator supply is unpredictable | The runtime is backend-agnostic by design; specifications name a *class* of card, not a model; the entry tier needs no GPU at all |
| The model produces confidently wrong answers | Answers grounded in and citing the local library; interface surfaces the source; health and agriculture packs restricted to vetted references; positioned as a study aid alongside a teacher, never a replacement |
| Misuse of an unfiltered local model | Content and model packs selected by the partner organisation; deployment agreements set acceptable use; safety-tuned variants are the default for education packs |
| Dependence on us | Everything is open source and locally reproducible. Success means a partner builds the next hub without asking us. |
