# Measurements

Every performance figure in the rest of `docs/` is a design target taken from published
third-party work. This file holds the numbers this project has recorded itself, on hardware it
actually has, with enough detail for someone else to get the same ones or to show that they
cannot.

It is short on purpose. As of 7 August 2026 it contains **two control machines rather than
deployment tiers**: a busy development Mac and a clean AWS CPU-only VM. Nothing here says
anything about a Tesla P40, an Instinct MI50, an RK3588 or a Raspberry Pi 5.

The live WP2 target matrix is in [TARGET_BENCHMARKS.md](TARGET_BENCHMARKS.md) and can be
regenerated with `make target-benchmark-doc`. It includes the target rows even when the
measurement is still missing, so the open hardware work is visible in one place.

What it does establish is that the pipeline the whole project rests on — one quantised GGUF, a
backend chosen automatically, an OpenAI-compatible endpoint served locally with no network —
runs end to end. Until 6 August that rested entirely on llama.cpp's published backend coverage
and nothing in this repository demonstrated it.

It establishes something else that was not the plan. The same machine produced **33 tokens/sec
and then 16 tokens/sec for the same model an hour apart**, and the difference was the machine's
state, not the software. Three findings came out of that, and they are worth more than the
numbers.

## What was measured, and on what

**Machine.** Apple M4 (`Mac16,12`), 10 cores, 24 GB unified memory, macOS 26.2
(Darwin 25.2.0). This is the development machine and the only computer the project owns. Its
probe result is `tests/fixtures/dev_mac_metal.json`, captured the same day.

It is also somebody's working laptop, and it was working: a virtual machine at 100% CPU, an
editor, a browser, a chat client, Low Power Mode on, running from battery. That is stated here
rather than quietly excluded, because it turned out to be the most informative part.

