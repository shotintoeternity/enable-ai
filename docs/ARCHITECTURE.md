# Architecture

**Status: specification.** Nothing described here has been built or benchmarked. Performance
figures are design targets drawn from published third-party work.

## The architecture as of 7 December 2026

The owner cut the project to five goals and asked for a simpler design. This section is the
current plan. Everything below it is the earlier specification, kept as a record; where the two
disagree, this section wins.

```
phone browser -- Wi-Fi --> the box
                           |- web server      the pages, the shelves, uploads
                           |- llama.cpp       one model, small or large, picked at boot
                           |- whisper.cpp     speech to text; also names the language spoken
                           |- Piper           reads answers aloud
                           `- one disk        books, films, music, uploads, search index
```

- **One box, one web page.** People join the box's Wi-Fi and a page opens. No app, no client
  software, no hub-to-hub sync. The model API is internal; the web page is its only client.
- **Language.** The interface follows the phone's setting. Whisper identifies a spoken
  language while transcribing. For a typed question the model is told to answer in the
  language of the question. The reader's own pick always wins.
- **Two model tiers**, chosen by memory at boot by `villagewell-detect`: small (Qwen3 1.7B) and
  large (Qwen3 4B or 8B).
- **Two reference boxes.** Small: Raspberry Pi 5, 8 or 16 GB. Large: a used x86 mini PC with
  16-32 GB of RAM, on CPU or its built-in graphics. Other hardware in the detect matrix is
  best-effort, not a target.
- **Plain Debian and one setup script.** The immutable A/B image, signed update bundles and
  rollback in [`OS_IMAGE.md`](OS_IMAGE.md) are parked until there are boxes in the field to
  update. Until then a box is updated by re-running the script or swapping its disk.
- **Answers keep the books.** The model answers first, and matching passages from the books
  are shown under it as a source the reader can open. It is already built, and a small model
  is weakest exactly where a reader most needs something to check against.
- **Uploads** are a folder on the same disk, shown as a fourth shelf. There are no accounts,
  so everyone sees every file; files are renamed, limited to an allowlist of kinds, and served
  so that nothing in them can run. See `tools/villagewell_web/uploads.py`.

The web server does not link either speech program. It runs two configured commands --
listen: an audio file in, `{"text", "language"}` out; speak: text in, WAV out -- described in
`tools/villagewell_web/voice.py`, with whisper.cpp and Piper wrappers in `scripts/`. Listening also needs ffmpeg on the box,
to turn a phone's recording into what Whisper reads. As of 7 December 2026 those wrappers
have not been run anywhere.

Known risks, none of which the structure fixes: the current model was measured as poor in
Hindi, Bengali, Swahili and Urdu; Piper has cleared voices for few languages; and a phone
browser needs HTTPS for a live microphone, so talking starts with the phone's own recorder.

**13 December 2026.** The domain is `villagewellproject.org`; a box is
`box.villagewellproject.org` on its own Wi-Fi, with a Let's Encrypt certificate fetched
elsewhere and copied to `/library/tls/`. Certificate lifetimes fall to 64 days in February
2027 and 45 days in February 2028, and nothing yet carries a new one to a box that is never
online. See [`WEB_INTERFACE.md`](WEB_INTERFACE.md#serving-over-https).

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

The first implementation-level plan is [`OS_IMAGE.md`](OS_IMAGE.md): partition layout, slot
state, boot health checks, rollback triggers, and the USB update handoff.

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
its advertised 6 TOPS. `villagewell-detect` reports the NPU as present and unused rather than
staying quiet about it, because a hub that ignores the accelerator on the box looks broken
until someone explains why.

Which backend a given machine gets is decided by [`tools/villagewell_detect`](../tools/villagewell_detect),
and the decision table for the whole supported matrix is `make matrix`.

Default models. Every one has to be redistributable to a partner without terms attached and
downloadable without an account — see [`LICENSING.md`](LICENSING.md) for the test and for what
it excluded.

| Model | Role | Licence |
|---|---|---|
| Qwen3 4B / 8B | Primary tutor and assistant, strong multilingual coverage | Apache-2.0 |
| Qwen3 1.7B | Lowest memory footprint tier | Apache-2.0 |
| Whisper small / base, via whisper.cpp | Speech to text — matters enormously for low-literacy users | MIT, code and weights |
| Piper with `en_US-ljspeech-medium` | Text to speech. Voice-specific default: first CPU benchmark is faster than real time, and additional Piper voices require per-voice licence review before they enter the default image. | GPL-3.0 runtime, MIT voice repository, public-domain source dataset per voice model card |

Gemma 3n was the low-memory tier until 6 August 2026 and is no longer a default: it is open
weights under Google's own terms, not an open source licence, and it cannot be handed to a
partner without handing them an agreement too. It remains a supported choice for an operator
who reads those terms and accepts them.

Quantisation defaults to Q4_K_M, with Q5/Q6 where memory allows and Q3 on the 8 GB tier.

The hub exposes an **OpenAI-compatible endpoint** on the local network. Existing client
software works against it unmodified, and no client is locked to this project.

#### Thinking modes

Qwen3 can trade latency for deeper reasoning. The hub must make that trade visible to the
user instead of hiding it in a model default or burying it in an operator setting.

The first-party client exposes three modes:

| Mode | Runtime behaviour | Use |
|---|---|---|
| Quick | Disable Qwen3 thinking for this request | Lookup, translation, simple tutoring and conversational turns |
| Think | Enable Qwen3 thinking with the normal request cap | Math, planning, debugging and hard questions |
| Deep Think | Enable thinking with a higher cap only when the hub has headroom | Occasional slow work where quality matters more than time |

OpenAI-compatible clients get the same choice through model aliases that map to the same GGUF
with different request settings, for example `qwen3-4b-quick` and `qwen3-4b-think`. The hub
may also accept Qwen's `/think` and `/no_think` prompt controls, but aliases are the stable
API because they let the runtime apply admission and queueing policy before generation starts.

The first implementation slice is [`REQUEST_MODES.md`](REQUEST_MODES.md) and
`villagewell-runtime admit`: a deterministic admission decision over the boot-time selection,
current available memory, queue pressure and the requested mode.

Thinking requests are more expensive work, not a different model. The serving layer should
therefore expose their expected wait honestly, deprioritise them under load, and reject or
downgrade them before they starve ordinary quick answers.

#### Runtime admission under low memory

Backend selection is a boot-time hardware decision; it must stay stable enough to explain and
debug. It is not allowed to pretend the machine is empty every time a request arrives.

The runtime therefore gates work at admission time. `villagewell-detect` records the selected
model's estimated runtime floor as `model_plan.runtime_required_bytes`, and the serving layer
must check current available memory before loading a model or admitting new generation work.
That means system RAM for CPU and Metal, and current VRAM for discrete GPU backends. If the
floor is not available, the hub tries the next smaller installed model tier. If none fits, it
returns a local overloaded response and asks the client to retry later. It must not serve by
falling into swap and calling that success.

The same admission layer owns thinking mode. If a hub is busy or small enough that a thinking
request would create a multi-minute queue, the client should say so before the user spends the
turn. Quick mode remains available when memory and queue depth allow it.

This is intentionally an admission rule rather than a selector rule. Available memory is a
moving target: a hub may be idle at boot and busy at 3pm, or the reverse. Re-tiering the
installation based on one boot-time reading would make behaviour depend on when the machine
happened to start. Admission is where the current condition is real.

### Library and retrieval

The hub carries content, not just a model:

- Kiwix ZIM archives — Wikipedia, Wiktionary, Wikibooks, Stack Exchange
- Project Gutenberg and Standard Ebooks — roughly 75,000 public-domain books
- Kolibri and Khan Academy offline channels, PhET simulations, openly licensed textbooks
- Vetted reference material: WHO guidelines, Hesperian, agricultural extension material

The library is indexed locally and served to the model as retrieval context. **Answers cite
the source on the hub**, and the interface surfaces it so the reader can open and check it.
The first implemented slice is a local markdown/plain-text index with line-span citations,
documented in [`RETRIEVAL.md`](RETRIEVAL.md).

This is a correctness strategy as much as a feature. A 4B model with a good library
outperforms a larger model guessing from memory, and — more importantly — it gives a user in a
setting with limited means of verification something concrete to verify against.

The library, not the model, sets storage: 1–2 TB at the entry tier.

### Content packs

Per-deployment bundles so a partner ships only what is relevant and legal in their
jurisdiction. Each pack records the upstream licence of everything inside it using the
manifest format in [`CONTENT_PACKS.md`](CONTENT_PACKS.md).

## The mesh

Two tiers, bridged behind one messaging model:

| Tier | Technology | Carries |
|---|---|---|
| Text | Meshtastic over LoRa | Chat and short queries at kilometre range, battery-powered relays |
| Data | 802.11s / batman-adv | Library sync between hubs, higher-bandwidth sessions |

Store-and-forward, delay-tolerant routing sits on top, so messages and content survive
intermittent links and hop between hubs as devices move. Content and model updates propagate
hub-to-hub opportunistically: a single connected hub eventually updates a whole valley. The
first WP4 design is [`SYNC.md`](SYNC.md): bundle manifests, content-addressed blocks,
resumable peer exchange, a local filesystem spool, and a LoRa text queue.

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
