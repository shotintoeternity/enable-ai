# Licensing

The project claims to be open source end to end. This document is where that claim is checked
rather than asserted, component by component.

All entries were verified against the upstream source on **6 August 2026**. Licences change —
one of them changed under us, see Piper below — so each row carries the date it was last
checked and re-checking is part of preparing a release.

## The test a component has to pass

A component may go in the **default hub image** only if all four hold:

1. The licence is OSI-approved, or Debian-Free-Software-Guidelines free.
2. It can be redistributed to a partner organisation without that partner accepting terms
   with anyone but us.
3. There is no field-of-use restriction — no "research only", no "non-commercial", no
   prohibited-use policy that a deploying partner would have to police.
4. The download needs no account, no click-through and no API token, because hubs are built
   by people whose bandwidth is expensive and whose connectivity is intermittent.

Condition 4 is the one people forget, and offline distribution is the whole point of the
project. A model you cannot put on a USB stick and hand to a partner is not a model this
project can ship.

Anything failing these is not banned — it is *not default*. A partner who accepts Google's
terms can run Gemma on their own hub. The image we hand them cannot make that choice for them.

## Models

| Component | Role | Licence | Default? | Checked |
|---|---|---|---|---|
| [Qwen3 4B / 8B](https://huggingface.co/Qwen/Qwen3-4B) | Primary assistant and tutor | Apache-2.0 | **Yes** | 2026-08-06 |
| [Qwen3 1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) | 8 GB tier | Apache-2.0 | **Yes** | 2026-08-06 |
| [SmolLM3-3B](https://huggingface.co/HuggingFaceTB/SmolLM3-3B) | European-language alternative, mid tier | Apache-2.0 | Candidate | 2026-08-06 |
| [Gemma 3n E2B / E4B](https://huggingface.co/google/gemma-3n-E2B-it) | Was the low-memory tier | Gemma Terms of Use | **No — see below** | 2026-08-06 |
| Llama 3.2 3B | Was a fallback | Llama Community Licence | **No** — same objections as Gemma | 2026-08-06 |
| [Whisper small / base](https://github.com/openai/whisper) | Speech to text | MIT — code *and* weights | **Yes** | 2026-08-06 |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Text to speech, candidate default | Apache-2.0, weights and voices | Candidate — WP3 | 2026-08-06 |

### Why Gemma 3n is out of the default image

Gemma is open *weights*, not open *source*, and the difference is load-bearing here rather
than pedantic. The [Gemma Terms of Use](https://ai.google.dev/gemma/terms) permit
redistribution, but §3.1 requires that we "provide all third party recipients of Gemma or
Model Derivatives a copy of this Agreement", and §3.2 incorporates Google's Prohibited Use
Policy by reference and forbids the restricted uses in it. Hugging Face gates the download
behind an account and an explicit acceptance: "To access Gemma on Hugging Face, you're
required to review and agree to Google's usage license."

That fails conditions 1, 2, 3 and 4. Concretely: a partner clinic in a displacement setting
would be receiving a hub with terms attached from a company they have no relationship with, an
acceptable-use policy they are expected to enforce, and no practical way to obtain a
replacement model file over the connection they have. Shipping that by default would
contradict the design principle that no deployment depends on us — or on Google — continuing
to agree.

Gemma remains a good model and a legitimate choice for an operator who reads the terms and
accepts them. Nothing here stops that. It is documented as an option, not built into the
image.

Losing it costs the smallest tier its best-in-class option. Qwen3 1.7B covers that tier under
Apache-2.0 and is the replacement.

### Condition 4, actually tested — and what the test found

On 6 August the four conditions above were read off licence texts. Condition 4 is the one that
can be *executed*, so it was: a plain `curl` against Hugging Face's API and then against the
file itself, from a shell with no token, no login and no `huggingface_hub` installed.

Qwen's GGUF repositories return `"gated": false` and the files download anonymously. That is
condition 4 passing as a fact rather than as a reading, and it is the condition the whole
offline distribution model turns on.

It also found something the licence texts could not, because it is a packaging question rather
than a licensing one:

| Repository | Q4_K_M published? | Smallest file |
|---|---|---|
| `Qwen/Qwen3-8B-GGUF` | yes | `Qwen3-8B-Q4_K_M.gguf`, 4.68 GiB |
| `Qwen/Qwen3-4B-GGUF` | yes | `Qwen3-4B-Q4_K_M.gguf` |
| `Qwen/Qwen3-1.7B-GGUF` | **no** | `Qwen3-1.7B-Q8_0.gguf`, 1.71 GiB |

**Qwen publishes no Q4_K_M for the 1.7B**, and Q4_K_M for 1.7B is exactly what
`select.py`'s smallest tier names and sizes — at an assumed 1.2 GiB. The only first-party file
is Q8_0 at 1.71 GiB. On the 4 GB laptop the smallest tier exists to serve, the budget is
2.4 GiB and Q8_0 plus its reserve comes to 2.31 GiB: it fits on paper and would not fit in
practice.

Third-party quants of it exist and are widely used. Taking one would fail condition 2 in
spirit — a partner would be receiving a file whose provenance is a stranger's upload — so the
tier is currently naming a file that nobody licence-clean publishes.

The fix is ours and Apache-2.0 already permits it: quantise Qwen's own weights with
`llama-quantize` and publish the result with a recorded hash and the command that produced it,
so a partner can reproduce it rather than trust it. That is a WP2 deliverable, not a licensing
problem, and it is the first concrete instance of this project needing to *distribute* rather
than merely point at an artifact. Until it is done the smallest tier is a plan, not a file.

## Runtimes and tools

| Component | Role | Licence | Checked |
|---|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Inference runtime, all backends | MIT | 2026-08-06 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | Speech-to-text runtime | MIT | 2026-08-06 |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | Text to speech | GPL-3.0 — **relicensed, see below** | 2026-08-06 |
| This repository | Specification, tooling, images | Apache-2.0 | 2026-08-06 |

### Piper: two problems, one of them new

Piper moved. It now lives at `OHF-Voice/piper1-gpl` under the **Open Home Foundation**, and it
is **GPL-3.0**, not the MIT licence the earlier `rhasspy/piper` carried. Every document in this
repository that listed Piper was written against the old licence.

GPL-3.0 by itself is fine. It is OSI-approved, and shipping a GPL binary in a Debian-based
image is ordinary practice. It is a distribution obligation to track, not a blocker.

The second problem is the blocker. Upstream's own voice documentation states that Piper "is
intended for personal use and text to speech research only", and that "some voices may have
restrictive licenses" with the terms living in per-voice `MODEL_CARD` files. A field-of-use
restriction fails condition 3, and per-voice terms mean the licence has to be resolved one
voice at a time rather than once for the engine.

So Piper is **not** a settled default, and the previous documents were wrong to imply it was.
Two things have to happen in WP3, and both are now on the work package rather than assumed:

- Resolve the restriction — read the actual `COPYING` and per-voice `MODEL_CARD` terms rather
  than the summary line, and ask upstream what "personal use and research only" is meant to
  bind, since it sits oddly beside a GPL-3.0 engine.
- Evaluate [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) as the default instead.
  Apache-2.0 covers its weights and its voices, which resolves the per-voice problem outright.
  It is untested here and its language coverage is narrower than Piper's roughly thirty
  voices — that trade is the thing to measure, not to guess at.

Until one of those lands, the honest statement is that the project has no licence-clean
default TTS voice. It is written down here rather than left as an assumption that only fails
when a partner asks.

## Content

Library content carries its own terms and is recorded per content pack, not here — see
[`ARCHITECTURE.md`](ARCHITECTURE.md). The same four conditions apply to a content pack.

## What changed on 6 August 2026

The first pass at this. Before it, the model table in `ARCHITECTURE.md` was headed "all chosen
for permissive licensing", which was not true of two of the four entries. That heading, the
Gemma row and the Piper row are corrected.