**Runtime.** [llama.cpp](https://github.com/ggml-org/llama.cpp) at commit
`15586e2d7165570fb3aa7c26e0d442e289ef69de` (2026-08-06, ggml 0.18.1), built with AppleClang
17.0.0:

```
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DGGML_METAL=ON
cmake --build build --config Release -j 8 --target llama-server llama-cli
```

`LLAMA_CURL=OFF` is deliberate: it removes the runtime's ability to fetch a model over the
network, so the binary can only run a file already on the disk. That is the behaviour a hub
needs, and building it out is cheaper than documenting that nobody should use it.

**Models.** Both from Qwen's own GGUF repositories, Apache-2.0, downloaded with `curl` and no
account, no token and no `huggingface_hub`.

| File | Size | SHA-256 |
|---|---|---|
| `Qwen3-1.7B-Q8_0.gguf` | 1,834,426,016 B | `061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a` |
| `Qwen3-8B-Q4_K_M.gguf` | 5,027,783,488 B | `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785` |

Both hashes match the LFS object hashes Hugging Face publishes for the files. Q8_0 for the
1.7B because Qwen publishes no Q4_K_M at that size — see
[LICENSING.md](LICENSING.md#condition-4-actually-tested--and-what-the-test-found), which is a
real problem for the smallest tier that this document does not solve.

**The detector chose the backend and the model before either ran.** `villagewell-detect` on this
machine reports `backend: metal`, `device: Apple M4`, `model: qwen3-8b-q4_k_m`,
`offload: all layers`. The 8B loaded and served, and llama.cpp assigned every layer to
`MTL0 (Apple M4)` on its own. That loop — selection logic agreeing with the runtime on a real
machine — is what this measurement existed to close, and it closed.

## The endpoint

```
llama-server -m models/Qwen3-1.7B-Q8_0.gguf --host 127.0.0.1 --port 8081 \
             -c 4096 -ngl 99 --no-webui
```

Model loaded and listening **0.84 s** after launch (5.2 s for the 8B). It binds loopback only,
and while serving it holds exactly one socket:

```
$ lsof -nP -i -a -p $(pgrep -f llama-server)
COMMAND   PID  USER  FD  TYPE  DEVICE  SIZE/OFF NODE NAME
llama-ser ...  ...   3u  IPv4  ...     0t0      TCP 127.0.0.1:8081 (LISTEN)
```

No outbound connection, at rest or under load. "No data leaves the site" is a design principle
and this is the cheapest available check on it.

Requests are ordinary OpenAI-format `POST /v1/chat/completions`. Nothing in the client is
special, which is the point — anything that speaks to OpenAI speaks to a hub.

## Numbers

Metal, `n_ctx` 4096, temperature 0.7, seed 42, thinking off unless the row says otherwise.
Timings are the server's own, from the `timings` object it returns with each response.

**Read the machine-state column as part of the measurement.** It is not a footnote; between
the first set and the second it is the entire explanation of a 2× difference.

### Qwen3 1.7B Q8_0

| Prompt | Prompt eval | Generated | Generation | Machine state |
|---|---|---|---|---|
| 52 tok, cold | 209 tok/s | 176 tok | **32.7 tok/s** | downloads running; **state not recorded** |
| cached | — | 154 tok | 34.0 tok/s | same |
| cached | — | 154 tok | 34.3 tok/s | same |
| 502 tok, cold | 728 tok/s | 13 tok | 43.6 tok/s | same |
| 68 tok, cold | 220 tok/s | 256 tok | **16.0 tok/s** | load 58, battery, Low Power Mode |
| 51 tok, cold | 278 tok/s | 178 tok | 17.6 tok/s | load 63, battery, Low Power Mode |
| 51 tok, cold | 269 tok/s | 256 tok | 17.7 tok/s | load 55, battery, Low Power Mode |
| 515 tok, cold | 239 tok/s | 13 tok | 19.6 tok/s | load 54, battery, Low Power Mode |
| 67 tok, cold | 187 tok/s | 196 tok | 17.2 tok/s | load 11, battery, LPM, 10.9 GB swap |
| 51 tok, cold | 244 tok/s | 256 tok | 16.9 tok/s | load 43, same |
| 51 tok, cold | 458 tok/s | 200 tok | 17.2 tok/s | load 63, same |
| 515 tok, cold | 311 tok/s | 13 tok | 18.8 tok/s | load 73, same |

### Qwen3 8B Q4_K_M — the tier the detector selected

| Prompt | Prompt eval | Generated | Generation | Machine state |
|---|---|---|---|---|
| 66 tok, cold | 30 tok/s | 161 tok | **6.3 tok/s** | load 76, battery, LPM, **11 GB swap in use** |
| 51 tok, cold | 47 tok/s | 172 tok | 6.0 tok/s | load 137, same |
| 51 tok, cold | 33 tok/s | 157 tok | 5.9 tok/s | load 163, same |
| 513 tok, cold | 50 tok/s | 13 tok | 6.9 tok/s | load 174, same |

**The 8B rows are a floor, not a characterisation.** By the time they were taken the machine
had 10.98 GB of its 12 GB swap file in use and a load average above 150 on ten cores. An 8B at
Q4 on an idle M4 will be considerably faster than 6 tok/s. What these rows honestly show is
what the tier does on a machine that is already full — which is a real deployment condition and
not a useless one, but it is not the number to quote for the hardware.

Four more caveats, all of which make a number here smaller or less meaningful than it looks:

- **A Mac on Metal is a control, not a target tier.** No hub ships on a Mac. This proves the
  pipeline runs; it proves nothing about a second-hand P40 or a Pi 5, and the design targets in
  [HARDWARE.md](HARDWARE.md) remain design targets.
- **The first four rows have no machine state** because the first pass did not think to record
  it. They were taken with a 5 GB download running. They are kept because deleting an
  inconvenient measurement is worse than labelling it, but they should not be quoted alone.
- **Rows marked `cached` reused the server's prompt cache** — it reports `prompt_n: 1` — so
  their prompt figures are meaningless and are not quoted. Later runs defeat the cache with a
  per-run nonce, so "cold" means cold.
- **Short generations flatter the throughput.** The 13-token rows have less to average the
  fixed cost over. The 150–250 token rows are the honest ones.

## AWS CPU-only control

Recorded on **7 August 2026** on a disposable EC2 VM, then the VM and temporary SSH security
group were deleted. This is a clean control for the harness and selector on x86_64 CPU. It is
not target donated hardware.

**Machine.** Amazon EC2 `c6i.xlarge`, Ubuntu 24.04 amd64, 4 vCPU, 8 GB RAM, Intel Xeon
Platinum 8375C at 2.90 GHz, AVX512F and AVX2 present, no accelerator. Probe artifact:
`measurements/aws-c6i-xlarge/aws_c6i_xlarge_probe.json`.

**Runtime.** llama.cpp at commit `15586e2d7165570fb3aa7c26e0d442e289ef69de`, built with:

```
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF
cmake --build build --config Release -j "$(nproc)" --target llama-server llama-cli
```

The build fetched llama.cpp web UI assets from Hugging Face while compiling `llama-server`.
Runtime model fetching remained disabled by `LLAMA_CURL=OFF`.

**Model.**

| File | Size | SHA-256 |
|---|---:|---|
| `Qwen3-4B-Q4_K_M.gguf` | 2,497,280,256 B | `7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5` |

The selector chose `backend: cpu`, `model: qwen3-4b-q4_k_m`, `threads: 4`, with a runtime
admission floor of 3.6 GiB system RAM. The server command was:

```
/home/ubuntu/llama.cpp/build/bin/llama-server -m /home/ubuntu/models/Qwen3-4B-Q4_K_M.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 0 --no-webui
```

Full JSONL rows are in `measurements/aws-c6i-xlarge/qwen3-4b-c6i-xlarge-cpu.jsonl`; the
server log is `measurements/aws-c6i-xlarge/llama-server.log`.

| Case | Prompt eval | Generated | Generation | Wall clock | Machine state |
|---|---:|---:|---:|---:|---|
| short question, run 1 | 69 tok at 25.6 tok/s | 148 tok | **7.29 tok/s** | 23.0 s | load 1.69, 0 swap |
| short question, run 2 | 51 tok at 24.9 tok/s | 161 tok | 7.26 tok/s | 24.2 s | load 1.78, 0 swap |
| short question, run 3 | 51 tok at 24.9 tok/s | 190 tok | 7.21 tok/s | 28.4 s | load 1.87, 0 swap |
| retrieved context | 519 tok at 25.8 tok/s | 12 tok | 6.39 tok/s | 22.0 s | load 1.91, 0 swap |
| thinking on | 53 tok at 25.4 tok/s | 959 tok | 6.22 tok/s | **156.2 s** | load 2.00, 0 swap |

The final row generated 3,498 characters of reasoning and 868 characters of answer, then
stopped normally. It did not hit the 2,048-token cap. That is the important finding: thinking
is valuable work, but even on a clean VM a CPU-only 4B tier can spend two and a half minutes
on one answer. It must be a visible user choice, not an invisible default.

Prompt eval scales the way it should on the 1.7B — 209 tok/s on 52 tokens, 728 tok/s on 502 —
because a long prompt is one large batched matmul and a short one is mostly overhead. That
matters for the library: retrieval puts a lot of text in front of the question, and it is the
cheap part.

## What this found

### 1. A reasoning model changes what "tokens per second" means

Qwen3 thinks before it answers unless told not to. Every row above has thinking **off** via
`"chat_template_kwargs": {"enable_thinking": false}`. With it on — the model's default, and so
what a hub would do if nobody configured it — the same health-worker question produced:

| | 1.7B, thinking off | 1.7B, thinking on | 1.7B, thinking on, loaded machine | 8B, thinking on |
|---|---|---|---|---|
| Tokens generated | 176 | 792 | 1,225 | 718 |
| Generation rate | 32.7 tok/s | 30.9 tok/s | 16.8 tok/s | 6.3 tok/s |
| Wall clock to the answer | **5.7 s** | **25.8 s** | **73.2 s** | **115 s** |
| Of which never displayed | — | ~2,900 chars | ~4,200 chars | ~2,300 chars |

The rate barely moves with reasoning on. The wait multiplies, and most of what was computed is
discarded before display. All four runs above stopped on their own rather than hitting the
token cap — a run that stops on `length` measured the cap, not the model, and `THINKING_CAP` in
`scripts/measure_endpoint.py` is set high enough to avoid that, with the finish reason printed
so it cannot pass unnoticed.

Note the third column. Reasoning length is not fixed: the same question on the same model
produced 792 tokens of thinking once and 1,225 another time. Time-to-answer therefore varies
with something the operator cannot see or bound, which is its own argument for not quoting a
throughput figure as a usability promise.

This is a problem for a claim made throughout this repository. HARDWARE.md's Hub A target is
8–20 tokens/sec, described as usable for tutoring. As a rate that is defensible. As a
*usability* claim it quietly assumed a direct answer. Put the 792 tokens measured here on a
Hub A at the middle of that range: **roughly 60 seconds before the first word of the answer
appears**, and about 90 seconds at the bottom of the range. Nobody tutors like that by
accident.

The product decision is therefore: **make thinking a user-selected request mode.** Quick
answers disable thinking. Think mode enables it when the user wants the model to spend scarce
compute on a harder problem. Deep Think raises the cap only when the hub has headroom. The UI
and OpenAI-compatible aliases both have to surface that cost before generation starts.

The tokens/sec figure alone has to stop being quoted as though it settled the question. It was
measured on a machine faster than the tier it is used to describe, and in some rows with the
expensive part explicitly disabled. Benchmarks now record both thinking and non-thinking cases
so the project measures latency as the user experiences it.

### 2. Nothing in the selector can see that a machine is already full

`select.py` computes the model budget on a unified-memory machine as 60% of **total** system
RAM — 14.4 GiB here — and picked the 8B tier from that. At the time it did so, the machine had
**10.98 GB of its 12 GB swap file already in use**. There was no 14.4 GiB. The 8B loaded
anyway, served correctly, and ran at a third of what it should, which is precisely the failure
mode a hub cannot diagnose from the field.

The selector cannot see this, and not by oversight: `probe_memory()` reports
`available_bytes: 0` on macOS with the comment "vm_stat arithmetic is not worth the fragility
here". That was a defensible call about fragility. This is the cost of it, which its author
could not have known.

llama.cpp does not solve it either. It asked Metal and was told **18,185 MiB free** — while
11 GB was swapped out. That figure is a static device ceiling, not current availability. So
neither our heuristic nor the runtime's own number sees a loaded machine.

This matters beyond a busy laptop. A hub is not a single-purpose box: it serves a Kiwix
library, routes mesh traffic, and may be doing all of it while someone asks a question. Sizing
the model from total RAM assumes the model is the only tenant.

The fix chosen after this measurement is runtime admission, not boot-time re-tiering:

`villagewell-detect` still selects from total RAM or VRAM, because that is the stable hardware
capacity. It now records `model_plan.runtime_required_bytes`, the estimated floor the runtime
must have available to serve the selected tier. The serving layer must check current
availability before loading a model or admitting new generation work. If the floor is not
available, it tries the next smaller installed tier; if none fits, it rejects locally as
overloaded and asks the client to retry later.

That is deliberately harsher than "serve slowly". A hub swapping itself into an 8B answer at
6 tok/s while the library and mesh also need the box is not providing useful service; it is
hiding the condition the operator needs to know about.

### 3. A number without the machine's state beside it is not a measurement

This one is procedural and it is the reason the tables above have a state column. The same
model on the same machine with the same command gave 33 tok/s and then 16 tok/s an hour apart.
Nothing about the software changed. Had only the first set been recorded, this repository would
now be publishing a figure it could not reproduce, and the eventual explanation would have
looked like an excuse rather than a variable.

So the benchmark harness ([WP2](ROADMAP.md)) must record, for every row it emits: load average,
power source, low-power/thermal state, swap in use, and what else was running. A published
table of tokens/sec without those columns is noise presented as evidence — and this project's
argument depends on its numbers being the kind other people can check.

## Reproducing this

Start a server and point the benchmark harness at it. Both are in the repository; neither
needs anything outside the standard library.

```
llama-server -m Qwen3-1.7B-Q8_0.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 99 --no-webui
python3 scripts/benchmark_endpoint.py 8081 --model qwen3-1.7b-q8_0 \
  --model-file Qwen3-1.7B-Q8_0.gguf \
  --server-command 'llama-server -m Qwen3-1.7B-Q8_0.gguf --host 127.0.0.1 --port 8081 -c 4096 -ngl 99 --no-webui' \
  --output measurements/qwen3-1.7b-metal.jsonl
```

For review before a model is running, `make benchmark-plan` prints the exact prompt cases and
the selector decision that will be recorded. For a real target capture, use
`make target-benchmark-capture-plan TARGET=p40 MODEL_FILE=/path/model.gguf` to print the
probe, benchmark, validation and table-refresh commands. Real benchmark rows require the GGUF
path and the exact server command so the JSONL includes the model file, SHA-256, command line,
selector decision, probe result, machine state and timings. `scripts/measure_endpoint.py`
remains as the by-hand transcript tool used for the rows already in this file; new WP2 rows
should use the JSONL harness so every row is self-contained.

## The first real content pack

Measured on the same development Mac (Apple M4, 24 GB, macOS 26.2) on 11 August 2026, building
`content-packs/gutenberg-starter.json` with
[`scripts/build_gutenberg_content_pack.py`](../scripts/build_gutenberg_content_pack.py). The
build record and the pack's manifest are in
[`measurements/wp3-gutenberg-pack/`](../measurements/wp3-gutenberg-pack/). The pack itself is
build output and is not committed, for the reason `.gitignore` already gives about content
archives.

| | |
|---|---:|
| Titles | 12 |
| Text, after stripping Gutenberg's boilerplate | 7.28 MB |
| Manifest | 21.6 kB |
| Index | 40.4 MB (`content-index/1`; see [the rebuild](#the-index-rebuilt)) |
| Index chunks | 16,837 |
| Whole pack on disk | 47.7 MB |
| Normalise 12 titles, from cache | 0.2 s |
| Index build | 1.5 s |
| First build, downloading 12 titles at one request per 2 s | 30.5 s |

The committed build record is a **rebuild from cache**, and says so: `network_fetches: 0`,
`cache_hits: 12`. Its 0.2 s is normalisation only. The 30.5 s row is the first build, which
downloaded all twelve and is dominated by the deliberate two-second spacing between requests
rather than by anything this project does. Both numbers are in the table because a build
record that did not say which kind of build it was would make its own fetch time meaningless.

Two numbers here are findings rather than statistics. Both were measured against
`content-index/1`, the single-JSON-document index; the first of them is why there is now a
`content-index/2`, measured in [the section after next](#the-index-rebuilt).

**The index was 5.6 times the size of the text it indexed.** 7.3 MB of books produce a 40.4 MB
index, because [`RETRIEVAL.md`](RETRIEVAL.md)'s index stores a term-count map per chunk as
JSON. Twelve books is a rounding error against the roughly 75,000 books Gutenberg has and the
tens of gigabytes a Wikipedia ZIM occupies, and at this ratio the index is the thing that
fills a disk rather than the library. It is measured here so the `/library` sizing row in
[`TASKS.md`](../TASKS.md) is argued against a number instead of an intuition. The rebuilt
index brings the ratio to 0.70.

**Search was 67 seconds per query, and became 0.015.** The first query against a real pack
took 67 s. `search()` was calling `_idf()` — which walks every chunk — once per term *per
chunk*, so the cost grew with the square of the chunk count. On the two-file demo fixture that
was a few hundred operations and invisible; on 16,837 chunks it was about 1.1 billion. Hoisting
the term weights out of the loop leaves the scores identical:

| Query | Before | After |
|---|---:|---:|
| liberty of thought and discussion | 67.2 s | 0.0156 s |
| whale ship harpoon captain | — | 0.0153 s |
| orphan girl arrives at the farm | — | 0.0160 s |
| fox and the grapes fable | — | 0.0131 s |

Median of five runs each, index already loaded; loading the 40.4 MB index costs a further
0.2 s and a service does it once. Timings are in
[`measurements/wp3-gutenberg-pack/search-timings.json`](../measurements/wp3-gutenberg-pack/search-timings.json).

The general point is the one this file keeps making: the fixture was not small enough to be
wrong, it was small enough to hide being wrong. Nothing about the code changed when the real
content arrived — only the size of what it ran against.

## The index, rebuilt

Same machine, 11 August 2026, same twelve-book pack. The index moved from one JSON document
loaded per query to a SQLite database with an FTS5 index, opened rather than loaded.

| | Before | After |
|---|---:|---:|
| Index size | 40.4 MB | **5.1 MB** |
| Index as a multiple of the 7.3 MB corpus | 5.55× | **0.70×** |
| One query | 67.2 s | **0.0015 s** |
| Resident memory while querying | the whole index | **28 MB** |

The 8× size drop is three things: the chunk text is no longer stored a second time, term
counts are replaced by FTS5's own posting lists, and per-chunk metadata is columns rather than
repeated JSON keys. The memory figure is the one that decides whether a library can be large
at all — it is now a property of the query rather than of the corpus.

## The catalogue: every work Gutenberg has

| | |
|---|---:|
| Works listed | 79,134 |
| Published CSV, as fetched | 20.2 MB |
| Directory built from it | 29.2 MB |
| Build time | 1.3 s |
| One search across all of it | under 0.001 s |

That is the whole of Project Gutenberg's catalogue on a hub, in 29 MB. It lists what exists;
the library holds the texts a deployment chose. Record:
[`measurements/wp3-gutenberg-catalogue/build-record.json`](../measurements/wp3-gutenberg-catalogue/build-record.json).

## Validating the pipeline at scale

The twelve-book pack was too small to price anything. This is the same pipeline over the 200
lowest-numbered English text works, read from a local rsync mirror rather than from
Gutenberg's website.

| | |
|---|---:|
| Requested | 200 |
| Built | 165 |
| Refused by the guards | 35 |
| Text | 85.8 MB |
| Index | 64.5 MB (**0.75×**, against 0.70× at twelve books) |
| Chunks | 219,462 |
| Index build | 12.8 s |
| One query across 219,462 chunks | 0.002–0.005 s |
| Resident memory while querying | 34 MB |

Search cost and memory barely moved between 16,837 chunks and 219,462, which is the property
the index was rebuilt for.

**The refusal rate is real but not representative.** Of the 35, thirty-one still named Project
Gutenberg inside the work and four were missing or malformed. The lowest ids are the archive's
oldest files, from the era when the boilerplate was pasted into the text; they are the worst
case, and a run across the whole archive would have to measure its own rate rather than
inherit this one.

**Fetching, over rsync.** 199 texts, 132 MB, 207 s from `aleph.gutenberg.org::gutenberg-epub`
— about 1.0 s per title. What that extrapolates to is measured properly in the next section
rather than guessed at from this sample.

That fetch is a job someone runs against a disk they have chosen, not something this
repository claims. Nothing here has downloaded the whole archive.

## What it costs to fetch the whole archive

The earlier extrapolation said "roughly 18 hours and 30–55 GB". Both halves are now measured
instead, because Project Gutenberg publishes the numbers and because the obvious shortcuts
turn out not to work.

**The size is exact, not estimated.** Every mirror carries `metadata.json` and a filelist of
every file with its size. Summing the plain-text ebooks in the generated collection:

| | |
|---|---:|
| Plain-text ebooks (`<id>/pg<id>.txt`) | **77,599 files, 30.4 GB** |
| Average per book | 391 kB |
| The whole mirror, all formats and languages | 1.07 TB main + 1.36 TB generated |

30.4 GB is the corpus. The 2.4 TB is what "mirror Project Gutenberg" means if you do not
filter, and is mostly MOBI, EPUB, generated HTML, cover images and logs.

**Three shortcuts, all measured, none of them the answer:**

| Shortcut | What was measured | Verdict |
|---|---|---|
| `rsync -z`, compression on the wire | 40 files in 28.97 s compressed against 28.31 s uncompressed | **No gain.** The transfer is paced by per-file round trips, not by bytes, so squeezing the bytes saves nothing. |
| Gutenberg's prepared text zips | UTF-8 text zips exist for 29,281 of 77,599 works, 4.8 GB | **Coverage gaps.** A fetch built on them silently skips 62% of the archive. |
| A torrent of the corpus | Third-party snapshots exist; the best-known stops at 2016 | **Wrong source.** It misses a decade of additions and carries no provenance chain, which is the one thing every pack manifest here is required to record. |

**Parallelism is what works**, because latency is the thing being waited on:

| | Same 40 works |
|---|---:|
| One rsync process | 28.3 s |
| Four rsync processes | **18.2 s** |

Single-stream HTTP from `aleph` measured 0.79 MB/s; four concurrent streams measured 1.66 MB/s
in aggregate, so a single connection leaves about half the link idle. `gutenberg.pglaf.org`
measured 0.75 MB/s, within noise of `aleph`.

**So the honest figure for all 77,599 plain-text works is 30.4 GB and roughly five to ten
hours** on this connection — bounded below by 1.66 MB/s of aggregate bandwidth, not by
18 hours of round trips. On a faster link the bandwidth floor drops and the per-file cost
starts to dominate again, which is what `--jobs` exists for.

`scripts/fetch_gutenberg_mirror.py` does this: it splits the work list round-robin across a
few rsync processes, resumes by only asking for what is not already on disk, and remembers
which works have no plain-text edition at all so a resumed fetch does not ask again. `--jobs`
defaults to 4 rather than to however many the machine will allow, because these are
volunteer-run mirrors.

### The fetch, actually run

| | |
|---|---:|
| Works requested | 20,000 (all languages, lowest ids first) |
| Fetched | **19,871** in 7.4 GB |
| Wall clock, 6 rsync jobs | **2,739 s (46 minutes)** |
| Rate | 7.3 works/s |

That is 4.4× faster than the 1.0 works/s the first 200-title sample suggested, because the
lowest ids are the archive's largest files and the sample was drawn entirely from them. At
7.3 works/s the whole 77,599-work archive is **under three hours**, not the five to ten
estimated above — bandwidth stopped being the binding constraint once six connections were
running.

The fetch stopped at 20,000 works because this machine had 13 GB free against a 30.4 GB
archive, not because anything failed.

**That is now a refusal rather than a judgement call.** The fetch weighs the outstanding works
at 392 kB each, measures what the destination already holds, and charges 1.75× the pair for the
normalised text and index built over it; if the total is more than the free space at the
destination it refuses, and names the count that would fit rather than only saying no. Asked
for the whole archive on the development Mac (M-series, 13.1 GB free), 11 August 2026, against
the real catalogue — `check_room()` called directly rather than through
`make gutenberg-fetch`, because a fetch command is not something to run on this machine:

```
refusing to fetch: 77,883 works need an estimated 84.0 GB and 13.1 GB is free at /private/tmp/claude-501/-Users-kevincarter-oi-enable-ai/edd87d14-a868-4c1f-9231-06233e92be44/scratchpad/mirror
   30.5 GB  the text itself, estimated at 392 kB per work
      0 MB  already at the destination, measured
   53.4 GB  normalised text and index built over both, at 1.75x
This disk has room for about 12,124 works. Ask for fewer with --limit, or point --destination at a disk that has room.
```

**84.0 GB and 83.6 GB are the same figure arrived at twice**: the guard's per-work estimate
across the catalogue's 77,883 text works, and the filelist's exact 30.4 GB priced through the
same 2.75×. Their agreement is the check that the 392 kB average is not doing anything silly.
Either way a volume provisioned for the full fetch and the build after it needs about 96 GB
rather than the 64 GB
[`TASKS.md`](../TASKS.md) originally proposed
([`fetch_gutenberg_mirror.py`](../scripts/fetch_gutenberg_mirror.py),
[`CONTENT_PACKS.md`](CONTENT_PACKS.md#bulk-mirrors-not-the-website)).

### Indexing 2,954 books, and the bug it found

| | |
|---|---:|
| Books indexed | 2,954 (of 4,000 selected; the rest refused by the guards) |
| Normalised text | 1.1 GB |
| Index | 0.85 GB (**0.77×**) |
| Chunks | **2,830,054** |
| Search, warm | 23 ms median, 58 ms worst |
| Search, cold | about 1 s for the first query against an 0.85 GB file |
| Resident memory | 69 MB |

Twenty-three milliseconds across 2.8 million chunks, on 69 MB of memory, is the number the
index rewrite existed to produce. It is 13× the chunk count of the previous measurement for
about 5× the query time, and the memory did not move.

**The first attempt filled the disk, and that was a real defect rather than bad luck.** The
index reached 0.85 GB with a 0.75 GB rollback journal beside it, and then `VACUUM` asked for a
third full copy: peak build space was roughly three times the finished index. An index is
built from scratch or not at all — if the build fails the file is deleted and started again —
so the journal was protecting nothing. With `journal_mode = OFF`, periodic commits and no
`VACUUM`, peak space is now the size of the index. A hub building a library on a small disk
would have hit this every time.

## The whole archive, actually fetched

12 August 2026, on the build machine in [`BUILD_MACHINE.md`](BUILD_MACHINE.md) — `m7g.xlarge`,
4 vCPU aarch64, Debian 12, corpus on a 200 GB gp3 volume. The full record, including the
per-mirror timings and the refusal breakdown, is in
[`measurements/wp3-gutenberg-full-archive/`](../measurements/wp3-gutenberg-full-archive/).

| | |
|---|---:|
| Works present | **77,597** of 77,883 asked for |
| Size | **30.7 GB** — the published filelist says 77,599 files, 30.4 GB |
| Works the mirror does not have | 286 |
| Fetch wall clock | **208 s** |
| Titles built into the pack | 59,585 |
| Index | 16.96 GB (**0.78×**) over **49,031,013 chunks** |
| Whole build | 117 minutes |

### The mirror was the fetch, and this document had it wrong

The section above says `gutenberg.pglaf.org` measured "within noise of `aleph`" and leaves the
impression that mirror choice does not matter. It matters more than everything else here
combined. Same 40 files, 4 jobs: aleph 45.6 s, pglaf 49.8 s, **`ftp.ibiblio.org` 1.1 s** —
10.29 MB/s against 0.25. The whole archive came down in **208 seconds**, not the three hours
extrapolated from aleph.

ibiblio was checked before it was trusted: it carries the three highest-numbered works in the
catalogue, timestamped two days before the fetch, and its files are sha256-identical to aleph's
on three samples including a 4 MB one. `DEFAULT_MIRROR` is now ibiblio.

### A fetch can lie about what does not exist

The first complete run recorded **12,911 works as having no plain-text edition** when the mirror
had named **291**. The rest were works whose rsync process died before reaching them, written
onto the list that stops a resumed fetch from ever asking again — a library 16% short that would
have looked complete. Only what rsync explicitly reports as missing goes on that list now, and a
run that loses works exits non-zero. After the fix: 286 absent, 0 unexplained.

### The refusal rate, and what it is made of

**23.2% of the archive is refused** — 18,012 titles — against the 17.5% measured on the oldest
200 files, which this document had called the worst case. It is not.

98.4% of refusals are one guard: the work still mentions Project Gutenberg after stripping, so
the manifest's licence record would not be true of it. But roughly **15,700 of those 18,012 are
two mechanical boilerplate variants the stripper misses** — a trailing `End of Project
Gutenberg's <title>` footer, and a `Note: Project Gutenberg also has an HTML version` header note
that survives because it sits after the start marker. That is 26% more library behind a
stripping fix rather than behind a licence problem.

### Search does not hold at 49 million chunks

| | 2.83 M chunks | **49 M chunks** |
|---|---:|---:|
| Warm query | 23 ms | **0.5–0.6 s** |
| A single common term (`ship`) | — | 1,895 ms |
| A rare term (`photosynthesis`) | — | 15 ms |
| Cold, first touch of the posting lists | ~1 s | 9–73 s (gp3, 17 GB file) |
| Resident memory | 69 MB | **17 MB** |

Memory was never the problem and is lower than before, because the index is opened rather than
loaded. The cost is ranking: the query is `OR` across terms scored by bm25, so a common term
makes SQLite rank millions of rows to return five. The cold figures are mostly gp3 reading a
17 GB file and are not a claim about a hub with NVMe; the warm figures are work, and a Pi 5's
cores are slower than this machine's.

The whole archive is stored. It is not yet searchable at a speed a reader would accept.

## Still owed

Target-hardware rows. The AWS VM row validates the harness and gives a clean x86 CPU control,
but it stays separate from the P40, MI50, RK3588, Pi 5 and donated-office-PC rows WP2 still
owes.

## What is still not measured

Everything that matters most:

- Any hardware in [HARDWARE.md](HARDWARE.md)'s tiers — P40, MI50, RK3588, Pi 5, x86 CPU-only.
- Any backend other than Metal. CUDA, ROCm and Vulkan are selected by logic that has never run
  against the thing it selects.
- Peak memory, the number that decides whether a tier fits, currently estimated in `select.py`
  from published quant sizes.
- Anything under concurrent load. `n_slots` is 4 by default and a hub serves a village.
- Whether a self-built ROCm beats Vulkan on a gfx906 MI50, and whether Mali via Panfrost beats
  the CPU on an RK3588. The selector reasons about both and says in its own output that it is
  reasoning rather than measuring.

The harness that turns this file into a table across machines is WP2 work and is not written
yet. It is deliberately not being written in advance of the hardware: this page is what one
afternoon of measuring on one machine produced, and it found three things a harness built
against assumptions would have inherited rather than caught.
